"""Passerelle edge : lit l'automate de la cellule en OPC UA et publie l'état du stock tampon en MQTT.

C'est le rôle que joue la passerelle industrielle dans l'usine réelle (document « Application en usine réelle »,
section 4) : l'automate est serveur OPC UA, la passerelle est cliente en lecture seule, et elle publie sur les
mêmes topics que le nœud ESP32 du prototype (usine/atelierA/tampon/{id}/etat). Le reste de la chaîne ne change
pas : règles Node-RED, écran d'atelier, supervision, Grafana, cloud.

Sécurité côté OPC UA : Basic256Sha256 signé et chiffré, certificat de la passerelle (approuvé par l'automate),
certificat de l'automate vérifié, compte « passerelle ». Côté MQTT : TLS, compte du nœud tampon, ACL du broker.

Si le lien OPC UA est perdu, la passerelle se déclare hors ligne sur MQTT (au lieu de republier un état périmé)
puis retente la connexion.

Usage : python opcua/pont_opcua_mqtt.py [--url opc.tcp://localhost:4840/atelierA/cellule1]
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import time

from asyncua import Client, ua
from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256

from commun import COMPTE, EMPLACEMENTS, NS_URI, URI_PASSERELLE, chemins, mot_de_passe_passerelle, url
from simulateur import Config, NoeudPlaces


def log(texte: str) -> None:
    print(f"[passerelle] {texte}", flush=True)


class Abonnement:
    """Reçoit les changements de valeur envoyés par l'automate et les publie en MQTT."""

    def __init__(self, noeud: NoeudPlaces, places: dict, andon_id):
        self.noeud = noeud
        self.places = places          # NodeId -> nom de l'emplacement
        self.andon_id = andon_id
        self.andon = None

    def datachange_notification(self, node, val, data):
        # À l'abonnement, l'automate renvoie d'abord les valeurs courantes : déjà publiées, on ne les répète pas.
        if node.nodeid == self.andon_id:
            if self.andon is not None and val != self.andon:
                log("automate : andon allumée (stock tampon plein)" if val else "automate : andon éteinte")
            self.andon = val
            return
        place = self.places.get(node.nodeid)
        if place:
            etat = "occupe" if val else "libre"
            if self.noeud.etats.get(place) == etat:
                return
            t0 = time.perf_counter()
            self.noeud.changer(place, etat)
            log(f"OPC UA {place}={val} -> MQTT usine/atelierA/tampon/{place}/etat = {etat} "
                f"({(time.perf_counter() - t0) * 1000:.0f} ms)")


async def session(adresse: str, cfg: Config) -> None:
    cle, cert = chemins("passerelle")
    _, cert_automate = chemins("automate")
    client = Client(url=adresse, timeout=10)
    client.application_uri = URI_PASSERELLE
    await client.set_security(SecurityPolicyBasic256Sha256, certificate=str(cert), private_key=str(cle),
                              server_certificate=str(cert_automate), mode=ua.MessageSecurityMode.SignAndEncrypt)
    client.set_user(COMPTE)
    client.set_password(mot_de_passe_passerelle())
    async with client:
        idx = await client.get_namespace_index(NS_URI)
        noeuds = {p: await client.nodes.objects.get_child([f"{idx}:Cellule1", f"{idx}:StockTampon", f"{idx}:{p}"])
                  for p in EMPLACEMENTS}
        andon = await client.nodes.objects.get_child([f"{idx}:Cellule1", f"{idx}:AndonTamponPlein"])
        log(f"connectée à l'automate en OPC UA ({adresse}), signé et chiffré, compte « {COMPTE} »")

        # État initial lu dans l'automate avant de se déclarer en ligne : aucun état par défaut n'est publié.
        noeud_mqtt = NoeudPlaces(cfg, places=EMPLACEMENTS, verbeux=False, client_id="passerelle-opcua")
        for p, n in noeuds.items():
            noeud_mqtt.etats[p] = "occupe" if await n.read_value() else "libre"
        noeud_mqtt.demarrer()
        log("connectée au broker MQTT (TLS) ; état initial publié : "
            + ", ".join(f"{p}={e}" for p, e in noeud_mqtt.etats.items()))
        try:
            gestion = Abonnement(noeud_mqtt, {n.nodeid: p for p, n in noeuds.items()}, andon.nodeid)
            abo = await client.create_subscription(100, gestion)
            await abo.subscribe_data_change(list(noeuds.values()) + [andon])
            while True:
                await asyncio.sleep(2)
                await client.check_connection()
        finally:
            noeud_mqtt.arreter()
            log("lien perdu ou arrêt : passerelle déclarée hors ligne sur MQTT")


async def main() -> None:
    p = argparse.ArgumentParser(description="Passerelle OPC UA vers MQTT de l'atelier connecté")
    p.add_argument("--url", default=url())
    args = p.parse_args()
    logging.basicConfig(level=logging.ERROR)
    cfg = Config()
    attente = 2
    while True:
        try:
            await session(args.url, cfg)
            attente = 2
        except (OSError, asyncio.TimeoutError, ua.UaError, ConnectionError) as e:
            log(f"connexion OPC UA impossible ({type(e).__name__}: {e}) ; nouvel essai dans {attente} s")
        await asyncio.sleep(attente)
        attente = min(attente * 2, 30)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
