"""
Atelier A (usine 4.0) - simulateur des deux noeuds ESP32 du prototype.

Il reproduit exactement le comportement prevu pour le firmware :
  - noeud tampon  : publie l'etat des 4 emplacements du stock tampon (retenu), battement de coeur toutes les 60 s ;
  - noeud porte   : publie les badges lus a la porte de la cellule, recoit les ordres et le nombre d'emplacements libres ;
  - chaque noeud a son compte MQTT, se connecte en TLS en verifiant le certificat de la
    passerelle et declare un message de derniere volonte (statut "hors_ligne").

Usage :
  python simulateur.py demo          scenario commente (4 emplacements, badges, stock tampon plein)
  python simulateur.py interactif    commandes : occuper P1 | liberer P1 | badge 04A1B2C3 | etat | quitter
"""
from __future__ import annotations

import argparse
import json
import ssl
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import paho.mqtt.client as mqtt

RACINE = Path(__file__).resolve().parents[1]
GATEWAY = RACINE / "gateway"


def lire_env(chemin: Path = GATEWAY / ".env") -> dict[str, str]:
    """Lit le fichier .env de la passerelle (cle=valeur, commentaires ignores)."""
    valeurs: dict[str, str] = {}
    for ligne in chemin.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if ligne and not ligne.startswith("#") and "=" in ligne:
            cle, valeur = ligne.split("=", 1)
            valeurs[cle.strip()] = valeur.strip()
    return valeurs


@dataclass
class Config:
    hote: str = "localhost"
    port: int = 8883
    zone: str = "atelierA"
    ca: Path = GATEWAY / "certs" / "ca.crt"
    env: dict[str, str] = field(default_factory=lire_env)


class ObjetMqtt:
    """Client MQTT d'un objet : TLS verifie, compte dedie, message de derniere volonte."""

    def __init__(self, cfg: Config, identifiant: str, mot_de_passe: str, verbeux: bool = True,
                 client_id: str | None = None):
        self.cfg = cfg
        self.identifiant = identifiant
        self.verbeux = verbeux
        self.connecte = threading.Event()
        self._arret_volontaire = False
        self.topic_statut = f"usine/{cfg.zone}/objet/{identifiant}/statut"
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id or f"sim-{identifiant}",
                                  protocol=mqtt.MQTTv311, clean_session=True)
        self.client.tls_set(ca_certs=str(cfg.ca), tls_version=ssl.PROTOCOL_TLS_CLIENT)
        self.client.username_pw_set(identifiant, mot_de_passe)
        self.client.will_set(self.topic_statut, "hors_ligne", qos=1, retain=True)
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect

    # Nom affiche dans le terminal ; le compte MQTT garde son identifiant (esp32-places, esp32-barriere).
    NOMS = {"esp32-places": "noeud-tampon", "esp32-barriere": "noeud-porte"}

    def log(self, texte: str) -> None:
        if self.verbeux:
            print(f"[{time.strftime('%H:%M:%S')}] {self.NOMS.get(self.identifiant, self.identifiant):13s} {texte}")

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            self.log(f"connexion refusée : {reason_code}")
            return
        self.connecte.set()
        client.publish(self.topic_statut, "en_ligne", qos=1, retain=True)
        self.log("connecté (TLS) au broker")
        self.apres_connexion()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.connecte.clear()
        if self._arret_volontaire:
            self.log("arrêté")
        else:
            self.log(f"déconnecté ({reason_code}) - reconnexion automatique")

    def apres_connexion(self) -> None:
        """Surcharge : abonnements et republication de l'état apres (re)connexion."""

    def demarrer(self, attente: float = 10.0) -> "ObjetMqtt":
        self.client.connect_async(self.cfg.hote, self.cfg.port, keepalive=30)
        self.client.loop_start()
        if not self.connecte.wait(attente):
            raise TimeoutError(f"{self.identifiant} : pas de connexion au broker en {attente} s")
        return self

    def arreter(self) -> None:
        """Arret propre : statut hors_ligne publie volontairement, puis deconnexion."""
        self._arret_volontaire = True
        self.client.publish(self.topic_statut, "hors_ligne", qos=1, retain=True).wait_for_publish(5)
        self.client.disconnect()
        self.client.loop_stop()


class NoeudPlaces(ObjetMqtt):
    def __init__(self, cfg: Config, places=("P1", "P2", "P3", "P4"), verbeux: bool = True,
                 battement_s: float = 60.0, client_id: str | None = None):
        super().__init__(cfg, "esp32-places", cfg.env["MQTT_ESP32_PLACES_PASSWORD"], verbeux, client_id)
        self.etats = {p: "libre" for p in places}
        self.battement_s = battement_s
        self._stop = threading.Event()

    def apres_connexion(self) -> None:
        for place, etat in self.etats.items():
            self._publier(place, etat)

    def _publier(self, place: str, etat: str):
        return self.client.publish(f"usine/{self.cfg.zone}/tampon/{place}/etat", etat, qos=1, retain=True)

    def changer(self, place: str, etat: str) -> None:
        self.etats[place] = etat
        self._publier(place, etat).wait_for_publish(5)
        self.log(f"{place} -> {etat}")

    def demarrer(self, attente: float = 10.0) -> "NoeudPlaces":
        super().demarrer(attente)
        threading.Thread(target=self._battement, daemon=True).start()
        return self

    def _battement(self) -> None:
        while not self._stop.wait(self.battement_s):
            if self.connecte.is_set():
                for place, etat in self.etats.items():
                    self._publier(place, etat)

    def arreter(self) -> None:
        self._stop.set()
        super().arreter()


