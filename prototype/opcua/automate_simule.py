"""Automate simulé de la cellule 1 (atelier A) : serveur OPC UA sécurisé.

Il remplace l'automate réel de la cellule pour la démonstration. Il expose :
  Cellule1/StockTampon/P1..P4      booléen, vrai = emplacement occupé (capteurs câblés sur l'automate)
  Cellule1/AndonTamponPlein        booléen, calculé par l'automate : vrai quand les 4 emplacements sont pleins
  Cellule1/PiecesProduites         compteur de pièces (base d'un futur calcul de TRS)

Sécurité, comme exigé dans le document « Application en usine réelle » :
  - un seul mode accepté : Basic256Sha256, signé et chiffré (le mode « None » n'existe pas) ;
  - certificat client vérifié contre la liste de confiance de l'automate (pki/automate/confiance) ;
  - authentification par compte : pas d'accès anonyme ;
  - droits en lecture seule : lecture, navigation et abonnement autorisés, écriture refusée.

Usage :
  python opcua/automate_simule.py                    commandes au clavier (occuper P1, liberer P1, piece, etat, quitter)
  python opcua/automate_simule.py --auto 4           un emplacement change toutes les 4 secondes
  python opcua/automate_simule.py --port 4841        autre port (tests)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import random
import secrets
import sys

from asyncua import Server, ua
from asyncua.crypto.permission_rules import USER_TYPES, PermissionRuleset, User, UserRole
from asyncua.crypto.truststore import TrustStore
from asyncua.crypto.validator import CertificateValidator, CertificateValidatorOptions
from asyncua.server.user_managers import UserManager

from commun import (COMPTE, DOSSIER_CONFIANCE, EMPLACEMENTS, NS_URI, URI_AUTOMATE, CHEMIN, PORT, approuver,
                    chemins, mot_de_passe_passerelle, preparer_pki)


class LectureSeule(PermissionRuleset):
    """Lecture, navigation et abonnements autorisés ; écriture et appel de méthodes refusés."""

    INTERDITS = {ua.NodeId(ua.ObjectIds.WriteRequest_Encoding_DefaultBinary),
                 ua.NodeId(ua.ObjectIds.CallRequest_Encoding_DefaultBinary)}

    def __init__(self):
        lecture = set(map(ua.NodeId, USER_TYPES)) - self.INTERDITS
        self._droits = {UserRole.Admin: lecture, UserRole.User: lecture, UserRole.Anonymous: set()}

    def check_validity(self, user, action_type_id, body):
        return action_type_id in self._droits[user.role]


class ComptesAutomate(UserManager):
    """Un seul compte connu : celui de la passerelle. Tout autre identifiant est refusé."""

    def __init__(self, mot_de_passe: str):
        self._mdp = mot_de_passe

    def get_user(self, iserver, username=None, password=None, certificate=None):
        if username == COMPTE and password is not None and secrets.compare_digest(str(password), self._mdp):
            return User(role=UserRole.User, name=username)
        return None


def log(texte: str) -> None:
    print(f"[automate] {texte}", flush=True)


async def creer_serveur(port: int) -> tuple[Server, dict, object, object]:
    await preparer_pki()
    # Le certificat de la passerelle est approuvé une fois, comme le ferait l'automaticien.
    approuver(chemins("passerelle")[1])
    cle, cert = chemins("automate")

    serveur = Server(user_manager=ComptesAutomate(mot_de_passe_passerelle()))
    await serveur.init()
    serveur.set_endpoint(f"opc.tcp://0.0.0.0:{port}{CHEMIN}")
    serveur.set_server_name("Automate simule - cellule 1 (atelier A)")
    await serveur.set_application_uri(URI_AUTOMATE)
    serveur.set_security_policy([ua.SecurityPolicyType.Basic256Sha256_SignAndEncrypt],
                                permission_ruleset=LectureSeule())
    serveur.set_identity_tokens([ua.UserNameIdentityToken])  # compte obligatoire, pas d'anonyme
    await serveur.load_certificate(str(cert))
    await serveur.load_private_key(str(cle))
    confiance = TrustStore([DOSSIER_CONFIANCE], [])
    await confiance.load()
    serveur.set_certificate_validator(CertificateValidator(
        CertificateValidatorOptions.TRUSTED_VALIDATION | CertificateValidatorOptions.PEER_CLIENT, confiance))

    idx = await serveur.register_namespace(NS_URI)
    cellule = await serveur.nodes.objects.add_object(idx, "Cellule1")
    tampon = await cellule.add_object(idx, "StockTampon")
    emplacements = {p: await tampon.add_variable(idx, p, False) for p in EMPLACEMENTS}
    andon = await cellule.add_variable(idx, "AndonTamponPlein", False)
    pieces = await cellule.add_variable(idx, "PiecesProduites", 0, varianttype=ua.VariantType.UInt32)
    return serveur, emplacements, andon, pieces


async def changer(emplacements: dict, andon, place: str, occupe: bool) -> None:
    await emplacements[place].write_value(occupe)
    log(f"{place} -> {'occupé' if occupe else 'libre'}")
    plein = all([await n.read_value() for n in emplacements.values()])
    if plein != await andon.read_value():
        await andon.write_value(plein)
        log("ANDON ALLUMÉE : stock tampon plein" if plein else "andon éteinte")


async def etat(emplacements: dict, andon, pieces) -> str:
    valeurs = [f"{p}={'occupé' if await n.read_value() else 'libre'}" for p, n in emplacements.items()]
    return f"{', '.join(valeurs)} | andon={'allumée' if await andon.read_value() else 'éteinte'} | pièces={await pieces.read_value()}"


async def boucle_clavier(emplacements, andon, pieces) -> None:
    boucle = asyncio.get_running_loop()
    log("Commandes : occuper P1 | liberer P1 | piece | etat | quitter")
    while True:
        ligne = await boucle.run_in_executor(None, sys.stdin.readline)
        if not ligne:  # fin de l'entrée (terminal fermé, programme lanceur arrêté) : arrêt propre
            return
        mots = ligne.strip().split()
        if not mots:
            continue
        cmd = mots[0].lower()
        if cmd in ("occuper", "liberer") and len(mots) == 2 and mots[1].upper() in emplacements:
            await changer(emplacements, andon, mots[1].upper(), cmd == "occuper")
        elif cmd == "piece":
            await pieces.write_value(ua.Variant(await pieces.read_value() + 1, ua.VariantType.UInt32))
            log(f"pièce produite ({await pieces.read_value()})")
        elif cmd == "etat":
            log(await etat(emplacements, andon, pieces))
        elif cmd == "quitter":
            return
        else:
            log("commande inconnue")


async def boucle_auto(emplacements, andon, pieces, periode: float) -> None:
    log(f"mode automatique : un emplacement change toutes les {periode:g} s")
    while True:
        await asyncio.sleep(periode)
        place = random.choice(list(emplacements))
        await changer(emplacements, andon, place, not await emplacements[place].read_value())
        await pieces.write_value(ua.Variant(await pieces.read_value() + 1, ua.VariantType.UInt32))


async def main() -> None:
    p = argparse.ArgumentParser(description="Automate simulé de la cellule 1 : serveur OPC UA sécurisé")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--auto", type=float, default=0.0, help="période des changements automatiques (s)")
    args = p.parse_args()
    logging.basicConfig(level=logging.WARNING)
    serveur, emplacements, andon, pieces = await creer_serveur(args.port)
    async with serveur:
        log(f"serveur OPC UA prêt : opc.tcp://localhost:{args.port}{CHEMIN}")
        log("sécurité : Basic256Sha256 signé et chiffré, certificats approuvés, compte en lecture seule")
        if args.auto > 0:
            await boucle_auto(emplacements, andon, pieces, args.auto)
        else:
            await boucle_clavier(emplacements, andon, pieces)
    log("arrêt")


if __name__ == "__main__":
    asyncio.run(main())
