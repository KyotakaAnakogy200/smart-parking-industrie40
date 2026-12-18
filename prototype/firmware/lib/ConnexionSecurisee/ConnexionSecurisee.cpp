#include "ConnexionSecurisee.h"

#include <time.h>

ConnexionSecurisee* ConnexionSecurisee::instance_ = nullptr;

namespace {
constexpr uint32_t DELAI_MIN_MS = 1000;
constexpr uint32_t DELAI_MAX_MS = 15000;
}  // namespace

ConnexionSecurisee::ConnexionSecurisee(const char* identifiant, const char* motDePasse)
    : identifiant_(identifiant), motDePasse_(motDePasse), mqtt_(tls_) {}

void ConnexionSecurisee::demarrer(const char* zone, const char* ssid, const char* motDePasseWifi, const char* hote,
                                  uint16_t port, const char* certificatCA, const char* serveurNtp,
                                  SurMessage surMessage, SurConnexion surConnexion) {
  instance_ = this;
  hote_ = hote;
  port_ = port;
  serveurNtp_ = serveurNtp;
  surMessage_ = surMessage;
  surConnexion_ = surConnexion;
  snprintf(topicStatut_, sizeof topicStatut_, "usine/%s/objet/%s/statut", zone, identifiant_);

  WiFi.mode(WIFI_STA);
  WiFi.setHostname(identifiant_);
  WiFi.setAutoReconnect(true);
  WiFi.begin(ssid, motDePasseWifi);

  // Sans CA, WiFiClientSecure accepterait n'importe quel serveur : on fixe celle du projet.
  tls_.setCACert(certificatCA);
  tls_.setHandshakeTimeout(10);

  mqtt_.setServer(hote_, port_);
  mqtt_.setCallback(rappelPubSub);
  mqtt_.setBufferSize(512);
  mqtt_.setKeepAlive(30);
  mqtt_.setSocketTimeout(10);
}

bool ConnexionSecurisee::connecte() { return mqtt_.connected(); }

void ConnexionSecurisee::entretenir() {
  if (WiFi.status() != WL_CONNECTED) {
    if (wifiAnnonce_) {
      SP_LOG("[wifi] liaison perdue, reconnexion automatique\n");
      wifiAnnonce_ = false;
    }
    return;
  }
  if (!wifiAnnonce_) {
    SP_LOG("[wifi] connecte, adresse %s\n", WiFi.localIP().toString().c_str());
    wifiAnnonce_ = true;
  }
  if (!ntpDemande_) {
    configTime(0, 0, serveurNtp_);
    ntpDemande_ = true;
  }

  if (mqtt_.connected()) {
    mqtt_.loop();
    return;
  }
  if (mqttAnnonce_) {
    SP_LOG("[mqtt] connexion perdue (etat %d)\n", mqtt_.state());
    mqttAnnonce_ = false;
  }
  const uint32_t maintenant = millis();
  if (static_cast<int32_t>(maintenant - prochainEssai_) < 0) {
    return;
  }
  if (connecterMqtt()) {
    delai_ = DELAI_MIN_MS;
    mqttAnnonce_ = true;
  } else {
    prochainEssai_ = maintenant + delai_;
    delai_ = (delai_ * 2 > DELAI_MAX_MS) ? DELAI_MAX_MS : delai_ * 2;
  }
}

bool ConnexionSecurisee::connecterMqtt() {
  SP_LOG("[mqtt] connexion TLS a %s:%u en tant que %s\n", hote_, port_, identifiant_);
  const bool ok =
      mqtt_.connect(identifiant_, identifiant_, motDePasse_, topicStatut_, 1, true, "hors_ligne", true);
  if (!ok) {
    char erreurTls[100] = "";
    const int codeTls = tls_.lastError(erreurTls, sizeof erreurTls);
    SP_LOG("[mqtt] echec : etat %d, TLS %d (%s)\n", mqtt_.state(), codeTls, erreurTls);
    return false;
  }
  mqtt_.publish(topicStatut_, "en_ligne", true);
  SP_LOG("[mqtt] connecte\n");
  if (surConnexion_ != nullptr) {
    surConnexion_();
  }
  return true;
}

bool ConnexionSecurisee::publier(const char* topic, const char* message, bool retenu) {
  return mqtt_.connected() && mqtt_.publish(topic, message, retenu);
}

bool ConnexionSecurisee::abonner(const char* topic) { return mqtt_.subscribe(topic, 1); }

void ConnexionSecurisee::rappelPubSub(char* topic, uint8_t* donnees, unsigned int longueur) {
  if (instance_ == nullptr || instance_->surMessage_ == nullptr) {
    return;
  }
  char message[128];
  const unsigned int n = longueur < sizeof(message) - 1 ? longueur : sizeof(message) - 1;
  memcpy(message, donnees, n);
  message[n] = '\0';
  instance_->surMessage_(topic, message);
}
