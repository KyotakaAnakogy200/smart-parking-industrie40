"""
Tests fonctionnels et de performance de la passerelle (cahier des charges, sections 6, 7 et 11.1).
Chaque test cite l'exigence couverte. Lancer depuis prototype/ :  .venv/Scripts/python -m pytest -v
"""
import json
import shutil
import subprocess
import statistics
import time

import pytest

from conftest import Api, enregistrer_mesure

BADGE_OK = "04A1B2C3"
BADGE_DESACTIVE = "04D5E6F7"
BADGE_INCONNU = "0BADC0DE"


@pytest.fixture(scope="module", autouse=True)
def badges_de_test(api):
    # Un badge déjà enregistré avant les tests (par exemple le badge de démonstration 04A1B2C3
    # de la vidéo) est remis tel qu'il était à la fin, au lieu d'être supprimé.
    _, avant = api.req("GET", "/api/badges")
    existants = {b["uid"]: b for b in avant} if isinstance(avant, list) else {}
    api.req("POST", "/api/badges", {"uid": BADGE_OK, "titulaire": "Test - opérateur habilité"})
    api.req("POST", "/api/badges", {"uid": BADGE_DESACTIVE, "titulaire": "Test - désactivé"})
    api.req("POST", f"/api/badges/{BADGE_DESACTIVE}/desactiver")
    api.req("DELETE", f"/api/badges/{BADGE_INCONNU}")
    yield
    for uid in (BADGE_OK, BADGE_DESACTIVE):
        ancien = existants.get(uid)
        if ancien is None:
            api.req("DELETE", f"/api/badges/{uid}")
        else:
            api.req("POST", "/api/badges", {"uid": uid, "titulaire": ancien["titulaire"]})
            if not ancien["actif"]:
                api.req("POST", f"/api/badges/{uid}/desactiver")


def tout_liberer(places, barriere):
    """Remet les emplacements du stock tampon à 'libre'. Si c'est déjà le cas, la passerelle ne republie rien (pas de changement)."""
    total = str(len(places.etats))
    deja_libres = all(e == "libre" for e in places.etats.values()) and barriere.places_libres == total
    t0 = time.monotonic()
    for place in places.etats:
        places.changer(place, "libre")
    if not deja_libres:
        assert barriere.attendre_affichage(t0, total, 5) is not None


def test_f01_badge_autorise_ouvre_en_moins_de_1_5_s(places, barriere):
    """BF-05, BNF-02 : badge autorisé -> ordre d'ouverture en 1,5 s au plus (10 essais)."""
    tout_liberer(places, barriere)
    delais = []
    for _ in range(10):
        t0 = barriere.presenter_badge(BADGE_OK)
        reponse = barriere.attendre_commande(t0, 5)
        assert reponse is not None, "aucun ordre reçu"
        assert reponse[1] == "ouvrir"
        delais.append(reponse[0] - t0)
        time.sleep(0.1)
    enregistrer_mesure("BNF-02 badge -> ouverture (s)", {"max": round(max(delais), 3),
                                                          "moyenne": round(statistics.mean(delais), 3), "essais": 10})
    assert max(delais) <= 1.5


def test_f02_badge_inconnu_refuse_et_journalise(barriere, api):
    """BF-05, BF-07 : badge inconnu refusé, tentative journalisée."""
    t0 = barriere.presenter_badge(BADGE_INCONNU)
    reponse = barriere.attendre_commande(t0, 5)
    assert reponse is not None and reponse[1] == "refuser:badge_inconnu"
    time.sleep(0.5)
    code, journal = api.req("GET", "/api/journal")
    assert code == 200
    assert journal[0]["uid"] == BADGE_INCONNU and journal[0]["decision"] == "refuse"


def test_f03_badge_desactive_refuse(barriere):
    """BF-09 : un badge désactivé par le gestionnaire n'ouvre plus."""
    t0 = barriere.presenter_badge(BADGE_DESACTIVE)
    reponse = barriere.attendre_commande(t0, 5)
    assert reponse is not None and reponse[1] == "refuser:badge_desactive"


