# V3 – Prototype de l'atelier connecté (Industrie 4.0) : passerelle edge

État : **passerelle opérationnelle et validée par 39 tests automatiques** (fonctionnels, performance, sécurité,
OPC UA). Elle est fournie avec un simulateur des deux nœuds ESP32 et une **démonstration OPC UA** : un automate de
cellule simulé, lu par la passerelle comme dans une usine réelle. Le firmware des cartes réelles est l'étape suivante.

## 1. Architecture

```mermaid
flowchart LR
  subgraph CELLULE["Cellule 1 - réseau OT"]
    A["Automate de cellule<br/>(simulé : serveur OPC UA)"]
  end
  subgraph OBJETS["VLAN 10 IoT (Wi-Fi isolé)"]
    P["ESP32 nœud stock tampon<br/>4 × HC-SR04"]
    B["ESP32 nœud porte<br/>RFID RC522, IR, servo, LCD"]
  end
  subgraph GW["Passerelle edge (Raspberry Pi ou PC) - Docker Compose"]
    O["Pont OPC UA → MQTT<br/>(client en lecture seule)"]
    M["Mosquitto 2.1<br/>MQTT/TLS 8883<br/>comptes + ACL"]
    N["Node-RED 4<br/>règles, API, pages web<br/>HTTPS 1880"]
    S[("SQLite<br/>badges, journal, alertes")]
    I[("InfluxDB 2.7<br/>historique 30 j<br/>non exposé")]
    G["Grafana 11<br/>HTTPS 3000"]
  end
  A -- "OPC UA signé et chiffré<br/>compte passerelle" --> O
  O -- "TLS, compte esp32-places" --> M
  P -- "TLS, compte esp32-places" --> M
  B <-- "TLS, compte esp32-barriere" --> M
  M <--> N
  N --> S
  N --> I --> G
  U["Responsable d'atelier<br/>(VLAN 20)"] -- HTTPS --> N
  U -- HTTPS --> G
  V["Écran d'atelier<br/>(opérateurs)"] -- "page d'affichage" --> N
```

Le stock tampon de la cellule est alimenté **soit** par le nœud ESP32 (capteurs ajoutés, cas d'un atelier sans
automate), **soit** par le pont OPC UA (capteurs déjà câblés sur l'automate, cas d'une usine réelle). Les deux
publient sur les mêmes topics : le reste de la chaîne ne change pas.

| Service | Rôle | Exposition |
|---|---|---|
| Mosquitto | broker MQTT, TLS 1.2 minimum, aucun accès anonyme, un compte par objet, ACL par topic | 8883/tcp |
| Node-RED | règles métier (stock tampon, badges, stock plein), journal, alertes, API REST, écran d'atelier, page d'administration | 1880/tcp (HTTPS) |
| SQLite | référentiel des badges, journal des accès, alertes (conservation 30 jours) | fichier interne |
| InfluxDB | séries temporelles : emplacements, occupation, accès (sans nom), alertes ; rétention 30 jours | réseau interne uniquement |
| Grafana | supervision et historique, comptes nominatifs | 3000/tcp (HTTPS) |
| Pont OPC UA → MQTT | lit l'automate de cellule en OPC UA et publie l'état du stock tampon en MQTT | aucun port ouvert (client) |

Topics MQTT : voir [`../docs/conventions.md`](../docs/conventions.md). ACL : [`gateway/mosquitto/config/acl`](gateway/mosquitto/config/acl).

## 2. Installation et démarrage

Prérequis : Docker (Docker Desktop sous Windows, `docker` + `docker compose` sur Raspberry Pi OS 64 bits),
Git Bash sous Windows, Python 3.10+ pour le simulateur, la démonstration OPC UA et les tests.

```bash
cd prototype/gateway
# Adresses IP de la passerelle à inscrire dans son certificat (localhost + IP réelle sur le réseau IoT)
GATEWAY_IPS=127.0.0.1,192.168.30.10 bash scripts/init-secrets.sh
docker compose up -d --build
docker compose ps
```

`init-secrets.sh` crée, une seule fois :

- `.env` : tous les mots de passe et le jeton InfluxDB, tirés au hasard (fichier ignoré par Git), y compris le
  mot de passe du compte OPC UA de la passerelle (`OPCUA_PASSERELLE_PASSWORD`) ;
- `certs/` : autorité de certification du laboratoire et certificat serveur conformes RFC 5280 ;
- `mosquitto/config/passwd` : comptes MQTT hachés (PBKDF2-SHA512).

Pour changer l'adresse IP de la passerelle : supprimer `certs/server.*`, relancer `bash scripts/gen-certs.sh`
avec `GATEWAY_IPS`, puis `docker compose up -d --force-recreate`.

## 3. Accès

