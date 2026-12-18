#!/usr/bin/env bash
# Smart Parking ISGA - PKI de laboratoire de la passerelle edge.
# Cree une autorite de certification (CA) et le certificat serveur utilise par
# Mosquitto (MQTT/TLS), Node-RED et Grafana (HTTPS).
#   GATEWAY_IPS : adresses IP de la passerelle, separees par des virgules
# Usage : bash scripts/gen-certs.sh   (Git Bash sous Windows, ou Linux / Raspberry Pi)
set -euo pipefail
export MSYS_NO_PATHCONV=1          # Git Bash : ne pas convertir "/C=MA/..." en chemin Windows
cd "$(dirname "$0")/.."
mkdir -p certs

IPS="${GATEWAY_IPS:-127.0.0.1}"
DNS_NAMES="localhost mosquitto passerelle.smartparking.local"

if [ ! -f certs/ca.key ]; then
  echo "[certs] creation de l'autorite de certification du laboratoire"
  # Extensions conformes a la RFC 5280 (exigees par les clients TLS stricts : Python 3.13+, navigateurs)
  cat > certs/ca.cnf <<'EOF'
[ req ]
distinguished_name = dn
prompt = no
x509_extensions = v3_ca
[ dn ]
C = MA
O = Smart Parking ISGA
OU = Laboratoire
CN = Smart Parking Lab CA
[ v3_ca ]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, keyCertSign, cRLSign
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
EOF
  openssl req -x509 -new -nodes -newkey rsa:2048 -sha256 -days 825 \
    -keyout certs/ca.key -out certs/ca.crt -config certs/ca.cnf
  rm -f certs/ca.cnf
fi

SAN=""
for d in $DNS_NAMES; do SAN="${SAN}DNS:${d},"; done
# Chaque IP est inscrite deux fois : en iPAddress (navigateurs, Python) et en dNSName, car mbedTLS 2.x
# (pile TLS des ESP32, Arduino core 2.x) ne compare que les noms : un ESP32 qui se connecte par IP
# rejetterait sinon le certificat de la passerelle.
for ip in ${IPS//,/ }; do SAN="${SAN}IP:${ip},DNS:${ip},"; done
SAN="${SAN%,}"

# Fichier d'extensions dans certs/ (chemin relatif : compatible avec l'openssl natif de Windows)
EXT="certs/server.ext"
trap 'rm -f "$EXT" certs/server.csr' EXIT
cat > "$EXT" <<EOF
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = ${SAN}
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid, issuer
EOF

echo "[certs] certificat serveur pour : ${SAN}"
openssl req -new -nodes -newkey rsa:2048 -sha256 \
  -keyout certs/server.key -out certs/server.csr \
  -subj "/C=MA/O=Smart Parking ISGA/CN=passerelle.smartparking.local"
openssl x509 -req -in certs/server.csr -CA certs/ca.crt -CAkey certs/ca.key -CAcreateserial \
  -out certs/server.crt -days 398 -sha256 -extfile "$EXT"

# Lisible par les comptes des conteneurs (mosquitto, node-red, grafana). La cle de la CA reste privee.
chmod 644 certs/ca.crt certs/server.crt certs/server.key
chmod 600 certs/ca.key
openssl verify -CAfile certs/ca.crt certs/server.crt
