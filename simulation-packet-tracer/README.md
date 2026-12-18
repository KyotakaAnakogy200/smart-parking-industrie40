# V2 – Simulation Packet Tracer de l'atelier connecté

Objectif (cahier des charges v2, volet V2) : simuler sous **Cisco Packet Tracer 9.0.1** le réseau complet d'un atelier
de production connecté, de la zone terrain au cloud du groupe, avec ses scénarios de sécurité.

| Fichier | Contenu |
|---|---|
| `smart-parking.pkt` | Fichier final intégré (le nom du fichier est resté celui de la première version) |
| `captures/topologie-atelier-zones-purdue.png` | Vue d'ensemble de la topologie, organisée en zones |

## Zones du plan de travail

| Zone | Contenu |
|---|---|
| Terrain : cellule et stock tampon (VLAN 10) | Tampon-P1 à P4, Lecteur-Cellule, badges 1001 à 1003, Porte-Cellule, Andon-Tampon, Camera-Cellule, Poste-Operateur, SW-IOT |
| Wi-Fi (VLAN 10, 20, 40) | LAP-ATELIER, portables du personnel et des invités |
| Postes production (VLAN 20) | SW-ADMIN, PC-GESTION, PC-ADMIN |
| Supervision et cœur (VLAN 30 et 99) | MLS-CORE, SW-SRV, SRV-INFRA, SRV-IOT, SRV-AAA, WLC-SP |
| Bordure / pare-feu et DMZ industrielle | R-EDGE, ASA-FW, SRV-WEB-DMZ |
| Lien 4G, opérateur Internet, cloud du groupe | R-4G, R-OPERATEUR, SW-OPERATEUR, INTERNET-WEB, R-CLOUD, SW-CLOUD, SRV-CLOUD |

Adressage, matrice de flux et zones et conduits : cahier des charges v2, sections 8.1, 8.5 et 8.6.

## Répartition

| Partie | Responsable |
|---|---|
| Topologie, VLAN, trunks, OSPF, services, objets IIoT, réseau mobile, ASA | Marcel |
| ACL de la matrice de flux, port-security et DHCP snooping, VPN IPsec, tests de sécurité | binôme |

## Précautions

- Ne jamais redémarrer R-4G ni R-CLOUD : Packet Tracer relit la configuration de démarrage avant d'activer la licence
  `securityk9`, et les lignes crypto disparaissent.
- La première requête vers le cloud peut expirer le temps que le tunnel se monte : recommencer avant de conclure.
- Après l'ouverture du fichier, laisser une à deux minutes à OSPF, au DHCP et au Wi-Fi.

## Dépannage rapide

| Symptôme | Commandes à lancer |
|---|---|
| Un poste n'obtient pas d'adresse | `show ip dhcp snooping` (switch d'accès), `show ip interface vlan X` (helper sur MLS-CORE), service DHCP de SRV-INFRA |
| Un flux légitime est bloqué | `show access-lists` sur MLS-CORE : le compteur de la ligne `deny` concernée augmente |
| Pas de route par défaut sur MLS-CORE | `show ip route` (ligne `O*E2`), `show ip ospf neighbor` |
| Le tunnel IPsec ne monte pas | `show crypto isakmp sa`, `show crypto ipsec sa` sur R-4G ; générer du trafic de 192.168.30.10 vers 10.100.0.10 |
| L'ASA ne laisse rien passer | `show nat`, `show xlate`, `show access-list` sur ASA-FW |
| Un port d'objet est bloqué | `show port-security interface fa0/x` ; pour réarmer un port `err-disabled` : `shutdown` puis `no shutdown` |

## Limites connues de Packet Tracer

- L'ASA ne fait pas de routage dynamique (OSPF) et ne transmet pas ses journaux en Syslog dans ce modèle.
- Le point d'accès autonome ne gère pas le WPA2-Entreprise (d'où le contrôleur WLC).
- Les ACL n'utilisent pas le mot-clé `log` : les refus se vérifient avec les compteurs de `show access-lists`.
- `clear crypto isakmp` et `clear crypto sa` sont refusés : le tunnel se renégocie seul quand du trafic repasse.