| Interface | Adresse | Compte (`gateway/.env`) |
|---|---|---|
| Écran d'atelier : emplacements libres (BF-13) | `https://<passerelle>:1880/public/parking.html` | aucun |
| Administration : stock tampon, badges, journal, alertes, ouverture à distance | `https://<passerelle>:1880/admin` | `GESTIONNAIRE_USER` / `GESTIONNAIRE_PASSWORD` |
| Éditeur Node-RED | `https://<passerelle>:1880/editor` | `NODERED_ADMIN_USER` / `NODERED_ADMIN_PASSWORD` |
| Grafana, tableau de bord *Atelier A - stock tampon et accès* | `https://<passerelle>:3000` | `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` |
| Broker MQTT | `mqtts://<passerelle>:8883` | un compte par objet |
| Automate simulé (démonstration OPC UA) | `opc.tcp://<poste>:4840/atelierA/cellule1` | `passerelle` / `OPCUA_PASSERELLE_PASSWORD` |

Le nom du fichier `parking.html` et des comptes `esp32-places` / `esp32-barriere` vient de la première version du
projet ; ils sont gardés tels quels car le firmware, les ACL et les tests s'y réfèrent.

Le certificat est émis par la CA du laboratoire (`gateway/certs/ca.crt`) : le navigateur affiche un avertissement
tant que cette CA n'est pas importée dans ses autorités de confiance. Les ESP32 et le simulateur, eux, vérifient
le certificat avec cette CA.

## 4. Simulateur des ESP32

```bash
cd prototype
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # Linux : .venv/bin/pip
.venv/Scripts/python simulator/simulateur.py demo         # scénario commenté
.venv/Scripts/python simulator/simulateur.py interactif   # occuper P1 | liberer P1 | badge 04A1B2C3 | etat
```

Le simulateur reproduit le comportement prévu du firmware : comptes dédiés, TLS vérifié, états retenus,
battement de cœur toutes les 60 s, message de dernière volonté, reconnexion automatique.

## 5. Démonstration OPC UA : automate de cellule → passerelle → MQTT

Dans une usine réelle, les capteurs du stock tampon sont déjà câblés sur l'automate de la cellule. On ne rajoute
donc pas d'ESP32 : la passerelle **lit l'automate en OPC UA** (lecture seule) et publie les mêmes messages MQTT.
Cette démonstration le montre sans matériel.

| Fichier | Rôle |
|---|---|
| [`opcua/automate_simule.py`](opcua/automate_simule.py) | serveur OPC UA qui joue l'automate : `Cellule1/StockTampon/P1..P4` (booléen, vrai = occupé), `Cellule1/AndonTamponPlein` (calculé par l'automate), `Cellule1/PiecesProduites` (compteur) |
| [`opcua/pont_opcua_mqtt.py`](opcua/pont_opcua_mqtt.py) | client OPC UA de la passerelle : abonnement aux changements, publication sur `usine/atelierA/tampon/{id}/etat` |
| [`opcua/commun.py`](opcua/commun.py) | identités des deux applications, certificats, compte de la passerelle |
| [`tests/test_opcua.py`](tests/test_opcua.py) | 7 tests : sécurité de l'automate et trajet de bout en bout |

Lancement, dans deux terminaux (la passerelle Docker doit tourner) :

```bash
cd prototype
.venv/Scripts/python opcua/automate_simule.py              # terminal 1 : occuper P1 | liberer P1 | piece | etat | quitter
.venv/Scripts/python opcua/pont_opcua_mqtt.py              # terminal 2 : la passerelle lit l'automate
```

`automate_simule.py --auto 4` fait changer un emplacement toutes les 4 secondes (démonstration sans clavier).
L'écran d'atelier, la supervision et Grafana réagissent comme avec le nœud ESP32. Pour éviter deux sources sur les
mêmes emplacements, on lance **soit** le pont OPC UA, **soit** le nœud tampon du simulateur.

**Sécurité de l'automate** (réglages exigés dans le document « Application en usine réelle ») :

- un seul point d'accès, **Basic256Sha256 signé et chiffré** : le mode « None » n'est pas proposé ;
- **certificats** : au premier lancement, chaque application reçoit sa clé et son certificat dans `opcua/pki/`
  (dossier ignoré par Git). L'automate n'accepte que les certificats clients de sa liste de confiance
  (`pki/automate/confiance`), comme un automaticien qui approuve la passerelle une fois ;
- **compte obligatoire** (`passerelle`), pas d'accès anonyme ; mot de passe dans `gateway/.env`, jamais affiché ;
- **lecture seule** : lecture, navigation et abonnement autorisés ; écriture et appel de méthodes refusés.
  La passerelle ne peut donc rien commander sur la cellule ;
