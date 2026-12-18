// Modele de include/secrets.h (ce dernier est ignore par Git).
// Le plus simple : le generer a partir des secrets de la passerelle :
//   python scripts/generer_secrets.py --wifi-ssid "SP-IOT" --wifi-password "..." --mqtt-host 192.168.30.10
#pragma once

#define WIFI_SSID "SP-IOT"
#define WIFI_PASSWORD "a-remplacer"

// IP ou nom inscrit dans le certificat de la passerelle (GATEWAY_IPS lors de scripts/gen-certs.sh)
#define MQTT_HOST "192.168.30.10"
#define MQTT_PORT 8883
#define NTP_SERVER "pool.ntp.org"

// Chaque binaire n'embarque que le mot de passe de son propre noeud (macros non utilisees = absentes)
#define MQTT_PASSWORD_PLACES "a-remplacer"
#define MQTT_PASSWORD_BARRIERE "a-remplacer"

// Contenu de prototype/gateway/certs/ca.crt (CA du laboratoire)
static const char CA_CERT[] = R"PEM(-----BEGIN CERTIFICATE-----
a-remplacer
-----END CERTIFICATE-----
)PEM";
