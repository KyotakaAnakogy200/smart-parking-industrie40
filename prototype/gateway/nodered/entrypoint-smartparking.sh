#!/bin/sh
# Genere les identifiants des noeuds de configuration de Node-RED (broker MQTT, InfluxDB)
# a partir des variables d'environnement, puis lance Node-RED.
# Aucun secret n'est stocke dans flows.json ni dans le depot Git.
set -eu
CRED=/data/flows_cred.json
umask 077
cat > "$CRED" <<EOF
{
  "sp-mqtt-broker": { "user": "${MQTT_USER}", "password": "${MQTT_PASSWORD}" },
  "sp-influxdb": { "token": "${INFLUXDB_TOKEN}" }
}
EOF
cd /usr/src/node-red
exec ./entrypoint.sh "$@"
