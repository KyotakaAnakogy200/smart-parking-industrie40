# V3 – Recette sur la maquette réelle

Reprise du tableau 11.1 du cahier des charges, à dérouler une fois les deux ESP32 flashés et la passerelle démarrée.
Les mêmes scénarios ont déjà été validés avec le simulateur (`tests/`, 32 tests réussis le 30/11/2026) :
la recette vérifie maintenant les capteurs et actionneurs physiques.

Date : ............  Lieu : ............  Opérateurs : Marcel LOUA et son binôme

| # | Test | Exigences | Manipulation | Résultat attendu | Mesure / observation | Verdict |
|---|---|---|---|---|---|---|
| R1 | Détection des places | BF-01, BNF-03 | poser puis retirer une voiture sur chaque place, 50 fois au total (12 ou 13 par place) | ≥ 95 % de détections correctes (≥ 48 / 50) | ...... / 50 | |
| R2 | Délai d'affichage | BF-04, BNF-01 | chronométrer (vidéo au ralenti) 20 changements : voiture posée → page publique et écran LCD à jour | ≤ 2 s à chaque essai | max ...... s | |
| R3 | Badge autorisé | BF-05, BNF-02 | présenter un badge enregistré, 10 fois | barrière ouverte en ≤ 1,5 s | max ...... s | |
| R4 | Badge inconnu | BF-05, BF-07 | présenter un badge non enregistré | « Accès refusé – Badge inconnu », barrière fermée, ligne dans le journal | | |
| R5 | Parking complet | BF-06 | occuper les 4 places, présenter un badge autorisé | « PARKING COMPLET », refus journalisé | | |
| R6 | Fermeture sûre | 8.7 | ouvrir, laisser un objet devant le capteur IR plus de 8 s | la barrière reste ouverte tant que l'obstacle est là, puis se ferme | | |
| R7 | Coupure Wi-Fi | BNF-04 | éteindre le point d'accès 10 s puis le rallumer | reconnexion automatique en ≤ 30 s, état republié | ...... s | |
| R8 | Redémarrage de la passerelle | BNF-04 | `docker compose restart mosquitto` | reconnexion en ≤ 30 s | ...... s | |
| R9 | Perte d'un nœud | BF-11 | débrancher l'alimentation du nœud places | alerte « objet hors ligne » sur la page d'administration | | |
| R10 | Capteur débranché | BF-11 | débrancher un HC-SR04 pendant 3 min | alerte « capteur muet » pour cette place | | |
| R11 | Passerelle hors service | 8.7 | arrêter la passerelle, présenter un badge | « Hors ligne – Accès suspendu », barrière fermée | | |
| R12 | Confidentialité | BNF-05 | capture Wireshark sur le Wi-Fi IoT pendant R1 et R3 | aucun topic ni UID lisible (TLS) | | |

Résultat global : ...... / 12 tests conformes.
Les captures d'écran, les vidéos et le fichier `tests/resultats/mesures.json` vont en annexe du rapport final.
