// Atelier A (usine 4.0) - configuration commune des deux noeuds ESP32 (aucun secret dans ce fichier).
#pragma once

#include <Arduino.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "include/secrets.h absent : le generer avec  python scripts/generer_secrets.py --help"
#endif

#ifndef ZONE
#define ZONE "atelierA"
#endif

// Journal serie : coupe dans les environnements *-production (cahier 8.7)
#ifdef PRODUCTION
#define LOG(...) \
  do {           \
  } while (0)
#else
#define LOG(...) Serial.printf(__VA_ARGS__)
#endif

// ---------- Robustesse ----------
constexpr uint32_t WDT_TIMEOUT_S = 30;     // chien de garde materiel : redemarrage si blocage
constexpr uint32_t BATTEMENT_MS = 60000;   // republication periodique de l'etat (comme le simulateur)
constexpr uint8_t PIN_LED_STATUT = 2;      // LED bleue de la carte : fixe = connecte, clignote = connexion

// ---------- Noeud places : 4 capteurs ultrason HC-SR04 ----------
// La broche ECHO sort du 5 V : pont diviseur 1 kOhm / 2 kOhm obligatoire vers l'ESP32 (entrees 3,3 V).
struct BrochesCapteur {
  const char* id;
  uint8_t trig;
  uint8_t echo;
};
constexpr BrochesCapteur CAPTEURS[] = {{"P1", 25, 34}, {"P2", 26, 35}, {"P3", 27, 32}, {"P4", 14, 33}};
constexpr float SEUIL_OCCUPE_CM = 8.0f;       // capteur au-dessus de la place : voiture si distance < seuil
constexpr float HYSTERESIS_CM = 1.5f;         // la place n'est liberee qu'au-dela de seuil + hysteresis
constexpr uint32_t PERIODE_MESURE_MS = 150;   // un tour des 4 capteurs
constexpr uint32_t ECHO_TIMEOUT_US = 25000;   // environ 4 m
constexpr uint8_t CONFIRMATIONS = 2;          // tours concordants avant de publier un changement
constexpr uint8_t ECHECS_AVANT_PANNE = 20;    // environ 3 s sans echo : capteur considere en panne

// ---------- Noeud barriere ----------
constexpr uint8_t PIN_RFID_SS = 5;             // RC522 en SPI (VSPI) : SCK 18, MISO 19, MOSI 23, alimentation 3,3 V
constexpr uint8_t PIN_RFID_RST = 4;
constexpr uint8_t PIN_I2C_SDA = 21;            // ecran LCD 16x2 avec module I2C PCF8574
constexpr uint8_t PIN_I2C_SCL = 22;
constexpr uint8_t LCD_ADRESSE = 0x27;          // 0x3F sur certains modules
constexpr uint8_t PIN_SERVO = 13;              // SG90 alimente en 5 V separe, masse commune
constexpr uint8_t PIN_IR = 27;                 // module IR d'obstacle : LOW = vehicule present
constexpr uint8_t PIN_LED_VERTE = 25;
constexpr uint8_t PIN_LED_ROUGE = 26;
constexpr int ANGLE_FERME = 0;
constexpr int ANGLE_OUVERT = 90;
constexpr uint32_t DELAI_FERMETURE_MS = 8000;  // fermeture automatique si aucun vehicule ne passe
constexpr uint32_t DUREE_MESSAGE_MS = 3000;    // duree d'affichage d'un refus
constexpr uint32_t ANTI_REPETITION_BADGE_MS = 3000;