def test_f04_tampon_plein_refuse_l_acces(places, barriere):
    """BF-06 : stock tampon plein -> accès à la cellule refusé même avec un badge valide."""
    t0 = time.monotonic()
    for place in places.etats:
        places.changer(place, "occupe")
    assert barriere.attendre_affichage(t0, "0", 5) is not None, "l'écran n'affiche pas 0"
    t1 = barriere.presenter_badge(BADGE_OK)
    reponse = barriere.attendre_commande(t1, 5)
    assert reponse is not None and reponse[1] == "refuser:tampon_plein"
    tout_liberer(places, barriere)


def test_f05_affichage_en_moins_de_2_s_sur_20_essais(places, barriere):
    """BF-01, BF-03, BNF-01 : changement d'état d'un emplacement visible en 2 s au plus (20 essais)."""
    tout_liberer(places, barriere)
    total = len(places.etats)
    delais = []
    for i in range(20):
        etat, attendu = ("occupe", str(total - 1)) if i % 2 == 0 else ("libre", str(total))
        t0 = time.monotonic()
        places.changer("P1", etat)
        t1 = barriere.attendre_affichage(t0, attendu, 5)
        assert t1 is not None, f"essai {i + 1} : affichage non reçu"
        delais.append(t1 - t0)
    enregistrer_mesure("BNF-01 emplacement -> affichage (s)", {"max": round(max(delais), 3),
                                                          "moyenne": round(statistics.mean(delais), 3), "essais": 20})
    assert max(delais) <= 2.0


def test_f06_ouverture_a_distance_tracee(barriere, api, cfg):
    """BF-12 : ouverture depuis l'administration, tracée au nom du gestionnaire."""
    t0 = time.monotonic()
    code, corps = api.req("POST", "/api/porte/ouvrir", {})
    assert code == 200 and corps["ok"] is True
    reponse = barriere.attendre_commande(t0, 5)
    assert reponse is not None and reponse[1] == "ouvrir"
    time.sleep(0.5)
    _, journal = api.req("GET", "/api/journal")
    assert journal[0]["source"] == "distance"
    assert journal[0]["operateur"] == cfg.env["GESTIONNAIRE_USER"]


def test_f07_journal_complet(barriere, api):
    """Objectif mesurable 3.3 : 100 % des tentatives journalisées."""
    _, avant = api.req("GET", "/api/journal")
    dernier_id = avant[0]["id"] if avant else 0
    for uid in (BADGE_OK, BADGE_INCONNU, BADGE_DESACTIVE, BADGE_OK, BADGE_INCONNU):
        t0 = barriere.presenter_badge(uid)
        assert barriere.attendre_commande(t0, 5) is not None
    time.sleep(1)
    _, apres = api.req("GET", "/api/journal")
    nouveaux = [j for j in apres if j["id"] > dernier_id]
    assert len(nouveaux) == 5


def test_f08_gestion_des_badges(api):
    """BF-09 : ajouter, désactiver, réactiver, supprimer un badge par l'API."""
    uid = "0A0B0C0D"
    code, _ = api.req("POST", "/api/badges", {"uid": uid, "titulaire": "Badge temporaire"})
    assert code == 201
    assert api.req("POST", f"/api/badges/{uid}/desactiver")[0] == 200
    _, liste = api.req("GET", "/api/badges")
    assert any(b["uid"] == uid and b["actif"] == 0 for b in liste)
    assert api.req("DELETE", f"/api/badges/{uid}")[0] == 200
    _, liste = api.req("GET", "/api/badges")
    assert all(b["uid"] != uid for b in liste)


def test_f09_alerte_objet_hors_ligne(cfg, api, places):
    """BF-11 : la perte brutale d'un objet (message de dernière volonté) crée une alerte."""
    from conftest import client_mqtt
    c = client_mqtt(cfg, "esp32-places", cfg.env["MQTT_ESP32_PLACES_PASSWORD"])
    c.will_set(f"usine/{cfg.zone}/objet/esp32-places/statut", "hors_ligne", qos=1, retain=True)
    c.connect(cfg.hote, cfg.port, 10)
    c.loop_start()
    c.publish(f"usine/{cfg.zone}/objet/esp32-places/statut", "en_ligne", qos=1, retain=True).wait_for_publish(5)
    time.sleep(0.5)
    _, avant = api.req("GET", "/api/alertes")
    dernier_id = avant[0]["id"] if avant else 0
    c.loop_stop()
    c.socket().close()            # coupure brutale : pas de DISCONNECT propre
    trouve = False
    for _ in range(50):
        time.sleep(0.2)
        _, alertes = api.req("GET", "/api/alertes")
        if any(a["id"] > dernier_id and a["type"] == "objet_hors_ligne" for a in alertes):
            trouve = True
            break
    places.client.publish(f"usine/{cfg.zone}/objet/esp32-places/statut", "en_ligne", qos=1, retain=True)
    assert trouve, "aucune alerte objet_hors_ligne"


