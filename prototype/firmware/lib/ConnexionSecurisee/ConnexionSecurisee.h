// Atelier A (usine 4.0) - connexion securisee commune aux deux noeuds ESP32.
//
//  - Wi-Fi en mode station, reconnexion automatique ;
//  - heure synchronisee par NTP (horodatage des evenements, BNF-09) ;
//  - MQTT sur TLS avec verification du certificat de la passerelle par la CA du projet (BNF-05) ;
//  - un compte par objet (BNF-06) et message de derniere volonte "hors_ligne" (BF-11) ;
//  - reconnexion MQTT non bloquante, delai croissant de 1 s a 15 s (BNF-04 : <= 30 s).
#pragma once

#include <Arduino.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>

#ifdef PRODUCTION
#define SP_LOG(...) \
  do {              \
  } while (0)
#else
#define SP_LOG(...) Serial.printf(__VA_ARGS__)
#endif

class ConnexionSecurisee {
 public:
  using SurMessage = void (*)(const char* topic, const char* message);
  using SurConnexion = void (*)();

  // `identifiant` sert a la fois d'identifiant client MQTT et de nom de compte sur le broker.
  ConnexionSecurisee(const char* identifiant, const char* motDePasse);

  void demarrer(const char* zone, const char* ssid, const char* motDePasseWifi, const char* hote, uint16_t port,
                const char* certificatCA, const char* serveurNtp, SurMessage surMessage, SurConnexion surConnexion);

  // A appeler a chaque tour de loop() : maintient Wi-Fi et MQTT, traite les messages recus.
  void entretenir();

  bool connecte();
  bool publier(const char* topic, const char* message, bool retenu);
  bool abonner(const char* topic);

 private:
  static void rappelPubSub(char* topic, uint8_t* donnees, unsigned int longueur);
  bool connecterMqtt();

  static ConnexionSecurisee* instance_;
  const char* identifiant_;
  const char* motDePasse_;
  const char* hote_ = nullptr;
  uint16_t port_ = 8883;
  const char* serveurNtp_ = nullptr;
  char topicStatut_[96] = "";
  WiFiClientSecure tls_;
  PubSubClient mqtt_;
  SurMessage surMessage_ = nullptr;
  SurConnexion surConnexion_ = nullptr;
  uint32_t prochainEssai_ = 0;
  uint32_t delai_ = 1000;
  bool ntpDemande_ = false;
  bool wifiAnnonce_ = false;
  bool mqttAnnonce_ = false;
};
