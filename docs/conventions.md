# Conventions du projet

## Nommage des équipements

`ROLE-ZONE` en majuscules, sans accent : `MLS-CORE`, `SW-IOT`, `R-EDGE`, `ASA-FW`, `SRV-INFRA`.
Le même nom sert pour le hostname IOS, l'étiquette Packet Tracer et la documentation.

| Préfixe | Type |
|---|---|
| `R-` | routeur |
| `MLS-` | switch multicouche |
| `SW-` | switch d'accès |
| `ASA-` | pare-feu |
| `WLC-` / `LAP-` | contrôleur Wi-Fi / point d'accès léger |
| `SRV-` | serveur |
| `PC-` / `LAPTOP-` / `PHONE-` | postes clients |

## VLAN

| VLAN | Nom | Usage |
|---|---|---|
| 10 | IOT | capteurs, ESP32, barrière, afficheurs |
| 20 | ADMIN | postes du gestionnaire et de l'administrateur |
| 30 | SERVEURS | passerelle edge, RADIUS, DHCP/DNS/NTP/Syslog |
| 40 | INVITES | Wi-Fi visiteurs, Internet seulement |
| 99 | GESTION | administration des équipements réseau |
| 999 | NATIVE_INUTILISE | VLAN natif des trunks et ports inutilisés (jamais routé) |

## Topics MQTT (prototype)

```
parking/<zone>/place/<id>/etat        libre | occupe          (nœud places → passerelle)
parking/<zone>/barriere/badge         {"uid": "...", "ts": ...} (nœud barrière → passerelle)
parking/<zone>/barriere/commande      ouvrir | refuser:<motif> (passerelle → nœud barrière)
parking/<zone>/afficheur/places_libres <n>                     (passerelle → nœud barrière)
parking/<zone>/objet/<client_id>/statut en_ligne | hors_ligne  (LWT de chaque objet)
```

`<zone>` vaut `zoneA` pour la maquette. Chaque objet ne peut publier que sur ses propres topics (ACL Mosquitto, exigence BNF-07).

## Git

- Branche principale `main`, une branche par lot : `v2-packet-tracer`, `v3-passerelle`, `v3-firmware`, `v1-seminaire`, `rapport`.
- Messages de commit en français, à l'impératif, préfixés par le lot : `v2: ajoute les ACL inter-VLAN du MLS-CORE`.
- Aucun secret réel dans le dépôt : les secrets du prototype vont dans un fichier `.env` ignoré par Git.

## Traçabilité

Chaque configuration ou test cite l'exigence du cahier des charges qu'il couvre (BF-xx, BNF-xx, section 8.6).
