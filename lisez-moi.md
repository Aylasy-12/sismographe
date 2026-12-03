# Sismographe — Passerelle Série ↔ MQTT

Ce dossier contient deux programmes Python prêts à l'emploi pour relier un sismographe (Arduino / carte série USB) à un broker MQTT (WebSocket Secure ou TCP/TLS), sous **Windows** comme sur **Raspberry Pi**.

---

## Les programmes

| Fichier | Usage recommandé | Fonctionnalités |
| --- | --- | --- |
| `sismo_serial_mqtt_19_11_26.py` | Raspberry Pi sans écran (SSH / service) ou passerelle légère | Port série ↔ MQTT, détection auto du port, reconnexion automatique Série & MQTT, logs horodatés |
| `sismo_serial_mqtt_plot_csv_19_11_26.py` | PC ou Raspberry Pi avec écran | Tout ce qui précède **+** tracé temps réel **Matplotlib** (échelle auto) **+** sauvegarde continue en **CSV** horodaté (`donnees_<date>.csv`) |
| `sismo_detecteur.py` | À lancer **en plus** d'une passerelle (sur n'importe quel PC connecté) | Détecte les secousses (méthode STA/LTA) et retrouve la **magnitude officielle** du séisme dans les catalogues EMSC / USGS. Alertes en console, sur MQTT (`<topic>/alerte`) et dans `evenements.csv` |
| `py_mqtt_usb.py` | Passerelle générique configurée par JSON (`arduino_mqtt_data.json`) | Port série ↔ MQTT (`mqtt`, `mqtts`, `ws`, `wss`), détection auto du port, identifiants demandés au lancement |
| `sismo_alerte_graphique.py` | En direct ou pour une démonstration | Courbe du signal et du rapport STA/LTA, **alerte** (bandeau rouge, bip) au-delà d'un seuil (`--seuil`, 4 par défaut), puis **vérification dans les catalogues** EMSC/USGS affichée sous les courbes (avec `--lat 43.70 --lon 7.27`). Rejoue aussi un enregistrement : `--file donnees_....csv --debut 10:13:30` |
| `sismo_etalonnage.py` | De temps en temps, quand le détecteur a identifié des séismes | Étalonne le capteur pour qu'il estime lui-même la magnitude (voir plus bas) |

---

## Prérequis et installation

- Python 3.8 ou supérieur
- Dépendances Python :

```bash
# Pour la passerelle légère uniquement :
pip install pyserial paho-mqtt certifi

# Pour la version avec graphique Matplotlib et CSV :
pip install pyserial paho-mqtt certifi matplotlib
```

> Les scripts sont compatibles avec `paho-mqtt` **1.x** et **2.x**. `certifi` fournit des certificats à jour pour vérifier le broker : sans lui, un vieux certificat du magasin de Windows peut provoquer l'erreur `certificate has expired` à la connexion MQTT.

---

## Démarrage rapide

### 1. Lister les ports série disponibles
```bash
python sismo_serial_mqtt_plot_csv_19_11_26.py --list-ports
```

### 2. Lancer la version complète (MQTT + courbe Matplotlib + sauvegarde CSV)
```bash
python sismo_serial_mqtt_plot_csv_19_11_26.py
```

### 3. Lancer la passerelle légère (sans graphique ni CSV)
```bash
python sismo_serial_mqtt_19_11_26.py
```

Par défaut, le port série est détecté automatiquement (`--port auto`) :
- les ports série Bluetooth sont ignorés ;
- la priorité est donnée aux cartes Arduino, CH340/CH341, CP210x (ESP32), FTDI, Pico, etc. ;
- en cas de débranchement puis rebranchement USB, la détection est relancée automatiquement.

Si plusieurs cartes USB sont branchées, forcez le port souhaité :
```bash
# Sous Windows
python sismo_serial_mqtt_plot_csv_19_11_26.py --port COM25

# Sous Raspberry Pi / Linux
python sismo_serial_mqtt_plot_csv_19_11_26.py --port /dev/ttyUSB0
```

---

## Exemples d'utilisation avancée

```bash
# Personnaliser le fichier CSV, la fenêtre glissante (1000 points) et le rafraîchissement (100 ms)
python sismo_serial_mqtt_plot_csv_19_11_26.py --csv mesures_seisme.csv --max-points 1000 --refresh-ms 100

# Mode sans écran sur Raspberry Pi (MQTT + sauvegarde CSV uniquement, sans Matplotlib)
python sismo_serial_mqtt_plot_csv_19_11_26.py --no-plot

# Mode graphique + MQTT sans enregistrer de CSV
python sismo_serial_mqtt_plot_csv_19_11_26.py --no-csv

# Activer les logs détaillés pour le diagnostic
python sismo_serial_mqtt_19_11_26.py --debug
```