class NoeudBarriere(ObjetMqtt):
    def __init__(self, cfg: Config, verbeux: bool = True):
        super().__init__(cfg, "esp32-barriere", cfg.env["MQTT_ESP32_BARRIERE_PASSWORD"], verbeux)
        self.commandes: list[tuple[float, str]] = []
        self.places_libres: str | None = None
        self.affichages: list[tuple[float, str]] = []
        self.nouvelle_commande = threading.Condition()
        self.client.on_message = self._on_message

    def apres_connexion(self) -> None:
        self.client.subscribe([(f"usine/{self.cfg.zone}/porte/commande", 1),
                               (f"usine/{self.cfg.zone}/afficheur/emplacements_libres", 1)])

    def _on_message(self, client, userdata, message):
        texte = message.payload.decode("utf-8", errors="replace")
        if message.topic.endswith("/commande"):
            with self.nouvelle_commande:
                self.commandes.append((time.monotonic(), texte))
                self.nouvelle_commande.notify_all()
            self.log("PORTE DE LA CELLULE OUVERTE" if texte == "ouvrir" else f"accès refusé ({texte.split(':', 1)[-1]})")
        else:
            with self.nouvelle_commande:
                self.places_libres = texte
                self.affichages.append((time.monotonic(), texte))
                self.nouvelle_commande.notify_all()
            self.log(f"écran d'atelier : {texte} emplacement(s) libre(s)")

    def presenter_badge(self, uid: str) -> float:
        t0 = time.monotonic()
        self.client.publish(f"usine/{self.cfg.zone}/porte/badge",
                            json.dumps({"uid": uid, "ts": int(time.time())}), qos=1).wait_for_publish(5)
        self.log(f"badge présenté : {uid}")
        return t0

    def attendre_commande(self, depuis: float, delai: float = 5.0) -> tuple[float, str] | None:
        """Premiere commande recue apres l'instant `depuis` (horloge monotone)."""
        fin = time.monotonic() + delai
        with self.nouvelle_commande:
            while True:
                for t, c in self.commandes:
                    if t >= depuis:
                        return t, c
                reste = fin - time.monotonic()
                if reste <= 0:
                    return None
                self.nouvelle_commande.wait(reste)


    def attendre_affichage(self, depuis: float, valeur: str, delai: float = 5.0) -> float | None:
        """Instant ou l'ecran a affiche `valeur` pour la premiere fois apres `depuis`."""
        fin = time.monotonic() + delai
        with self.nouvelle_commande:
            while True:
                for t, v in self.affichages:
                    if t >= depuis and v == valeur:
                        return t
                reste = fin - time.monotonic()
                if reste <= 0:
                    return None
                self.nouvelle_commande.wait(reste)


def demo(cfg: Config) -> None:
    places = NoeudPlaces(cfg).demarrer()
    barriere = NoeudBarriere(cfg).demarrer()
    time.sleep(1)
    print("\n--- Bacs déposés sur les emplacements P1 et P2")
    places.changer("P1", "occupe"); time.sleep(1)
    places.changer("P2", "occupe"); time.sleep(1)
    print("\n--- Badge inconnu à la porte de la cellule")
    barriere.presenter_badge("DEADBEEF"); time.sleep(2)
    print("\n--- Stock tampon plein")
    for p in ("P3", "P4"):
        places.changer(p, "occupe"); time.sleep(1)
    print("\n--- Un bac est consommé par la cellule")
    places.changer("P2", "libre"); time.sleep(2)
    places.arreter(); barriere.arreter()


def interactif(cfg: Config) -> None:
    places = NoeudPlaces(cfg).demarrer()
    barriere = NoeudBarriere(cfg).demarrer()
    print("Commandes : occuper P1 | liberer P1 | badge 04A1B2C3 | etat | quitter")
    try:
        while True:
            mots = input("> ").strip().split()
            if not mots:
                continue
            if mots[0] in ("quitter", "exit"):
                break
            if mots[0] == "occuper" and len(mots) == 2:
                places.changer(mots[1].upper(), "occupe")
            elif mots[0] == "liberer" and len(mots) == 2:
                places.changer(mots[1].upper(), "libre")
            elif mots[0] == "badge" and len(mots) == 2:
                barriere.presenter_badge(mots[1])
            elif mots[0] == "etat":
                print(places.etats, "| écran :", barriere.places_libres)
            else:
                print("commande inconnue")
    finally:
        places.arreter(); barriere.arreter()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["demo", "interactif"])
    parser.add_argument("--hote", default="localhost")
    parser.add_argument("--port", type=int, default=8883)
    args = parser.parse_args()
    configuration = Config(hote=args.hote, port=args.port)
    demo(configuration) if args.mode == "demo" else interactif(configuration)
