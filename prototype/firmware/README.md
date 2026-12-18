# V3 – Firmware des nœuds ESP32

Deux programmes PlatformIO (Arduino) pour **ESP32 DevKit V1**, qui se comportent exactement comme le simulateur
validé par les tests de la passerelle : mêmes topics, mêmes comptes MQTT, TLS vérifié avec la CA du projet,
message de dernière volonté, reconnexion automatique.

| Nœud | Programme | Rôle |
|---|---|---|
| Places | [`src/places/main.cpp`](src/places/main.cpp) | 4 capteurs ultrason HC-SR04, état libre / occupé de chaque place |
| Barrière | [`src/barriere/main.cpp`](src/barriere/main.cpp) | lecteur RFID RC522, servomoteur SG90, écran LCD 16×2 I2C, capteur IR de passage, LED |
| Commun | [`lib/ConnexionSecurisee/`](lib/ConnexionSecurisee/) | Wi-Fi, NTP, MQTT sur TLS, compte dédié, dernière volonté, reconnexion |

Réglages (broches, seuils, délais) : [`include/config.h`](include/config.h). Aucun secret dans le dépôt :
`include/secrets.h` est généré localement et ignoré par Git.

## 1. Câblage du nœud places

| HC-SR04 | Place | TRIG → GPIO | ECHO → GPIO (via pont diviseur) | Alimentation |
|---|---|---|---|---|
| Capteur 1 | P1 | 25 | 34 | VCC 5 V (VIN), GND |
| Capteur 2 | P2 | 26 | 35 | 5 V, GND |
| Capteur 3 | P3 | 27 | 32 | 5 V, GND |
| Capteur 4 | P4 | 14 | 33 | 5 V, GND |

**ECHO sort en 5 V, l'ESP32 n'accepte que 3,3 V** : sur chaque ECHO, une résistance de 1 kΩ en série vers la
broche GPIO et une résistance de 2 kΩ de la broche GPIO vers GND. Les GPIO 34 et 35 sont des entrées seules,
ce qui convient aux signaux ECHO.

Chaque capteur est fixé au-dessus de sa place, orienté vers le sol de la maquette. La LED bleue de la carte (GPIO 2)
reste fixe quand le nœud est connecté à la passerelle et clignote pendant la connexion.

## 2. Câblage du nœud barrière

| Composant | Broche du composant | GPIO de l'ESP32 | Alimentation |
|---|---|---|---|
| RFID RC522 | SDA (SS) | 5 | **3,3 V uniquement** |
| | SCK / MOSI / MISO | 18 / 23 / 19 | |
| | RST | 4 | |
| Écran LCD 16×2 + module I2C | SDA / SCL | 21 / 22 | 5 V (voir remarque) |
| Servomoteur SG90 | signal (orange) | 13 | **5 V séparé**, masse commune |
| Module IR d'obstacle | OUT (LOW = obstacle) | 27 | 3,3 V |
| LED verte (accès autorisé) | anode via 220 Ω | 25 | |
| LED rouge (accès refusé) | anode via 220 Ω | 26 | |

Remarques :

- Le RC522 est détruit s'il est alimenté en 5 V.
- Le servomoteur tire des pointes de courant : l'alimenter par une source 5 V distincte (ou le 5 V de l'alimentation
  de la maquette) et relier toutes les masses. L'alimenter par la carte provoque des redémarrages.
- Le module I2C de l'écran tire souvent SDA/SCL à 5 V : intercaler un adaptateur de niveaux 5 V ↔ 3,3 V, ou
  retirer ses résistances de rappel. L'adresse I2C est 0x27 ou 0x3F (`LCD_ADRESSE` dans `config.h`).

## 3. Configuration

```bash
cd prototype/firmware
python scripts/generer_secrets.py --wifi-ssid "SP-IOT" --wifi-password "<mot de passe Wi-Fi>" --mqtt-host 192.168.30.10
```

Le script lit les mots de passe des deux comptes MQTT dans `gateway/.env` et la CA dans `gateway/certs/ca.crt`.
Il prévient si l'adresse donnée n'est pas inscrite dans le certificat de la passerelle. Dans ce cas, refaire le
certificat avec la bonne IP (`GATEWAY_IPS=127.0.0.1,<ip> bash scripts/gen-certs.sh` dans `gateway/`), puis
redémarrer la passerelle.

Le serveur NTP (`--ntp`) doit être joignable depuis le réseau IoT : l'heure sert à horodater les badges.

## 4. Compilation et flashage

```bash
cd prototype/firmware
pio run                                   # compile les deux nœuds
pio run -e noeud-places -t upload         # carte branchée en USB
pio run -e noeud-barriere -t upload
pio device monitor                        # journal série à 115200 bauds
```

Pour la démonstration finale, les environnements `noeud-places-production` et `noeud-barriere-production`
compilent sans aucun journal série (cahier des charges, section 8.7).

## 5. Calibration des places (BNF-03 : ≥ 95 % de détections correctes)

1. Flasher le nœud places en version normale et ouvrir le moniteur série.
2. Pour chaque place, relever la distance affichée à vide puis avec la voiture miniature.
3. Régler `SEUIL_OCCUPE_CM` à mi-chemin entre les deux valeurs (par défaut 8 cm, hystérésis 1,5 cm).
4. Faire les 50 essais de la recette (poser / retirer une voiture) et noter les détections correctes.

Le nœud ne publie un changement qu'après 3 mesures (médiane) et 2 tours concordants, environ 0,5 s.
L'affichage reste donc bien sous les 2 s exigés : la passerelle répond elle-même en moins de 0,1 s.

## 6. Comportements de sécurité

| Situation | Comportement |
|---|---|
| Certificat de la passerelle inconnu (faux serveur) | connexion refusée par l'ESP32 |
| Passerelle ou Wi-Fi coupé | nouvelle tentative toutes les 1 à 15 s ; la barrière reste fermée, l'écran affiche « Hors ligne – Accès suspendu » |
| Coupure brutale d'un nœud | le broker publie son statut « hors_ligne » ; la passerelle crée une alerte |
| Capteur ultrason débranché | le nœud cesse de publier cette place ; la passerelle signale un capteur muet |
| Véhicule sous la barrière | fermeture impossible tant que le capteur IR détecte un obstacle |
| Programme bloqué | redémarrage par le chien de garde matériel après 30 s |

Limites connues :

- Les messages des nœuds sont publiés en QoS 0, car PubSubClient ne publie pas en QoS 1. Les états des places
  sont retenus et republiés toutes les 60 s, et un badge perdu se représente.
- Les badges MIFARE Classic 13,56 MHz peuvent être clonés (test M10 de `securite/`).
- La mise à jour à distance signée (OTA) reste une piste d'évolution.
