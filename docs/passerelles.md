# Passerelles

Les passerelles lisent le capteur sur le port série USB et publient chaque
mesure sur MQTT, où le [détecteur](detecteur/demarrage.md) les reçoit. Elles
transmettent aussi au capteur les commandes reçues sur MQTT.

| Fichier | Usage recommandé | Fonctionnalités |
| --- | --- | --- |
| `sismo_serial_mqtt_plot_csv_19_11_26.py` | PC ou Raspberry Pi avec écran | Port série ↔ MQTT, **courbe en temps réel** et **enregistrement CSV** |
| `sismo_serial_mqtt_19_11_26.py` | Raspberry Pi sans écran | Port série ↔ MQTT uniquement |
| `py_mqtt_usb.py` | Configuration par fichier JSON | Port série ↔ MQTT (`mqtt`, `mqtts`, `ws`, `wss`), identifiants demandés au lancement |

Toutes détectent le port série automatiquement et se reconnectent seules si le
câble USB ou le réseau sont coupés.

## Installation

```bash
pip install pyserial paho-mqtt certifi matplotlib
```

`matplotlib` n'est utile que pour la courbe. `certifi` fournit des
certificats à jour pour la connexion sécurisée au broker (voir
[Dépannage](detecteur/depannage.md#certificate-has-expired-a-la-connexion-mqtt)).

## Lancer une passerelle

```bash
# Avec courbe et CSV
python sismo_serial_mqtt_plot_csv_19_11_26.py

# Sans écran : MQTT et CSV, sans courbe
python sismo_serial_mqtt_plot_csv_19_11_26.py --no-plot

# Passerelle légère
python sismo_serial_mqtt_19_11_26.py
```

Par défaut, le port est choisi automatiquement : les ports Bluetooth sont
ignorés et les cartes Arduino, CH340, CP210x, FTDI... sont prioritaires. Si
plusieurs cartes sont branchées :

=== "Windows"

    ```bash
    python sismo_serial_mqtt_plot_csv_19_11_26.py --list-ports
    python sismo_serial_mqtt_plot_csv_19_11_26.py --port COM5
    ```

=== "Raspberry Pi / Linux"

    ```bash
    python sismo_serial_mqtt_plot_csv_19_11_26.py --list-ports
    python sismo_serial_mqtt_plot_csv_19_11_26.py --port /dev/ttyUSB0
    ```

!!! warning "Une seule passerelle par capteur"
    Un port série ne s'ouvre que dans un seul programme à la fois. Une
    deuxième passerelle lancée sur le même capteur ne pourrait pas l'ouvrir.

### Pendant l'affichage de la courbe

- **Espace** : pause / reprise de la courbe. Les mesures continuent d'être
  enregistrées et publiées.
- **Loupe ou main** de la barre d'outils : la courbe est figée tant que
  l'outil est actif, pour zoomer tranquillement.
- **Arrêt** : fermer la fenêtre, ou `Ctrl+C` dans le terminal. Le CSV est
  fermé proprement.

## Options

### Communes aux passerelles

| Option | Variable d'env. | Défaut | Description |
| --- | --- | --- | --- |
| `--port` | `SERIAL_PORT` | `auto` | Port série (`auto`, `COM5`, `/dev/ttyUSB0`...) |
| `--list-ports` | — | — | Affiche les ports série détectés et quitte |
| `--baudrate` | `SERIAL_BAUDRATE` | `9600` | Vitesse du port série (bauds) |
| `--host` | `MQTT_HOST` | `wss.webprofs.fr` | Adresse du broker MQTT |
| `--mqtt-port` | `MQTT_PORT` | `443` | Port du broker |
| `--transport` | `MQTT_TRANSPORT` | `websockets` | `websockets` ou `tcp` |
| `--topic` | `MQTT_TOPIC` | `FABLAB_21_22/irem/sismo` | Topic racine |
| `--username` | `MQTT_USERNAME` | `fablab2122` | Identifiant MQTT |
| `--password` | `MQTT_PASSWORD` | `2122` | Mot de passe MQTT |
| `--debug` | — | désactivé | Logs détaillés |

!!! warning "Sécurité"
    Si vous partagez le projet, passez les identifiants par les variables
    d'environnement `MQTT_USERNAME` et `MQTT_PASSWORD` plutôt que de les
    laisser dans le code.

### Courbe et CSV (`sismo_serial_mqtt_plot_csv_19_11_26.py`)

| Option | Défaut | Description |
| --- | --- | --- |
| `--amp` | `50` | Amplification de la courbe : `(valeur - ligne de base) * Amp` |
| `--offset` | `auto` | Valeur au repos du capteur ; `auto` = ligne de base calculée en continu (moyenne sur environ 60 s) |
| `--amax` | auto | Échelle verticale fixe de `-Amax` à `+Amax` ; sans cette option, elle s'adapte à l'amplitude |
| `--min-span` | `5000` | Demi-hauteur minimale de l'échelle automatique |
| `--max-points` | `500` | Nombre de points visibles |
| `--refresh-ms` | `200` | Rafraîchissement de la courbe (ms) |
| `--csv` | `donnees.csv` | Nom de base du CSV (un fichier par session : `donnees_2026-11-26_10h09m47.csv`) |
| `--no-csv` | désactivé | Pas d'enregistrement CSV |
| `--no-plot` | désactivé | Pas de courbe (mode sans écran) |

### Configuration JSON (`py_mqtt_usb.py`)

```bash
python py_mqtt_usb.py COM5 9600 --config arduino_mqtt_data.json
```

```json
{
  "broker_url": "wss.webprofs.fr",
  "broker_port": 443,
  "broker_protocol_mqtt_mqtts_ws_wss": "wss",
  "salle": "FABLAB_21_22",
  "KEY": "irem/sismo"
}
```

Le topic racine est `<salle>/<KEY>`. Le protocole vaut `mqtt` (TCP), `mqtts`
(TCP chiffré), `ws` (WebSocket) ou `wss` (WebSocket chiffré).

## Topics MQTT

| Topic | Sens | Contenu |
| --- | --- | --- |
| `<topic>/out/` | capteur → MQTT | une mesure brute par message (lue par le détecteur) |
| `<topic>/in/` | MQTT → capteur | commandes renvoyées au capteur sur le port série |
| `<topic>/alerte` | détecteur → MQTT | [alertes JSON du détecteur](detecteur/sorties.md#alertes-mqtt) |

## Fichier des mesures

La passerelle avec courbe crée un fichier par session, nommé d'après l'heure
de lancement. Le détecteur peut le [relire](detecteur/demarrage.md#analyser-un-enregistrement).

```text
"temps";"Amplitude";"date_heure"
1;31873.0;"2026-11-26 10:09:47.123"
2;31892.0;"2026-11-26 10:09:47.163"
```

| Colonne | Contenu |
| --- | --- |
| `temps` | numéro de la mesure depuis le lancement |
| `Amplitude` | valeur **brute** du capteur (environ 32 400 au repos) |
| `date_heure` | heure de réception, à la milliseconde |
