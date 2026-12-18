"""
Tests de sécurité automatisés de la passerelle (cahier des charges : BNF-05 à BNF-08, BNF-10, section 8.7).
Ils complètent les tests manuels du binôme (Nmap, Wireshark) décrits dans securite/.
"""
import json
import socket
import ssl
import time
import urllib.error
import urllib.request


from conftest import Api, client_mqtt, essai_connexion

ZONE = "atelierA"


def port_ouvert(hote: str, port: int) -> bool:
    try:
        with socket.create_connection((hote, port), timeout=2):
            return True
    except OSError:
        return False


def test_s01_mqtt_en_clair_ferme(cfg):
    """BNF-05 : aucun port MQTT non chiffré (1883) n'est exposé."""
    assert not port_ouvert(cfg.hote, 1883)


def test_s02_base_influxdb_non_exposee(cfg):
    """Durcissement : la base de données n'est pas joignable depuis le réseau."""
    assert not port_ouvert(cfg.hote, 8086)


def test_s03_connexion_mqtt_sans_tls_refusee(cfg):
    """BNF-05 : un client qui parle MQTT en clair sur 8883 n'obtient pas de session."""
    c = client_mqtt(cfg, "esp32-places", cfg.env["MQTT_ESP32_PLACES_PASSWORD"], tls=False)
    resultat = essai_connexion(c, cfg, 4)
    assert resultat is None or isinstance(resultat, Exception) or resultat.is_failure


def test_s04_faux_serveur_detecte(cfg):
    """Protection contre l'interception : le certificat de la passerelle n'est accepté qu'avec la CA du projet."""
    c = client_mqtt(cfg, "esp32-places", cfg.env["MQTT_ESP32_PLACES_PASSWORD"], ca=None)
    resultat = essai_connexion(c, cfg, 4)
    assert isinstance(resultat, ssl.SSLCertVerificationError)


def test_s05_connexion_anonyme_refusee(cfg):
    """BNF-06 : aucun accès anonyme au broker."""
    resultat = essai_connexion(client_mqtt(cfg, None, None), cfg)
    assert resultat is not None and not isinstance(resultat, Exception) and resultat.is_failure


def test_s06_mauvais_mot_de_passe_refuse(cfg):
    """BNF-06 : un objet avec un mauvais mot de passe est rejeté."""
    resultat = essai_connexion(client_mqtt(cfg, "esp32-places", "mauvais-mot-de-passe"), cfg)
    assert resultat is not None and not isinstance(resultat, Exception) and resultat.is_failure


def test_s07_capteur_ne_peut_pas_commander_la_barriere(cfg, observateur):
    """BNF-07 : un capteur qui publie sur le topic de la barrière est rejeté."""
    topic = f"usine/{ZONE}/porte/commande"
    c = client_mqtt(cfg, "esp32-places", cfg.env["MQTT_ESP32_PLACES_PASSWORD"])
    c.connect(cfg.hote, cfg.port, 10)
    c.loop_start()
    time.sleep(0.5)
    t0 = time.monotonic()
    c.publish(topic, "ouvrir", qos=1).wait_for_publish(5)
    time.sleep(1.5)
    c.disconnect()
    c.loop_stop()
    assert "ouvrir" not in observateur.recus_depuis(t0, topic)


def test_s08_barriere_ne_peut_pas_falsifier_une_place(cfg, observateur):
    """BNF-07 : le nœud barrière ne peut pas déclarer une place libre ou occupée."""
    topic = f"usine/{ZONE}/tampon/P4/etat"
    c = client_mqtt(cfg, "esp32-barriere", cfg.env["MQTT_ESP32_BARRIERE_PASSWORD"])
    c.connect(cfg.hote, cfg.port, 10)
    c.loop_start()
    time.sleep(0.5)
    t0 = time.monotonic()
    c.publish(topic, "occupe", qos=1).wait_for_publish(5)
    time.sleep(1.5)
    c.disconnect()
    c.loop_stop()
    assert observateur.recus_depuis(t0, topic) == []


def test_s09_capteur_ne_peut_pas_lire_les_badges(cfg):
    """BNF-07, loi 09-08 : le nœud des places ne peut pas lire les identifiants de badge."""
    recus = []
    c = client_mqtt(cfg, "esp32-places", cfg.env["MQTT_ESP32_PLACES_PASSWORD"])
    c.on_message = lambda cl, u, m: recus.append(m.payload)
    c.connect(cfg.hote, cfg.port, 10)
    c.loop_start()
    c.subscribe(f"usine/{ZONE}/porte/badge", qos=1)
    time.sleep(0.5)
    b = client_mqtt(cfg, "esp32-barriere", cfg.env["MQTT_ESP32_BARRIERE_PASSWORD"])
    b.connect(cfg.hote, cfg.port, 10)
    b.loop_start()
    b.publish(f"usine/{ZONE}/porte/badge", json.dumps({"uid": "0BADC0DE"}), qos=1).wait_for_publish(5)
    time.sleep(1.5)
    for cl in (b, c):
        cl.disconnect()
        cl.loop_stop()
    assert recus == []