---

## Options disponibles

### Communes aux deux scripts
| Option CLI | Variable d'env. | Valeur par défaut | Description |
| --- | --- | --- | --- |
| `--port` | `SERIAL_PORT` | `auto` | Port série (`auto`, `COM25`, `/dev/ttyUSB0`, `/dev/ttyACM0`...) |
| `--list-ports` | — | — | Affiche les ports série détectés et quitte |
| `--baudrate` | `SERIAL_BAUDRATE` | `9600` | Vitesse de communication série (bauds) |
| `--host` | `MQTT_HOST` | `wss.webprofs.fr` | Adresse du broker MQTT |
| `--mqtt-port` | `MQTT_PORT` | `443` | Port du broker MQTT |
| `--transport` | `MQTT_TRANSPORT` | `websockets` | Transport MQTT : `websockets` ou `tcp` |
| `--topic` | `MQTT_TOPIC` | `FABLAB_21_22/irem/sismo` | Topic racine (utilise `<topic>/out/` et `<topic>/in/`) |
| `--username` | `MQTT_USERNAME` | `fablab2122` | Identifiant MQTT |
| `--password` | `MQTT_PASSWORD` | `2122` | Mot de passe MQTT |
| `--debug` | — | désactivé | Affiche les logs détaillés (`DEBUG`) |

> **Sécurité** : évitez de laisser vos identifiants dans le code si vous partagez le projet ; passez-les plutôt par variables d'environnement (`MQTT_USERNAME` et `MQTT_PASSWORD`).

### Spécifiques à `sismo_serial_mqtt_plot_csv_19_11_26.py`
| Option CLI | Défaut | Description |
| --- | --- | --- |
| `--amp` | `50` | Facteur d'amplification pour le graphe : `(valeur - ligne de base) * Amp` |
| `--offset` | `auto` | Valeur au repos du capteur. `auto` : ligne de base calculée en continu (moyenne glissante sur ~60 s) qui suit la dérive lente du capteur, la courbe reste centrée sur 0. Une valeur (ex. `32400`) fixe la ligne de base |
| `--amax` | auto | Sans cette option, l'échelle verticale s'adapte automatiquement à l'amplitude (agrandissement immédiat sur un pic, retour progressif en ~3 s quand le signal se calme). Avec une valeur, l'échelle est fixée de `-Amax` à `+Amax` |
| `--min-span` | `5000` | Demi-hauteur minimale de la fenêtre en mode automatique, pour ne pas grossir le bruit de fond quand le signal est calme |
| `--max-points` | `500` | Nombre de points visibles sur la fenêtre glissante |
| `--refresh-ms` | `200` | Intervalle de rafraîchissement du graphe (en ms) |
| `--csv` | `donnees.csv` | Nom de base du CSV (ou variable `CSV_FILE`). Un fichier est créé par session, avec la date et l'heure de lancement : `donnees_2026-11-19_14h30m05.csv` |
| `--no-csv` | désactivé | Désactive la sauvegarde CSV |
| `--no-plot` | désactivé | Désactive la fenêtre Matplotlib (mode headless) |

---

## Topics MQTT et format CSV

