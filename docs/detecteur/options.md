# Options du détecteur

```bash
python sismo_detecteur.py [options]
```

## Position et catalogues

| Option | Défaut | Description |
| --- | --- | --- |
| `--lat`, `--lon` | — | Position du capteur en degrés décimaux. Nécessaire pour retrouver la magnitude officielle (les deux ensemble) |
| `--no-catalog` | désactivé | Détection seule, sans recherche dans les catalogues |
| `--etalonnage` | `etalonnage.json` | Fichier d'[étalonnage](etalonnage.md) ; ignoré s'il n'existe pas |

## Détection

| Option | Défaut | Description |
| --- | --- | --- |
| `--trigger` | `4` | Rapport STA/LTA de début de secousse (plus haut = moins sensible) |
| `--detrigger` | `1.5` | Rapport STA/LTA de fin de secousse (doit être inférieur à `--trigger`) |
| `--sta` | `1` | Durée de la moyenne courte (s) |
| `--lta` | `30` | Durée du bruit de fond et du préchauffage (s) |
| `--beep` | désactivé | Bip à chaque secousse détectée |

Voir [Régler la sensibilité](sta-lta.md#regler-la-sensibilite).

## Source des mesures

| Option | Défaut | Description |
| --- | --- | --- |
| `--file` | — | Relit un CSV enregistré au lieu d'écouter MQTT |
| `--rate` | `20` | Mesures/s supposées pour un ancien CSV sans colonne `date_heure` (heures relatives, pas de magnitude officielle) |

## Journal

| Option | Défaut | Description |
| --- | --- | --- |
| `--events-csv` | `evenements.csv` | Fichier du [journal](sorties.md#journal-evenementscsv) |
| `--no-events-csv` | désactivé | N'enregistre pas le journal |

## MQTT

Les mêmes que pour la passerelle, avec les mêmes variables d'environnement.

| Option | Variable d'env. | Défaut |
| --- | --- | --- |
| `--host` | `MQTT_HOST` | `wss.webprofs.fr` |
| `--mqtt-port` | `MQTT_PORT` | `443` |
| `--transport` | `MQTT_TRANSPORT` | `websockets` (ou `tcp`) |
| `--topic` | `MQTT_TOPIC` | `FABLAB_21_22/irem/sismo` |
| `--username` | `MQTT_USERNAME` | `fablab2122` |
| `--password` | `MQTT_PASSWORD` | `2122` |
| `--debug` | — | logs détaillés |

## Exemples

```bash
# En direct, avec bip, moins sensible (capteur posé sur une table)
python sismo_detecteur.py --lat 48.85 --lon 2.35 --beep --trigger 6

# Relire un enregistrement, sans écrire dans le journal habituel
python sismo_detecteur.py --file donnees_2026-11-26_10h09m47.csv --lat 48.85 --lon 2.35 --events-csv test.csv

# Ancien CSV sans heures : 20 mesures/s supposées, pas de magnitude officielle
python sismo_detecteur.py --file donnees.csv --rate 20
```
