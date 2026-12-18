"""
Genere include/secrets.h (ignore par Git) a partir des secrets de la passerelle :
mots de passe MQTT des deux noeuds (gateway/.env) et CA du laboratoire (gateway/certs/ca.crt).

Exemple :
  python scripts/generer_secrets.py --wifi-ssid "SP-IOT" --wifi-password "motdepasse" --mqtt-host 192.168.30.10
"""
from __future__ import annotations

import argparse
import ssl
import sys
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parents[1]
GATEWAY = FIRMWARE.parent / "gateway"


def lire_env(chemin: Path) -> dict[str, str]:
    valeurs = {}
    for ligne in chemin.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if ligne and not ligne.startswith("#") and "=" in ligne:
            cle, valeur = ligne.split("=", 1)
            valeurs[cle.strip()] = valeur.strip()
    return valeurs


def chaine_c(valeur: str) -> str:
    return '"' + valeur.replace("\\", "\\\\").replace('"', '\\"') + '"'


def noms_du_certificat(chemin: Path) -> set[str]:
    """Noms et adresses inscrits dans le certificat serveur de la passerelle."""
    try:
        infos = ssl._ssl._test_decode_cert(str(chemin))  # API interne de CPython, lecture seule
    except Exception:
        return set()
    return {valeur for _, valeur in infos.get("subjectAltName", ())}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wifi-ssid", required=True)
    parser.add_argument("--wifi-password", required=True)
    parser.add_argument("--mqtt-host", default="192.168.30.10",
                        help="IP ou nom de la passerelle, inscrit dans son certificat")
    parser.add_argument("--ntp", default="pool.ntp.org", help="serveur NTP joignable depuis le reseau IoT")
    args = parser.parse_args()

    env = lire_env(GATEWAY / ".env")
    ca = (GATEWAY / "certs" / "ca.crt").read_text(encoding="ascii").strip()
    noms = noms_du_certificat(GATEWAY / "certs" / "server.crt")
    if noms and args.mqtt_host not in noms:
        print(f"ATTENTION : {args.mqtt_host} n'est pas dans le certificat de la passerelle ({', '.join(sorted(noms))}).\n"
              f"Regenerer le certificat : GATEWAY_IPS=...,{args.mqtt_host} bash scripts/gen-certs.sh", file=sys.stderr)

    contenu = f"""// Genere par scripts/generer_secrets.py - NE PAS COMMITER (fichier ignore par Git)
#pragma once

#define WIFI_SSID {chaine_c(args.wifi_ssid)}
#define WIFI_PASSWORD {chaine_c(args.wifi_password)}
#define MQTT_HOST {chaine_c(args.mqtt_host)}
#define MQTT_PORT 8883
#define NTP_SERVER {chaine_c(args.ntp)}

#define MQTT_PASSWORD_PLACES {chaine_c(env["MQTT_ESP32_PLACES_PASSWORD"])}
#define MQTT_PASSWORD_BARRIERE {chaine_c(env["MQTT_ESP32_BARRIERE_PASSWORD"])}

static const char CA_CERT[] = R"PEM({ca}
)PEM";
"""
    cible = FIRMWARE / "include" / "secrets.h"
    cible.write_text(contenu, encoding="utf-8", newline="\n")
    print(f"{cible} genere (passerelle {args.mqtt_host}, reseau Wi-Fi {args.wifi_ssid}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
