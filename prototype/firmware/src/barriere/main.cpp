// Atelier A (usine 4.0) - noeud ESP32 de la porte de cellule (WBS 4.2).
//
//  - lit les badges RFID (RC522) et publie leur UID ; la decision est prise par la passerelle (BF-05) ;
//  - execute les ordres recus : "ouvrir" ou "refuser:<motif>" (BF-05, BF-06) ;
//  - affiche le nombre de places libres et les motifs de refus sur l'ecran LCD 16x2 (BF-03) ;
//  - ne referme jamais la barriere sur un vehicule (capteur IR) et signale le passage ;
//  - sans liaison avec la passerelle, l'acces est suspendu : la barriere reste fermee (securite par defaut).
#include <Arduino.h>
#include <ConnexionSecurisee.h>
#include <ESP32Servo.h>
#include <LiquidCrystal_I2C.h>
#include <MFRC522.h>
#include <SPI.h>
#include <Wire.h>
#include <esp_task_wdt.h>
#include <time.h>

#include "config.h"

namespace {

MFRC522 lecteur(PIN_RFID_SS, PIN_RFID_RST);
LiquidCrystal_I2C ecran(LCD_ADRESSE, 16, 2);
Servo servo;
ConnexionSecurisee connexion("esp32-barriere", MQTT_PASSWORD_BARRIERE);

char topicBadge[64];
char topicPassage[64];
char topicCommande[64];
char topicAfficheur[64];

enum class Barriere { Fermee, Ouverte };
Barriere barriere = Barriere::Fermee;
uint32_t ouvertureMs = 0;
bool vehiculeVu = false;
char placesLibres[8] = "?";
uint32_t finMessageMs = 0;
bool etaitConnecte = false;

void afficher(const char* ligne1, const char* ligne2) {
  ecran.clear();
  ecran.setCursor(0, 0);
  ecran.print(ligne1);
  ecran.setCursor(0, 1);
  ecran.print(ligne2);
}

void afficherAccueil() {
  if (!connexion.connecte()) {
    afficher("Hors ligne", "Acces suspendu");
  } else if (strcmp(placesLibres, "0") == 0) {
    afficher("TAMPON PLEIN", "Ralentir l amont");
  } else {
    char ligne[17];
    snprintf(ligne, sizeof ligne, "Empl. libres %s", placesLibres);
    afficher("Atelier A", ligne);
  }
}

const char* libelleRefus(const char* motif) {
  if (strcmp(motif, "badge_inconnu") == 0) return "Badge inconnu";
  if (strcmp(motif, "badge_desactive") == 0) return "Badge desactive";
  if (strcmp(motif, "tampon_plein") == 0) return "Tampon plein";
  return "Acces refuse";
}

void ouvrir() {
  servo.write(ANGLE_OUVERT);
  barriere = Barriere::Ouverte;
  ouvertureMs = millis();
  vehiculeVu = false;
  digitalWrite(PIN_LED_ROUGE, LOW);
  digitalWrite(PIN_LED_VERTE, HIGH);
  afficher("Bienvenue", "Passez...");
  LOG("[barriere] ouverte\n");
}

void fermer() {
  servo.write(ANGLE_FERME);
  barriere = Barriere::Fermee;
  digitalWrite(PIN_LED_VERTE, LOW);
  afficherAccueil();
  LOG("[barriere] fermee\n");
}

void surMessage(const char* topic, const char* message) {
  if (strcmp(topic, topicCommande) == 0) {
    if (strcmp(message, "ouvrir") == 0) {
      ouvrir();
    } else if (strncmp(message, "refuser:", 8) == 0) {
      digitalWrite(PIN_LED_ROUGE, HIGH);
      afficher("Acces refuse", libelleRefus(message + 8));
      finMessageMs = millis() + DUREE_MESSAGE_MS;
      LOG("[barriere] refus : %s\n", message + 8);
    }
  } else if (strcmp(topic, topicAfficheur) == 0) {
    strncpy(placesLibres, message, sizeof placesLibres - 1);
    placesLibres[sizeof placesLibres - 1] = '\0';
    if (barriere == Barriere::Fermee && finMessageMs == 0) {
      afficherAccueil();
    }
  }
}

void surConnexion() {
  connexion.abonner(topicCommande);
  connexion.abonner(topicAfficheur);
}

void lireBadge() {
  if (!lecteur.PICC_IsNewCardPresent() || !lecteur.PICC_ReadCardSerial()) {
    return;
  }
  char uid[21] = "";
  for (byte i = 0; i < lecteur.uid.size && i < 10; ++i) {
    snprintf(uid + 2 * i, sizeof uid - 2 * i, "%02X", lecteur.uid.uidByte[i]);
  }
  lecteur.PICC_HaltA();
  lecteur.PCD_StopCrypto1();

  static char dernierUid[21] = "";
  static uint32_t dernierBadgeMs = 0;
  if (strcmp(uid, dernierUid) == 0 && millis() - dernierBadgeMs < ANTI_REPETITION_BADGE_MS) {
    return;  // meme badge laisse sur le lecteur
  }
  strncpy(dernierUid, uid, sizeof dernierUid);
  dernierBadgeMs = millis();

  if (!connexion.connecte()) {
    afficher("Hors ligne", "Acces suspendu");
    finMessageMs = millis() + DUREE_MESSAGE_MS;
    return;
  }
  const time_t maintenant = time(nullptr);
  char json[64];
  snprintf(json, sizeof json, "{\"uid\":\"%s\",\"ts\":%ld}", uid,
           static_cast<long>(maintenant > 1700000000 ? maintenant : 0));
  connexion.publier(topicBadge, json, false);
  afficher("Badge lu", "Verification...");
  LOG("[badge] %s\n", uid);
}

void surveillerBarriere() {
  if (barriere != Barriere::Ouverte) {
    return;
  }
  const bool vehiculePresent = digitalRead(PIN_IR) == LOW;
  if (vehiculePresent) {
    vehiculeVu = true;
    return;  // jamais de fermeture sur un vehicule
  }
  if (vehiculeVu) {
    connexion.publier(topicPassage, "entree", false);
    fermer();
  } else if (millis() - ouvertureMs > DELAI_FERMETURE_MS) {
    fermer();
  }
}

}  // namespace

