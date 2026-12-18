// Atelier A (usine 4.0) - noeud ESP32 du stock tampon (WBS 4.2).
//
// Mesure 4 capteurs ultrason HC-SR04 places au-dessus des places de la maquette et publie l'etat
// de chaque place sur usine/<zone>/tampon/<id>/etat ("libre" | "occupe", message retenu).
//  - mediane glissante sur 3 mesures + hysteresis + 2 tours de confirmation : pas de faux changements ;
//  - publication immediate d'un changement (BNF-01 : affichage <= 2 s) et republication toutes les 60 s ;
//  - un capteur sans echo pendant ~3 s est considere en panne : il n'est plus publie, la passerelle
//    leve alors une alerte "capteur muet" (BF-11).
#include <Arduino.h>
#include <ConnexionSecurisee.h>
#include <esp_task_wdt.h>

#include <utility>

#include "config.h"

namespace {

constexpr size_t NB_CAPTEURS = sizeof(CAPTEURS) / sizeof(CAPTEURS[0]);

struct EtatCapteur {
  float fenetre[3] = {0.0f, 0.0f, 0.0f};
  uint32_t nbMesures = 0;
  bool occupe = false;
  bool connu = false;
  uint8_t confirmations = 0;
  uint8_t echecs = 0;
  bool enPanne = false;
};

EtatCapteur etats[NB_CAPTEURS];
ConnexionSecurisee connexion("esp32-places", MQTT_PASSWORD_PLACES);
uint32_t derniereMesure = 0;
uint32_t dernierBattement = 0;

float mesurerCm(const BrochesCapteur& broches) {
  digitalWrite(broches.trig, LOW);
  delayMicroseconds(2);
  digitalWrite(broches.trig, HIGH);
  delayMicroseconds(10);
  digitalWrite(broches.trig, LOW);
  const unsigned long duree = pulseIn(broches.echo, HIGH, ECHO_TIMEOUT_US);
  return duree == 0 ? -1.0f : static_cast<float>(duree) * 0.0343f / 2.0f;
}

float mediane3(const float valeurs[3]) {
  float a = valeurs[0], b = valeurs[1], c = valeurs[2];
  if (a > b) std::swap(a, b);
  if (b > c) std::swap(b, c);
  if (a > b) std::swap(a, b);
  return b;
}

void publierEtat(size_t i) {
  char topic[64];
  snprintf(topic, sizeof topic, "usine/%s/tampon/%s/etat", ZONE, CAPTEURS[i].id);
  connexion.publier(topic, etats[i].occupe ? "occupe" : "libre", true);
}

// Appele a chaque (re)connexion et toutes les 60 s : la passerelle retrouve l'etat complet.
void republierTout() {
  for (size_t i = 0; i < NB_CAPTEURS; ++i) {
    if (etats[i].connu && !etats[i].enPanne) {
      publierEtat(i);
    }
  }
}

void analyser(size_t i, float distanceCm) {
  EtatCapteur& e = etats[i];
  const char* id = CAPTEURS[i].id;

  if (distanceCm < 0.0f) {  // aucun echo : capteur debranche ou defaillant
    if (e.echecs < 255) {
      ++e.echecs;
    }
    if (e.echecs >= ECHECS_AVANT_PANNE && !e.enPanne) {
      e.enPanne = true;
      LOG("[%s] capteur en panne (aucun echo)\n", id);
    }
    return;
  }
  if (e.enPanne) {
    LOG("[%s] capteur de nouveau operationnel\n", id);
    e.enPanne = false;
    e.connu = false;  // l'etat sera republie a la prochaine mediane complete
    e.nbMesures = 0;
  }
  e.echecs = 0;
  e.fenetre[e.nbMesures % 3] = distanceCm;
  ++e.nbMesures;
  if (e.nbMesures < 3) {
    return;
  }

  const float d = mediane3(e.fenetre);
  bool candidat = e.occupe;
  if (!e.occupe && d < SEUIL_OCCUPE_CM) {
    candidat = true;
  } else if (e.occupe && d > SEUIL_OCCUPE_CM + HYSTERESIS_CM) {
    candidat = false;
  }

  if (!e.connu) {
    e.occupe = candidat;
    e.connu = true;
    e.confirmations = 0;
    publierEtat(i);
    LOG("[%s] etat initial : %s (%.1f cm)\n", id, e.occupe ? "occupe" : "libre", d);
    return;
  }
  if (candidat == e.occupe) {
    e.confirmations = 0;
    return;
  }
  if (++e.confirmations >= CONFIRMATIONS) {
    e.occupe = candidat;
    e.confirmations = 0;
    publierEtat(i);
    LOG("[%s] %s (%.1f cm)\n", id, e.occupe ? "occupe" : "libre", d);
  }
}

}  // namespace

void setup() {
#ifndef PRODUCTION
  Serial.begin(115200);
#endif
  pinMode(PIN_LED_STATUT, OUTPUT);
  for (const BrochesCapteur& b : CAPTEURS) {
    pinMode(b.trig, OUTPUT);
    digitalWrite(b.trig, LOW);
    pinMode(b.echo, INPUT);
  }
  esp_task_wdt_init(WDT_TIMEOUT_S, true);
  esp_task_wdt_add(nullptr);

  connexion.demarrer(ZONE, WIFI_SSID, WIFI_PASSWORD, MQTT_HOST, MQTT_PORT, CA_CERT, NTP_SERVER, nullptr,
                     republierTout);
  LOG("Atelier A - noeud stock tampon demarre (%u capteurs, zone %s)\n", static_cast<unsigned>(NB_CAPTEURS), ZONE);
}

void loop() {
  esp_task_wdt_reset();
  connexion.entretenir();
  digitalWrite(PIN_LED_STATUT, connexion.connecte() ? HIGH : ((millis() / 250) % 2 ? HIGH : LOW));

  const uint32_t maintenant = millis();
  if (maintenant - derniereMesure >= PERIODE_MESURE_MS) {
    derniereMesure = maintenant;
    for (size_t i = 0; i < NB_CAPTEURS; ++i) {
      analyser(i, mesurerCm(CAPTEURS[i]));
      delay(10);  // laisse l'echo s'eteindre avant le capteur voisin
    }
  }
  if (maintenant - dernierBattement >= BATTEMENT_MS) {
    dernierBattement = maintenant;
    republierTout();
  }
}
