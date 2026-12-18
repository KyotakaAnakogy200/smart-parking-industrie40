"""Outils communs aux tests automatiques de la passerelle de l'atelier connecté (pytest)."""
from __future__ import annotations

import base64
import json
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "simulator"))
from simulateur import Config, NoeudBarriere, NoeudPlaces  # noqa: E402

RESULTATS = Path(__file__).resolve().parent / "resultats"


class Api:
    """Client HTTPS de l'API Node-RED, qui vérifie le certificat de la passerelle."""

    def __init__(self, cfg: Config, utilisateur: str | None, mot_de_passe: str | None, port: int = 1880):
        self.base = f"https://{cfg.hote}:{port}"
        self.ctx = ssl.create_default_context(cafile=str(cfg.ca))
        self.auth = None
        if utilisateur is not None:
            jeton = base64.b64encode(f"{utilisateur}:{mot_de_passe}".encode()).decode()
            self.auth = "Basic " + jeton

    def req(self, methode: str, chemin: str, corps=None, csrf: bool = True):
        donnees = json.dumps(corps).encode() if corps is not None else None
        r = urllib.request.Request(self.base + chemin, data=donnees, method=methode)
        if self.auth:
            r.add_header("Authorization", self.auth)
        if csrf:
            r.add_header("X-Requested-With", "smartparking")
        if donnees is not None:
            r.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(r, context=self.ctx, timeout=10) as rep:
                brut = rep.read()
                return rep.status, _json(brut)
        except urllib.error.HTTPError as e:
            return e.code, _json(e.read())


def _json(brut: bytes):
    try:
        return json.loads(brut or b"null")
    except ValueError:
        return brut.decode("utf-8", errors="replace")


class Observateur:
    """Compte 'supervision' (lecture seule sur usine/#) : voit ce que le broker distribue vraiment."""

    def __init__(self, cfg: Config):
        self.messages: list[tuple[float, str, str]] = []
        self.verrou = threading.Lock()
        self.client = client_mqtt(cfg, "supervision", cfg.env["MQTT_SUPERVISION_PASSWORD"])
        self.client.on_message = self._recu
        pret = threading.Event()
        self.client.on_connect = lambda c, u, f, rc, p: (c.subscribe("usine/#", qos=1), pret.set())
        self.client.connect(cfg.hote, cfg.port, 30)
        self.client.loop_start()
        assert pret.wait(10), "l'observateur ne se connecte pas"
        time.sleep(0.5)

    def _recu(self, client, userdata, message):
        with self.verrou:
            self.messages.append((time.monotonic(), message.topic, message.payload.decode(errors="replace")))

    def recus_depuis(self, t0: float, topic: str) -> list[str]:
        with self.verrou:
            return [p for t, tp, p in self.messages if t >= t0 and tp == topic]

    def fermer(self):
        self.client.disconnect()
        self.client.loop_stop()


def client_mqtt(cfg: Config, utilisateur: str | None, mot_de_passe: str | None, tls: bool = True,
                ca: str | None = "defaut") -> mqtt.Client:
    """Client MQTT de test avec identifiant unique (n'éjecte pas les objets simulés)."""
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"test-{uuid.uuid4().hex[:8]}",
                    protocol=mqtt.MQTTv311)
    if tls:
        c.tls_set(ca_certs=str(cfg.ca) if ca == "defaut" else ca, tls_version=ssl.PROTOCOL_TLS_CLIENT)
    if utilisateur is not None:
        c.username_pw_set(utilisateur, mot_de_passe)
    return c


def essai_connexion(client: mqtt.Client, cfg: Config, delai: float = 5.0):
    """Tente une connexion ; renvoie le code de retour CONNACK, ou l'exception levée."""
    resultat: dict = {}
    fini = threading.Event()

    def on_connect(c, u, f, rc, p):
        resultat["rc"] = rc
        fini.set()

    client.on_connect = on_connect
    try:
        client.connect(cfg.hote, cfg.port, 10)
    except Exception as exc:  # erreur TLS, connexion refusée...
        return exc
    client.loop_start()
    fini.wait(delai)
    client.disconnect()
    client.loop_stop()
    return resultat.get("rc")


def _lire_exact(sock, n: int) -> bytes:
    donnees = b""
    while len(donnees) < n:
        morceau = sock.recv(n - len(donnees))
        if not morceau:
            raise ConnectionError("connexion fermée")
        donnees += morceau
    return donnees


def websocket_demander_etat(cfg: Config, chemin: str = "/ws/parking"):
    """Client WebSocket minimal (RFC 6455) : ouvre le canal public, envoie 'etat', lit la réponse JSON."""
    import os
    import socket
    import struct

    ctx = ssl.create_default_context(cafile=str(cfg.ca))
    with socket.create_connection((cfg.hote, 1880), timeout=5) as brut, \
            ctx.wrap_socket(brut, server_hostname=cfg.hote) as tls:
        cle = base64.b64encode(os.urandom(16)).decode()
        tls.sendall((f"GET {chemin} HTTP/1.1\r\nHost: {cfg.hote}:1880\r\nUpgrade: websocket\r\n"
                     f"Connection: Upgrade\r\nSec-WebSocket-Key: {cle}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        entete = b""
        while b"\r\n\r\n" not in entete:
            entete += tls.recv(1024)
        statut = entete.split(b"\r\n", 1)[0].decode()
        if " 101 " not in statut:
            return statut, None
        texte, masque = b"etat", os.urandom(4)
        tls.sendall(bytes([0x81, 0x80 | len(texte)]) + masque + bytes(b ^ masque[i % 4] for i, b in enumerate(texte)))
        tete = _lire_exact(tls, 2)
        longueur = tete[1] & 0x7F
        if longueur == 126:
            longueur = struct.unpack(">H", _lire_exact(tls, 2))[0]
        elif longueur == 127:
            longueur = struct.unpack(">Q", _lire_exact(tls, 8))[0]
        return statut, json.loads(_lire_exact(tls, longueur))


def enregistrer_mesure(nom: str, valeur) -> None:
    RESULTATS.mkdir(exist_ok=True)
    fichier = RESULTATS / "mesures.json"
    donnees = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {}
    donnees[nom] = valeur
    donnees["_date"] = time.strftime("%Y-%m-%d %H:%M:%S")
    fichier.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.fixture(scope="session")
def cfg() -> Config:
    return Config()


@pytest.fixture(scope="session")
def api(cfg) -> Api:
    return Api(cfg, cfg.env["GESTIONNAIRE_USER"], cfg.env["GESTIONNAIRE_PASSWORD"])


@pytest.fixture(scope="module")
def places(cfg):
    noeud = NoeudPlaces(cfg, verbeux=False).demarrer()
    yield noeud
    noeud.arreter()


@pytest.fixture(scope="module")
def barriere(cfg):
    noeud = NoeudBarriere(cfg, verbeux=False).demarrer()
    yield noeud
    noeud.arreter()


@pytest.fixture(scope="module")
def observateur(cfg):
    obs = Observateur(cfg)
    yield obs
    obs.fermer()