def test_f10_page_publique_sans_compte_ni_donnee_personnelle(cfg):
    """BF-13, loi 09-08 : page publique accessible sans compte, sans nom de titulaire."""
    code, page = Api(cfg, None, None).req("GET", "/public/parking.html", csrf=False)
    assert code == 200
    assert "emplacements libres" in page.lower()
    assert "titulaire" not in page.lower()


def test_f11_historique_disponible_dans_grafana(cfg):
    """BF-10 : les événements sont historisés dans InfluxDB et interrogeables depuis Grafana."""
    grafana = Api(cfg, cfg.env["GRAFANA_ADMIN_USER"], cfg.env["GRAFANA_ADMIN_PASSWORD"], port=3000)
    requete = {"queries": [{"refId": "A", "datasource": {"uid": "influxdb-parking"},
                            "query": 'from(bucket: "parking") |> range(start: -1h) '
                                     '|> filter(fn: (r) => r._measurement == "acces" and r._field == "compte") '
                                     '|> group() |> count()'}],
               "from": "now-1h", "to": "now"}
    code, corps = grafana.req("POST", "/api/ds/query", requete, csrf=False)
    assert code == 200, corps
    valeurs = corps["results"]["A"]["frames"][0]["data"]["values"]
    assert valeurs and valeurs[-1] and valeurs[-1][0] > 0


def test_f12_canal_temps_reel_de_la_page_publique(cfg, places, barriere):
    """BF-04, BF-13 : le WebSocket public donne l'état des emplacements, sans compte ni donnée personnelle."""
    from conftest import websocket_demander_etat
    tout_liberer(places, barriere)
    places.changer("P3", "occupe")
    time.sleep(0.5)
    statut, etat = websocket_demander_etat(cfg)
    assert " 101 " in statut, statut
    assert etat["places"]["P3"] == "occupe" and etat["libres"] == etat["total"] - 1
    assert "titulaire" not in json.dumps(etat) and "uid" not in json.dumps(etat)
    places.changer("P3", "libre")


def test_f13_page_d_administration(api):
    """BF-04, BF-09, BF-12 : la page d'administration est servie au gestionnaire authentifié."""
    import urllib.request
    r = urllib.request.Request(api.base + "/admin")
    r.add_header("Authorization", api.auth)
    with urllib.request.urlopen(r, context=api.ctx, timeout=10) as rep:
        page = rep.read().decode("utf-8")
        assert rep.status == 200
        assert "Habilitations à la cellule" in page and "Journal des accès" in page


@pytest.mark.skipif(shutil.which("docker") is None, reason="nécessite la commande docker")
def test_f14_reconnexion_apres_redemarrage_du_broker(cfg, places, barriere):
    """BNF-04 : reconnexion automatique en 30 s au plus après un redémarrage du broker."""
    subprocess.run(["docker", "restart", "sp-mosquitto"], check=True, capture_output=True, timeout=60)
    t0 = time.monotonic()
    places.connecte.clear()
    assert places.connecte.wait(30), "le nœud ne s'est pas reconnecté en 30 s"
    delai = time.monotonic() - t0
    # La logique de la passerelle (Node-RED) doit elle aussi être revenue : un changement est de nouveau traité
    for _ in range(30):
        t1 = time.monotonic()
        places.changer("P2", "occupe")
        if barriere.attendre_affichage(t1, str(len(places.etats) - 1), 2) is not None:
            break
        places.changer("P2", "libre")
    else:
        pytest.fail("la passerelle ne traite plus les messages après le redémarrage")
    places.changer("P2", "libre")
    enregistrer_mesure("BNF-04 reconnexion apres redemarrage du broker (s)", round(delai, 2))
    assert delai <= 30
