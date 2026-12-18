#!/usr/bin/env bash
# Smart Parking ISGA - initialisation des secrets de la passerelle (a lancer une seule fois).
#  1. cree .env avec des mots de passe aleatoires (s'il n'existe pas deja) ;
#  2. cree la PKI (scripts/gen-certs.sh) ;
#  3. cree le fichier de mots de passe Mosquitto (haches par mosquitto_passwd).
# Usage : GATEWAY_IPS=127.0.0.1,192.168.30.10 bash scripts/init-secrets.sh
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."

gen() { openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c "${1:-20}"; }

if [ ! -f .env ]; then
  echo "[secrets] creation de .env"
  cat > .env <<EOF
# Genere par scripts/init-secrets.sh le $(date '+%Y-%m-%d %H:%M') - NE JAMAIS COMMITER
BIND_ADDRESS=0.0.0.0
GATEWAY_IPS=${GATEWAY_IPS:-127.0.0.1}

MQTT_NODERED_PASSWORD=$(gen)
MQTT_ESP32_PLACES_PASSWORD=$(gen)
MQTT_ESP32_BARRIERE_PASSWORD=$(gen)
MQTT_SUPERVISION_PASSWORD=$(gen)

INFLUXDB_ADMIN_USER=admin
INFLUXDB_ADMIN_PASSWORD=$(gen)
INFLUXDB_TOKEN=$(gen 40)

NODERED_ADMIN_USER=admin
NODERED_ADMIN_PASSWORD=$(gen)
GESTIONNAIRE_USER=gestionnaire
GESTIONNAIRE_PASSWORD=$(gen)

GRAFANA_ADMIN_USER=admin
GRAFANA_ADMIN_PASSWORD=$(gen)

NB_PLACES=4
CAPTEUR_MUET_S=150

# Demonstration OPC UA : compte de la passerelle sur l'automate simule
OPCUA_PASSERELLE_PASSWORD=$(gen)
EOF
else
  echo "[secrets] .env existe deja : conserve"
fi

set -a; . ./.env; set +a
bash scripts/gen-certs.sh

echo "[secrets] fichier de mots de passe Mosquitto"
HOST_CFG="$(pwd -W 2>/dev/null || pwd)/mosquitto/config"
docker run --rm -v "${HOST_CFG}:/cfg" eclipse-mosquitto:2 sh -c "
  set -e
  rm -f /cfg/passwd && touch /cfg/passwd && chmod 600 /cfg/passwd
  mosquitto_passwd -b /cfg/passwd nodered        '${MQTT_NODERED_PASSWORD}'
  mosquitto_passwd -b /cfg/passwd esp32-places   '${MQTT_ESP32_PLACES_PASSWORD}'
  mosquitto_passwd -b /cfg/passwd esp32-barriere '${MQTT_ESP32_BARRIERE_PASSWORD}'
  mosquitto_passwd -b /cfg/passwd supervision    '${MQTT_SUPERVISION_PASSWORD}'
"
echo "[secrets] termine. Demarrer la passerelle : docker compose up -d --build"