- **perte du lien OPC UA** : la passerelle se déclare hors ligne sur MQTT au lieu de republier un état périmé,
  puis retente la connexion (2 s, puis jusqu'à 30 s).

## 6. Tests automatiques

```bash
cd prototype
.venv/Scripts/python -m pytest -v
```

Les tests s'exécutent sur la passerelle démarrée ; les tests OPC UA lancent eux-mêmes l'automate simulé (port 4841)
et le pont. Les mesures sont enregistrées dans `tests/resultats/mesures.json`.

### Résultats du 09/12/2026 (PC de développement, Docker Desktop)

**39 tests sur 39 réussis** (14 fonctionnels, 18 de sécurité, 7 OPC UA).

| Exigence | Mesure | Seuil du cahier | Résultat |
|---|---|---|---|
| BNF-01 changement d'emplacement → affichage | max 0,097 s, moyenne 0,088 s (20 essais) | ≤ 2 s | conforme |
| BNF-02 badge → ordre d'ouverture | max 0,087 s, moyenne 0,049 s (10 essais) | ≤ 1,5 s | conforme |
| BNF-04 reconnexion après redémarrage du broker | 2,29 s | ≤ 30 s | conforme |
| Automate (OPC UA) → broker MQTT | max 0,115 s, moyenne 0,081 s (4 essais) | ≤ 2 s (BNF-01) | conforme |
| 3.3 journalisation des tentatives | 5 tentatives → 5 entrées | 100 % | conforme |

| Domaine | Tests |
|---|---|
| Fonctionnel (BF-01 à BF-13) | badge autorisé, inconnu, désactivé ; stock tampon plein ; affichage ; ouverture à distance tracée ; journal ; gestion des badges ; alerte objet hors ligne ; écran d'atelier ; historique Grafana ; canal temps réel ; page d'administration ; reconnexion |
| Sécurité (BNF-05 à BNF-08, BNF-10, 8.7) | port 1883 fermé ; InfluxDB non exposé ; MQTT sans TLS refusé ; faux serveur détecté ; accès anonyme et mauvais mot de passe refusés ; ACL (capteur → porte, porte → emplacement, lecture des badges) ; API et éditeur protégés ; anti-CSRF ; injection SQL neutralisée ; HTTP en clair refusé ; TLS 1.2/1.3 et chiffrement fort ; en-têtes de sécurité |
| OPC UA | pas de point d'accès non sécurisé ; mauvais mot de passe refusé (`BadUserAccessDenied`) ; accès anonyme refusé (`BadIdentityTokenRejected`) ; certificat non approuvé refusé (`BadCertificateUntrusted`) ; lecture autorisée ; écriture refusée ; automate → MQTT de bout en bout, puis message « hors ligne » du broker après coupure brutale de la passerelle |

Les tests de sécurité manuels (Nmap, Wireshark) sont décrits dans [`../securite/`](../securite/).

## 7. Choix et points d'attention

- **Mosquitto 2.1** exige des fichiers de secrets lisibles par son seul compte : `mosquitto/start.sh` les copie
  dans un espace mémoire du conteneur avec les bons droits (indispensable sous Windows, sans effet négatif sur Linux).
- **Minimisation (loi 09-08)** : les noms des titulaires restent dans SQLite (page d'administration) ; InfluxDB et
  Grafana ne contiennent que l'identifiant du badge ; journal et historique sont purgés après 30 jours.
- **Requêtes SQL paramétrées** (`$1, $2…` liés par SQLite) : le contenu d'un badge ou d'un formulaire n'est jamais
  concaténé dans une requête.
- Le trafic entre conteneurs (Node-RED → InfluxDB) reste sur le réseau Docker interne de la passerelle.
- **Certificat et ESP32** : chaque IP de la passerelle est inscrite deux fois dans le certificat, en adresse et en nom.
  La pile TLS des ESP32 (mbedTLS 2.x) ne compare que les noms et rejetterait sinon la passerelle jointe par son IP.
- **OPC UA avec asyncua** (bibliothèque Python libre) : le même code client fonctionne face à un vrai automate
  (Siemens S7-1200/1500, Schneider M580…), dont le serveur OPC UA est activé et configuré avec les mêmes réglages.
  En usine, le pont peut aussi être fait dans Node-RED (`node-red-contrib-opcua`) ; le script Python a été retenu
  ici parce qu'il se teste automatiquement avec le reste du prototype.
- **Certificats OPC UA autosignés** : suffisants pour la démonstration. En usine, on les fait signer par une
  autorité de l'usine (ou on approuve chaque certificat à la main dans l'automate) et on les renouvelle avant
  expiration (validité d'un an ici).

## 8. Firmware des ESP32

Voir [`firmware/README.md`](firmware/README.md) : câblage des deux cartes, génération de `secrets.h`,
compilation et flashage avec PlatformIO, calibration des capteurs.

## 9. Étapes suivantes

1. Maquette physique, flashage des deux cartes et tests sur le matériel réel
   (taux de détection ≥ 95 % sur 50 essais, BNF-03 ; mêmes tests de recette que ceux du simulateur).
2. Tests de sécurité manuels du binôme et rapport de tests.
3. En usine : activer le serveur OPC UA de l'automate de la cellule pilote, approuver le certificat de la passerelle
   et lancer le pont OPC UA à la place du nœud ESP32 (voir le document « Application en usine réelle »).
