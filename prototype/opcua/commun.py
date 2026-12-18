"""Démonstration OPC UA de l'atelier connecté : éléments communs à l'automate simulé et à la passerelle.

Identités des deux applications, emplacement des clés et certificats (dossier pki/, ignoré par Git),
compte de la passerelle sur l'automate (mot de passe dans gateway/.env, jamais affiché).
"""
from __future__ import annotations

import logging
import secrets
import sys
from pathlib import Path

from asyncua.crypto.cert_gen import setup_self_signed_certificate
from cryptography.x509.oid import ExtendedKeyUsageOID

ICI = Path(__file__).resolve().parent
PROTO = ICI.parent
sys.path.insert(0, str(PROTO / "simulator"))
from simulateur import GATEWAY, lire_env  # noqa: E402

# Les certificats de la démonstration sont émis pour « localhost ». La bibliothèque compare ce nom au nom réseau
# du poste et affiche un avertissement (qui révélerait ce nom dans les journaux) ; il est sans effet ici car les
# certificats sont vérifiés par la liste de confiance. En usine, on émet le certificat au nom réel de l'appareil.
logging.getLogger("asyncua.crypto.uacrypto").setLevel(logging.ERROR)

PKI = ICI / "pki"
DOSSIER_CONFIANCE = PKI / "automate" / "confiance"  # certificats clients approuvés par l'automate

NS_URI = "urn:isga:atelierA"
URI_AUTOMATE = "urn:isga:atelierA:automate-cellule1"
URI_PASSERELLE = "urn:isga:atelierA:passerelle-edge"
PORT = 4840
CHEMIN = "/atelierA/cellule1"
COMPTE = "passerelle"
EMPLACEMENTS = ("P1", "P2", "P3", "P4")


def url(hote: str = "localhost", port: int = PORT) -> str:
    return f"opc.tcp://{hote}:{port}{CHEMIN}"


def chemins(nom: str) -> tuple[Path, Path]:
    """Clé privée (PEM) et certificat (DER) d'une application : 'automate' ou 'passerelle'."""
    dossier = PKI / nom
    return dossier / "cle.pem", dossier / "certificat.der"


async def creer_certificat(nom: str, uri: str, usage, hote: str = "localhost") -> tuple[Path, Path]:
    cle, cert = chemins(nom)
    cle.parent.mkdir(parents=True, exist_ok=True)
    await setup_self_signed_certificate(cle, cert, uri, hote, usage,
                                        {"countryName": "MA", "organizationName": "ISGA",
                                         "commonName": f"{nom} - atelier A"})
    return cle, cert


async def preparer_pki(hote: str = "localhost") -> None:
    """Crée les certificats de l'automate et de la passerelle s'ils n'existent pas encore."""
    await creer_certificat("automate", URI_AUTOMATE, [ExtendedKeyUsageOID.SERVER_AUTH], hote)
    await creer_certificat("passerelle", URI_PASSERELLE, [ExtendedKeyUsageOID.CLIENT_AUTH], hote)
    DOSSIER_CONFIANCE.mkdir(parents=True, exist_ok=True)


def approuver(cert: Path) -> Path:
    """Ajoute un certificat client à la liste de confiance de l'automate (geste de l'automaticien)."""
    DOSSIER_CONFIANCE.mkdir(parents=True, exist_ok=True)
    cible = DOSSIER_CONFIANCE / f"{cert.parent.name}.der"
    cible.write_bytes(cert.read_bytes())
    return cible


def mot_de_passe_passerelle() -> str:
    """Mot de passe du compte 'passerelle' : lu dans gateway/.env, créé au premier lancement s'il manque."""
    env = lire_env()
    if env.get("OPCUA_PASSERELLE_PASSWORD"):
        return env["OPCUA_PASSERELLE_PASSWORD"]
    mdp = secrets.token_urlsafe(18)
    with (GATEWAY / ".env").open("a", encoding="utf-8") as f:
        f.write("\n# Demonstration OPC UA : compte de la passerelle sur l'automate simule\n"
                f"OPCUA_PASSERELLE_PASSWORD={mdp}\n")
    return mdp