void setup() {
#ifndef PRODUCTION
  Serial.begin(115200);
#endif
  pinMode(PIN_LED_STATUT, OUTPUT);
  pinMode(PIN_LED_VERTE, OUTPUT);
  pinMode(PIN_LED_ROUGE, OUTPUT);
  pinMode(PIN_IR, INPUT);

  snprintf(topicBadge, sizeof topicBadge, "usine/%s/porte/badge", ZONE);
  snprintf(topicPassage, sizeof topicPassage, "usine/%s/porte/passage", ZONE);
  snprintf(topicCommande, sizeof topicCommande, "usine/%s/porte/commande", ZONE);
  snprintf(topicAfficheur, sizeof topicAfficheur, "usine/%s/afficheur/emplacements_libres", ZONE);

  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  ecran.init();
  ecran.backlight();
  afficher("Atelier A", "Demarrage...");

  SPI.begin();
  lecteur.PCD_Init();

  ESP32PWM::allocateTimer(0);
  servo.setPeriodHertz(50);
  servo.attach(PIN_SERVO, 500, 2400);
  servo.write(ANGLE_FERME);

  esp_task_wdt_init(WDT_TIMEOUT_S, true);
  esp_task_wdt_add(nullptr);

  connexion.demarrer(ZONE, WIFI_SSID, WIFI_PASSWORD, MQTT_HOST, MQTT_PORT, CA_CERT, NTP_SERVER, surMessage,
                     surConnexion);
  LOG("Atelier A - noeud porte de cellule demarre (zone %s)\n", ZONE);
}

void loop() {
  esp_task_wdt_reset();
  connexion.entretenir();

  const bool connecte = connexion.connecte();
  digitalWrite(PIN_LED_STATUT, connecte ? HIGH : ((millis() / 250) % 2 ? HIGH : LOW));
  if (connecte != etaitConnecte) {
    etaitConnecte = connecte;
    if (barriere == Barriere::Fermee) {
      afficherAccueil();
    }
  }

  lireBadge();
  surveillerBarriere();

  if (finMessageMs != 0 && static_cast<int32_t>(millis() - finMessageMs) >= 0) {
    finMessageMs = 0;
    digitalWrite(PIN_LED_ROUGE, LOW);
    if (barriere == Barriere::Fermee) {
      afficherAccueil();
    }
  }
}
