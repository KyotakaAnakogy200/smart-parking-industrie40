# Atelier connecté Industrie 4.0 – infrastructure IoT industrielle sécurisée

Conception, simulation et prototype d'une infrastructure IoT industrielle sécurisée : capteurs ESP32, passerelle edge
conteneurisée, réseau segmenté selon le modèle de Purdue et pont OPC UA vers MQTT.

Projet du cycle ingénieur Cybersécurité (ISGA, 2026), réalisé en binôme. Ce dépôt contient ma partie : architecture
réseau, prototype (passerelle, firmware, simulateur, OPC UA) et gestion de projet.

![Topologie de l'atelier en zones Purdue](simulation-packet-tracer/captures/topologie-atelier-zones-purdue.png)

## Ce que fait le projet

| Lot | Réalisation |
|---|---|
| Infrastructure simulée | Topologie Packet Tracer : VLAN, OSPF, pare-feu ASA, réseau mobile, objets IIoT, zones et conduits |
| Passerelle edge | Docker Compose : Mosquitto (TLS, ACL par objet), Node-RED, InfluxDB, Grafana |
| Firmware | Deux nœuds ESP32 (PlatformIO) : places de parking et barrière, connexion MQTT chiffrée |
| Industrie 4.0 | Automate de cellule simulé et pont OPC UA → MQTT |
| Tests | Tests fonctionnels, de sécurité et OPC UA automatisés (pytest) |

## Technologies

`ESP32` `PlatformIO` `MQTT` `TLS` `Mosquitto` `Node-RED` `InfluxDB` `Grafana` `Docker` `OPC UA` `Python` `pytest`
`Cisco Packet Tracer` `ASA` `VLAN` `OSPF`

## Sécurité dès la conception

- Chiffrement TLS entre objets et passerelle, avec une autorité de certification générée localement.
- Un compte MQTT et une ACL par objet : un capteur ne publie que sur ses propres sujets.
- Aucun secret dans le dépôt : `.env`, clés et certificats sont générés localement par
  [`init-secrets.sh`](prototype/gateway/scripts/init-secrets.sh) et [`gen-certs.sh`](prototype/gateway/scripts/gen-certs.sh).
- Segmentation du réseau industriel en zones et conduits (modèle de Purdue).

## Démarrage du prototype

```bash
cd prototype/gateway
./scripts/init-secrets.sh            # genere .env (mots de passe aleatoires)
./scripts/gen-certs.sh               # autorite de certification et certificats TLS
docker compose up -d                 # Mosquitto, Node-RED, InfluxDB, Grafana
python ../simulator/simulateur.py    # objets simules, sans materiel
```

Détails : [`prototype/README.md`](prototype/README.md) · simulation réseau :
[`simulation-packet-tracer/README.md`](simulation-packet-tracer/README.md) · firmware :
[`prototype/firmware/README.md`](prototype/firmware/README.md).

## Organisation

| Dossier | Contenu |
|---|---|
| [`simulation-packet-tracer/`](simulation-packet-tracer/) | Topologie, configurations, plan de tests |
| [`prototype/gateway/`](prototype/gateway/) | Passerelle edge conteneurisée |
| [`prototype/firmware/`](prototype/firmware/) | Firmware des deux nœuds ESP32 |
| [`prototype/opcua/`](prototype/opcua/) | Automate simulé et pont OPC UA → MQTT |
| [`prototype/tests/`](prototype/tests/) | Tests automatisés |
| [`seminaire/`](seminaire/) | Séminaire Industrie 4.0 |
| [`docs/`](docs/) | Conventions et décisions |

## Auteur

**LOUA Pépé Marcel** – élève ingénieur en cybersécurité, ISGA ·
[LinkedIn](https://www.linkedin.com/in/pepe-marcel-loua-825aa3277)