def test_s10_api_sans_compte_refusee(cfg):
    """BF-08 : l'API d'administration exige un compte."""
    code, _ = Api(cfg, None, None).req("GET", "/api/badges")
    assert code == 401


def test_s11_api_mauvais_mot_de_passe_refusee(cfg):
    code, _ = Api(cfg, cfg.env["GESTIONNAIRE_USER"], "mauvais").req("GET", "/api/badges")
    assert code == 401


def test_s12_requete_intersite_refusee(api, cfg, observateur):
    """CSRF : une requête sans l'en-tête de l'application n'ouvre pas la barrière."""
    t0 = time.monotonic()
    code, _ = api.req("POST", "/api/porte/ouvrir", {}, csrf=False)
    time.sleep(1)
    assert code == 403
    assert "ouvrir" not in observateur.recus_depuis(t0, f"usine/{ZONE}/porte/commande")


def test_s13_injection_sql_neutralisee(api, cfg, observateur):
    """8.7 (injection) : un identifiant malveillant est filtré, aucune décision n'est prise."""
    code, _ = api.req("POST", "/api/badges", {"uid": "1' OR '1'='1", "titulaire": "x'); DROP TABLE badges;--"})
    assert code == 400
    c = client_mqtt(cfg, "esp32-barriere", cfg.env["MQTT_ESP32_BARRIERE_PASSWORD"])
    c.connect(cfg.hote, cfg.port, 10)
    c.loop_start()
    t0 = time.monotonic()
    c.publish(f"usine/{ZONE}/porte/badge", json.dumps({"uid": "' OR 1=1 --"}), qos=1).wait_for_publish(5)
    time.sleep(1.5)
    c.disconnect()
    c.loop_stop()
    assert observateur.recus_depuis(t0, f"usine/{ZONE}/porte/commande") == []
    code, badges = api.req("GET", "/api/badges")
    assert code == 200 and isinstance(badges, list)


def test_s14_http_en_clair_refuse(cfg):
    """BNF-05 : Node-RED ne répond pas en HTTP non chiffré."""
    try:
        urllib.request.urlopen(f"http://{cfg.hote}:1880/public/parking.html", timeout=5)
        ouvert = True
    except (urllib.error.URLError, ConnectionError, OSError):
        ouvert = False
    assert not ouvert


def test_s15_editeur_node_red_protege(cfg):
    """BNF-10 : l'éditeur Node-RED et son API exigent le compte administrateur."""
    code, _ = Api(cfg, None, None).req("GET", "/editor/flows", csrf=False)
    assert code == 401


def test_s16_grafana_exige_une_authentification(cfg):
    """BF-08 : Grafana en HTTPS, sans accès anonyme."""
    code, _ = Api(cfg, None, None, port=3000).req("GET", "/api/dashboards/uid/smart-parking-zone-a", csrf=False)
    assert code == 401
    code, corps = Api(cfg, cfg.env["GRAFANA_ADMIN_USER"], cfg.env["GRAFANA_ADMIN_PASSWORD"], port=3000) \
        .req("GET", "/api/dashboards/uid/smart-parking-zone-a", csrf=False)
    assert code == 200 and corps["dashboard"]["title"] == "Atelier A - stock tampon et accès"


def test_s17_tls_moderne_negocie(cfg):
    """BNF-05 : la passerelle négocie TLS 1.2 ou 1.3 avec un chiffrement fort."""
    ctx = ssl.create_default_context(cafile=str(cfg.ca))
    with socket.create_connection((cfg.hote, cfg.port), timeout=5) as brut:
        with ctx.wrap_socket(brut, server_hostname=cfg.hote) as tls:
            assert tls.version() in ("TLSv1.2", "TLSv1.3")
            assert "AES" in tls.cipher()[0] or "CHACHA20" in tls.cipher()[0]


def test_s18_entetes_de_securite_de_l_administration(cfg, api):
    """8.7 (applications) : la page d'administration interdit l'intégration en cadre et limite les sources."""
    r = urllib.request.Request(api.base + "/admin")
    r.add_header("Authorization", api.auth)
    with urllib.request.urlopen(r, context=api.ctx, timeout=10) as rep:
        assert rep.headers["X-Frame-Options"] == "DENY"
        assert "default-src 'self'" in rep.headers["Content-Security-Policy"]
        assert rep.headers["X-Content-Type-Options"] == "nosniff"
    code, _ = Api(cfg, None, None).req("GET", "/admin", csrf=False)
    assert code == 401