- **Envoi (Série → MQTT)** : `<topic>/out/` (ex. `FABLAB_21_22/irem/sismo/out/`)
- **Réception (MQTT → Série)** : `<topic>/in/` (ex. `FABLAB_21_22/irem/sismo/in/`)
- **Format CSV** (mêmes deux premières colonnes que `donnees.csv`, plus l'heure de réception) :
  ```csv
  "temps";"Amplitude";"date_heure"
  1;31873.0;"2026-11-19 14:30:05.123"
  2;31892.0;"2026-11-19 14:30:05.163"
  ```
  Les valeurs enregistrées sont les **valeurs brutes** envoyées par le capteur (la ligne de base et l'amplification ne s'appliquent qu'à l'affichage de la courbe). Chaque lancement crée un nouveau fichier, les sessions ne sont donc jamais mélangées.

---

## Pendant l'affichage de la courbe

- **Espace** : met la courbe en pause / la relance. Les mesures continuent d'être enregistrées (CSV et MQTT) pendant la pause.
- **Loupe ou main** (barre d'outils Matplotlib) : tant que l'un des deux outils est actif, la courbe est figée pour pouvoir zoomer ou se déplacer tranquillement. Désactivez l'outil pour revenir au direct.
- **Échelle verticale** : elle s'adapte toute seule à l'amplitude (voir `--amax` et `--min-span`).

---

## Détection des séismes et magnitude (`sismo_detecteur.py`)

Ce script est indépendant : il écoute les mesures que la passerelle publie déjà sur MQTT, sans rien modifier à celle-ci.

```bash
# En direct (la passerelle doit tourner) : indiquez la position du capteur
python sismo_detecteur.py --lat 48.85 --lon 2.35

# Avec un bip à chaque secousse
python sismo_detecteur.py --lat 48.85 --lon 2.35 --beep

# Analyser un enregistrement après coup
python sismo_detecteur.py --file donnees_2026-11-19_14h30m05.csv --lat 48.85 --lon 2.35
```

**Ce qui se passe :**
1. **Immédiatement** : `SECOUSSE DÉTECTÉE`, puis à la fin de la secousse : durée, amplitude maximale, rapport STA/LTA et **magnitude relative** = log₁₀(amplitude max / bruit de fond) (0 = niveau du bruit, 1 = 10 fois le bruit, 2 = 100 fois). Ce n'est pas une magnitude de Richter : elle sert à comparer les secousses entre elles sur ce capteur.
2. **Quelques minutes plus tard** (le temps que les catalogues publient) : `SÉISME IDENTIFIÉ : magnitude 5.2 mw - région - distance - profondeur`, ou « vibration locale probable » si aucun séisme ne correspond (porte, passage, travaux...).

**Pourquoi la magnitude vient des catalogues ?** Un capteur seul et non étalonné ne peut pas mesurer une magnitude : il faudrait connaître sa réponse en mouvement réel du sol et la distance du séisme. Le script cherche donc dans les catalogues EMSC et USGS le séisme dont les ondes arrivent au capteur au moment de la détection et qui est assez fort pour y être ressenti. La position `--lat/--lon` sert à ce calcul ; elle n'est jamais envoyée sur Internet (seule une plage horaire est demandée aux catalogues).

**Le détecteur STA/LTA** compare l'énergie du signal sur la dernière seconde (STA) au bruit de fond des 30 dernières secondes (LTA). Une secousse commence quand le rapport dépasse 4 et se termine sous 1,5. Il faut 30 s de mesures au démarrage pour connaître le bruit de fond.

| Option | Défaut | Description |
| --- | --- | --- |
| `--lat`, `--lon` | — | Position du capteur, nécessaire pour retrouver la magnitude |
| `--trigger` | `4` | Seuil de début de secousse (plus haut = moins sensible, moins de fausses alertes) |
| `--detrigger` | `1.5` | Seuil de fin de secousse |
| `--sta`, `--lta` | `1`, `30` | Durées (s) de la moyenne courte et du bruit de fond |
| `--beep` | désactivé | Bip à chaque secousse détectée |
| `--file` | — | Relit un CSV enregistré au lieu d'écouter MQTT |
| `--rate` | `20` | Mesures/s supposées pour un ancien CSV sans colonne `date_heure` (heures relatives, pas de magnitude) |
| `--events-csv` | `evenements.csv` | Journal des secousses (`--no-events-csv` pour le désactiver) |
| `--no-catalog` | désactivé | Détection seule, sans recherche de magnitude |

Les options MQTT (`--host`, `--topic`, `--username`...) sont les mêmes que pour la passerelle. Les alertes sont publiées en JSON sur `<topic>/alerte` avec un champ `type` : `debut`, `detection`, `seisme` ou `locale`.

---

## Étalonnage (`sismo_etalonnage.py`)

Le capteur mesure des unités brutes : pour qu'il estime lui-même une magnitude, on compare ses mesures aux magnitudes officielles des séismes déjà identifiés par le détecteur, avec la formule de la magnitude des ondes de surface :

**M = log₁₀(A) + 1,66 × log₁₀(Δ en degrés) + C**

où A est l'amplitude mesurée et C une constante propre au capteur, calculée à partir des lignes `seisme` de `evenements.csv`.

```bash
# Quand le détecteur a identifié quelques séismes (5 environ pour un résultat fiable)
python sismo_etalonnage.py

# Démonstration sur des séismes simulés (aucun fichier écrit)
python sismo_etalonnage.py --demo
```

Le résultat est enregistré dans `etalonnage.json`. Au démarrage suivant, le détecteur le charge et affiche, pour chaque séisme identifié, la magnitude estimée par le capteur à côté de la magnitude officielle. Option `--ajuster-distance` : ajuste aussi le coefficient 1,66 (au moins 6 séismes), utile pour des séismes à moins de 2 000 km.

---

## Arrêt propre

- **Avec graphique** : fermez simplement la fenêtre Matplotlib (ou appuyez sur `Ctrl+C` dans le terminal).
- **Sans graphique** : appuyez sur `Ctrl+C` (ou envoyez `SIGTERM`).

Le fichier CSV est vidé et fermé, le client MQTT est déconnecté et le port série est libéré proprement.
