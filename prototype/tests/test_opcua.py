"""Tests de la démonstration OPC UA : automate simulé (serveur) et passerelle OPC UA vers MQTT.

Ils vérifient les réglages exigés dans le document « Application en usine réelle » (section 4) :
mode signé et chiffré seul, compte obligatoire, certificat client approuvé, lecture seule, puis le trajet
complet automate -> OPC UA -> passerelle -> MQTT, avec la mesure du délai.
"""
from __future__ import annotations

import asyncio
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from asyncua import Client, ua
from asyncua.crypto.cert_gen import setup_self_signed_certificate
from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
from cryptography.x509.oid import ExtendedKeyUsageOID

PROTO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROTO / "opcua"))
from commun import COMPTE, EMPLACEMENTS, NS_URI, URI_PASSERELLE, chemins, mot_de_passe_passerelle, preparer_pki, url  # noqa: E402
from conftest import enregistrer_mesure  # noqa: E402

PORT_TEST = 4841
PY = sys.executable


class Processus:
    """Lance un script de la démonstration et lit sa sortie ligne par ligne."""

    def __init__(self, *args: str):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")  # sortie accentuée lisible quel que soit le terminal
        self.p = subprocess.Popen([PY, "-u", *args], cwd=str(PROTO), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env)
        self.lignes: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._lire, daemon=True).start()

    def _lire(self):
        for ligne in self.p.stdout:
            self.lignes.put(ligne.rstrip())

    def attendre(self, motif: str, delai: float = 20.0) -> str:
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            try:
                ligne = self.lignes.get(timeout=0.2)
            except queue.Empty:
                continue
            if motif in ligne:
                return ligne
        raise AssertionError(f"« {motif} » non vu dans la sortie en {delai} s")

    def envoyer(self, commande: str) -> None:
        self.p.stdin.write(commande + "\n")
        self.p.stdin.flush()

    def arreter(self, commande: str | None = "quitter") -> None:
        """Arrêt propre par la commande « quitter » ; commande=None simule une coupure brutale (panne)."""
        if self.p.poll() is None and commande:
            try:
                self.envoyer(commande)
                self.p.wait(10)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if self.p.poll() is None:
            self.p.terminate()
            self.p.wait(10)


@pytest.fixture(scope="module")
def automate():
    asyncio.run(preparer_pki())
    proc = Processus("opcua/automate_simule.py", "--port", str(PORT_TEST))
    try:
        proc.attendre("serveur OPC UA prêt")
        yield proc
    finally:
        proc.arreter()


async def _client(cle=None, cert=None, uri=URI_PASSERELLE, compte=COMPTE, mdp="defaut", securite=True) -> Client:
    cle_def, cert_def = chemins("passerelle")
    client = Client(url(port=PORT_TEST), timeout=5)
    client.application_uri = uri
    if securite:
        await client.set_security(SecurityPolicyBasic256Sha256, certificate=str(cert or cert_def),
                                  private_key=str(cle or cle_def), server_certificate=str(chemins("automate")[1]),
                                  mode=ua.MessageSecurityMode.SignAndEncrypt)
    if compte is not None:
        client.set_user(compte)
        client.set_password(mot_de_passe_passerelle() if mdp == "defaut" else mdp)
    await client.connect()
    return client


def _refuse(**kwargs) -> bool:
    async def essai():
        try:
            c = await _client(**kwargs)
        except Exception:
            return True
        await c.disconnect()
        return False
    return asyncio.run(essai())


def test_o01_aucun_point_d_acces_non_securise(automate):
    """Le serveur ne propose que Basic256Sha256 signé et chiffré ; une connexion sans sécurité échoue."""
    async def points():
        return await Client(url(port=PORT_TEST), timeout=5).connect_and_get_server_endpoints()
    for ep in asyncio.run(points()):
        assert ep.SecurityMode == ua.MessageSecurityMode.SignAndEncrypt
        assert ep.SecurityPolicyUri.endswith("#Basic256Sha256")
    assert _refuse(securite=False)


def test_o02_mauvais_mot_de_passe_refuse(automate):
    assert _refuse(mdp="mauvais-mot-de-passe")


def test_o03_acces_anonyme_refuse(automate):
    assert _refuse(compte=None)


def test_o04_certificat_non_approuve_refuse(automate, tmp_path):
    """Un client avec un certificat valide mais absent de la liste de confiance de l'automate est rejeté."""
    cle, cert = tmp_path / "cle.pem", tmp_path / "certificat.der"
    asyncio.run(setup_self_signed_certificate(cle, cert, "urn:isga:intrus", "localhost",
                                              [ExtendedKeyUsageOID.CLIENT_AUTH], {"commonName": "intrus"}))
    assert _refuse(cle=cle, cert=cert, uri="urn:isga:intrus")


def test_o05_lecture_autorisee(automate):
    async def lire():
        c = await _client()
        try:
            idx = await c.get_namespace_index(NS_URI)
            noeud = await c.nodes.objects.get_child([f"{idx}:Cellule1", f"{idx}:StockTampon", f"{idx}:P1"])
            return await noeud.read_value()
        finally:
            await c.disconnect()
    assert isinstance(asyncio.run(lire()), bool)


def test_o06_ecriture_refusee(automate):
    """Le compte de la passerelle est en lecture seule : il ne peut pas modifier une variable de l'automate."""
    async def ecrire():
        c = await _client()
        try:
            idx = await c.get_namespace_index(NS_URI)
            noeud = await c.nodes.objects.get_child([f"{idx}:Cellule1", f"{idx}:AndonTamponPlein"])
            await noeud.write_value(True)
            return None
        except ua.UaStatusCodeError as e:
            return e.code
        finally:
            await c.disconnect()
    assert asyncio.run(ecrire()) == ua.StatusCodes.BadUserAccessDenied


def test_o07_automate_vers_mqtt_de_bout_en_bout(automate, observateur):
    """Un capteur change dans l'automate : l'état arrive sur le broker MQTT en moins de 2 s (BNF-01)."""
    pont = Processus("opcua/pont_opcua_mqtt.py", "--url", url(port=PORT_TEST))
    try:
        pont.attendre("état initial publié", 30)
        time.sleep(1)
        delais = []
        for place, cmd, attendu in (("P3", "occuper", "occupe"), ("P3", "liberer", "libre"),
                                    ("P1", "occuper", "occupe"), ("P1", "liberer", "libre")):
            t0 = time.monotonic()
            automate.envoyer(f"{cmd} {place}")
            topic = f"usine/atelierA/tampon/{place}/etat"
            while time.monotonic() - t0 < 5 and attendu not in observateur.recus_depuis(t0, topic):
                time.sleep(0.01)
            assert attendu in observateur.recus_depuis(t0, topic), f"{place} : « {attendu} » non reçu"
            delais.append(time.monotonic() - t0)
        enregistrer_mesure("OPC UA automate -> MQTT (s)", {"max": round(max(delais), 3),
                                                           "moyenne": round(sum(delais) / len(delais), 3),
                                                           "essais": len(delais)})
        assert max(delais) <= 2.0
    finally:
        t_arret = time.monotonic()
        pont.arreter(commande=None)  # coupure brutale de la passerelle, comme une panne
    # Arrêt brutal : le broker publie le message de dernière volonté « hors_ligne » du nœud.
    statut = "usine/atelierA/objet/esp32-places/statut"
    while time.monotonic() - t_arret < 90 and "hors_ligne" not in observateur.recus_depuis(t_arret, statut):
        time.sleep(0.2)
    assert "hors_ligne" in observateur.recus_depuis(t_arret, statut)
