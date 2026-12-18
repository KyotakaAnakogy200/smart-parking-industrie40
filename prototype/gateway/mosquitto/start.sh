#!/bin/sh
# Smart Parking ISGA - demarrage du broker.
# Mosquitto 2.1 exige que le fichier de mots de passe, l'ACL et la cle privee ne soient
# lisibles que par le compte "mosquitto". Les montages depuis Windows ne permettent pas
# de fixer ces droits : on copie donc config et certificats dans un tmpfs du conteneur,
# avec les bons proprietaires et permissions, avant de lancer le broker.
set -eu
cp /mosquitto/config-src/mosquitto.conf /mosquitto/config-src/acl /mosquitto/config-src/passwd /mosquitto/config/
cp /mosquitto/certs-src/ca.crt /mosquitto/certs-src/server.crt /mosquitto/certs-src/server.key /mosquitto/certs/
chown -R mosquitto:mosquitto /mosquitto/config /mosquitto/certs /mosquitto/data
chmod 700 /mosquitto/config /mosquitto/certs
chmod 600 /mosquitto/config/passwd /mosquitto/config/acl /mosquitto/certs/server.key
chmod 644 /mosquitto/config/mosquitto.conf /mosquitto/certs/ca.crt /mosquitto/certs/server.crt
exec /docker-entrypoint.sh /usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf
