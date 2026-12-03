"""
Passerelle port série (Arduino/sismographe) <-> MQTT avec courbe Matplotlib et sauvegarde CSV.

Fonctionnalités :

- lecture en continu du port série et publication sur MQTT (`<topic>/out/`) ;
- réception des commandes MQTT (`<topic>/in/`) et envoi sur le port série ;
- courbe en temps réel de `(valeur - ligne de base) * Amp` avec Matplotlib :
  ligne de base calculée en continu (ou fixe avec `--offset`), échelle
  verticale adaptée automatiquement à l'amplitude (ou fixe avec `--amax`),
  pause avec la touche Espace ;
- enregistrement continu dans un CSV horodaté, un fichier par session
  (`donnees_<date>.csv`).

Exemples d'utilisation :

```bash
python sismo_serial_mqtt_plot_csv_19_11_26.py
python sismo_serial_mqtt_plot_csv_19_11_26.py --port /dev/ttyUSB0 --csv mesures.csv
python sismo_serial_mqtt_plot_csv_19_11_26.py --no-plot
```

Variables d'environnement prises en compte : `SERIAL_PORT`, `SERIAL_BAUDRATE`,
`MQTT_HOST`, `MQTT_PORT`, `MQTT_TRANSPORT`, `MQTT_TOPIC`, `MQTT_USERNAME`,
`MQTT_PASSWORD`, `CSV_FILE`.
"""

import argparse
from collections import deque
import csv
from datetime import datetime
import logging
import math
import os
import secrets
import signal
import ssl
import threading
import time
from typing import Deque, Optional, TextIO

import paho.mqtt.client as mqtt
import serial
import serial.tools.list_ports

# Certificats racines pour vérifier le broker MQTT. Ceux de certifi sont préférés : le magasin
# de Windows peut contenir un intermédiaire Let's Encrypt expiré qui fait échouer la connexion
# TLS ("certificate has expired"). Sans certifi, le magasin du système est utilisé.
try:
    import certifi
    CA_CERTS: Optional[str] = certifi.where()
except ImportError:
    CA_CERTS = None

# === Configuration par défaut ===
DEFAULT_SERIAL_PORT = os.getenv("SERIAL_PORT", "auto")
DEFAULT_BAUDRATE = int(os.getenv("SERIAL_BAUDRATE", "9600"))

# VID USB courants pour cartes Arduino, ESP32, Pico et convertisseurs USB-Série
KNOWN_USB_SERIAL_VIDS = {
    0x2341,  # Arduino SA
    0x2A03,  # Arduino (Dog Hunter)
    0x1A86,  # WCH (CH340 / CH341)
    0x10C4,  # Silicon Labs (CP210x)
    0x0403,  # FTDI (FT232R)
    0x067B,  # Prolific (PL2303)
    0x2E8A,  # Raspberry Pi Pico
    0x303A,  # Espressif (ESP32)
    0x0483,  # STMicroelectronics
    0x1B4F,  # SparkFun
    0x239A,  # Adafruit
}
SERIAL_KEYWORDS = ("arduino", "ch340", "ch341", "cp210", "ftdi", "uart", "usb serial", "usb-serial")

DEFAULT_MQTT_HOST = os.getenv("MQTT_HOST", "wss.webprofs.fr")
DEFAULT_MQTT_PORT = int(os.getenv("MQTT_PORT", "443"))
DEFAULT_MQTT_TRANSPORT = os.getenv("MQTT_TRANSPORT", "websockets")  # "websockets" ou "tcp"
DEFAULT_MQTT_TOPIC = os.getenv("MQTT_TOPIC", "FABLAB_21_22/irem/sismo")

# Recommandation : définir MQTT_USERNAME et MQTT_PASSWORD via variables d'environnement
DEFAULT_MQTT_USERNAME = os.getenv("MQTT_USERNAME", "fablab2122")
DEFAULT_MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "2122")

# === Paramètres du tracé sismographe et CSV ===
DEFAULT_AMP = 50.0
DEFAULT_OFFSET: Optional[float] = None  # None = ligne de base automatique (moyenne glissante)
BASELINE_SECONDS = 60.0  # constante de temps de la ligne de base : suit la dérive, pas les secousses
DEFAULT_AMAX: Optional[float] = None  # None = échelle verticale automatique
DEFAULT_MIN_SPAN = 5000.0  # demi-hauteur minimale en mode auto (évite de grossir le bruit)
AUTO_MARGIN = 0.10  # marge de 10 % au-dessus et au-dessous du signal
AUTO_SHRINK_SECONDS = 3.0  # temps de retour progressif quand l'amplitude diminue
DEFAULT_MAX_POINTS = 500
DEFAULT_REFRESH_MS = 200
DEFAULT_CSV_FILE = os.getenv("CSV_FILE", "donnees.csv")
MAX_LINE_BYTES = 256  # au-delà, une "ligne" sans fin de ligne est considérée comme du bruit

logger = logging.getLogger("sismo_serial_mqtt_plot")


def list_available_ports() -> None:
    """
    Affiche tous les ports série détectés sur la machine.

    Pour chaque port : son nom (`COM7`, `/dev/ttyUSB0`...), sa description,
    son fabricant et son identifiant USB `VID:PID`. Pratique pour savoir quel
    port passer à `--port` quand plusieurs cartes sont branchées.
    """
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        print("Aucun port série détecté.")
        return

    print("Ports série détectés :")
    for p in ports:
        vid_pid = f"{p.vid:04X}:{p.pid:04X}" if p.vid is not None and p.pid is not None else "----:----"
        manufacturer = p.manufacturer or "Inconnu"
        print(f"  - {p.device:<15} | {p.description} | Fabricant: {manufacturer} | VID:PID={vid_pid}")


def detect_serial_port() -> Optional[str]:
    """
    Détecte automatiquement le port série USB du capteur.

    Les ports Bluetooth sont ignorés. Sont prioritaires les ports dont le VID
    USB est connu (Arduino, CH340/CH341, CP210x, FTDI, Pico, ESP32...) ou dont
    la description contient un mot-clé reconnu ; à défaut, n'importe quel port
    USB est retenu. S'il y a plusieurs candidats, le premier est choisi et un
    avertissement est affiché.

    Returns:
        str or None: Nom du port choisi (ex. `COM7` ou `/dev/ttyUSB0`), ou None
            si aucun port USB n'est détecté.
    """
    ports = list(serial.tools.list_ports.comports())
    priority_ports = []
    fallback_usb_ports = []

    for p in ports:
        desc = (p.description or "").lower()
        if "bluetooth" in desc:
            continue

        info_text = f"{p.description or ''} {p.manufacturer or ''} {p.product or ''}".lower()
        if p.vid in KNOWN_USB_SERIAL_VIDS or any(kw in info_text for kw in SERIAL_KEYWORDS):
            priority_ports.append(p)
        elif p.vid is not None or p.device.startswith(("/dev/ttyUSB", "/dev/ttyACM")):
            fallback_usb_ports.append(p)

    candidates = priority_ports or fallback_usb_ports
    if not candidates:
        return None

    chosen = candidates[0]
    if len(candidates) > 1:
        others = ", ".join(p.device for p in candidates)
        logger.warning(
            "Plusieurs ports série USB détectés (%s). Sélection automatique de %s (%s). "
            "Utilisez --port pour en choisir un autre.",
            others,
            chosen.device,
            chosen.description,
        )
    else:
        logger.info("Port série détecté automatiquement : %s (%s)", chosen.device, chosen.description)

    return chosen.device


def session_csv_path(base_path: str, start: datetime) -> str:
    """
    Construit le nom du CSV de la session en y ajoutant la date et l'heure de lancement.

    Chaque lancement écrit ainsi dans un nouveau fichier, et les sessions ne
    sont jamais mélangées. Sans extension, `.csv` est ajouté.

    Args:
        base_path (str): Nom de base choisi par l'utilisateur (ex. `donnees.csv`).
        start (datetime): Heure de lancement de la session.

    Returns:
        str: Chemin du fichier, ex. `donnees_2026-11-19_14h30m05.csv`.
    """
    root, ext = os.path.splitext(base_path)
    return f"{root}_{start:%Y-%m-%d_%Hh%Mm%S}{ext or '.csv'}"


def parse_offset(text: str) -> Optional[float]:
    """
    Convertit la valeur de l'option `--offset` (utilisée comme `type` par argparse).

    Args:
        text (str): Texte saisi : `auto` ou un nombre (ex. `32400`).

    Returns:
        float or None: Valeur au repos fixe, ou None pour `auto` (ligne de base
            calculée en continu).

    Raises:
        argparse.ArgumentTypeError: Si le texte n'est ni `auto` ni un nombre.
    """
    if text.strip().lower() == "auto":
        return None
    try:
        return float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"offset invalide : {text!r} (nombre ou 'auto' attendu)")


class CsvRecorder:
    """
    Enregistre les mesures brutes dans un fichier CSV (thread-safe).

    Le format reprend celui de `donnees.csv` (séparateur `;`, colonnes `temps`
    et `Amplitude`) et y ajoute l'heure de réception de chaque mesure :

    ```text
    "temps";"Amplitude";"date_heure"
    1;31873.0;"2026-11-19 14:30:05.123"
    ```

    Pour limiter les écritures sur le disque (carte SD d'un Raspberry Pi), le
    tampon n'est vidé sur le disque que toutes les `flush_every` lignes, ou
    dès que `flush_interval` secondes se sont écoulées depuis le dernier vidage.

    Args:
        filepath (str): Chemin du fichier CSV. S'il existe déjà, les mesures
            sont ajoutées à la fin.
        flush_every (int, optional): Nombre de lignes entre deux vidages du
            tampon. Par défaut 10.
        flush_interval (float, optional): Délai maximal en secondes entre deux
            vidages du tampon. Par défaut 1.0.
    """

    def __init__(self, filepath: str, flush_every: int = 10, flush_interval: float = 1.0) -> None:
        self.filepath = filepath
        self.flush_every = flush_every
        self.flush_interval = flush_interval
        self._lock = threading.Lock()
        self._file: Optional[TextIO] = None
        self._writer: Optional[csv.writer] = None
        self._pending = 0
        self._last_flush = time.monotonic()

    def open(self) -> None:
        """
        Ouvre le fichier CSV en mode ajout.

        L'en-tête `"temps";"Amplitude";"date_heure"` n'est écrit que si le
        fichier n'existe pas encore ou est vide.

        Raises:
            OSError: Si le fichier ne peut pas être créé ou ouvert.
        """
        with self._lock:
            file_exists_and_nonempty = (
                os.path.exists(self.filepath) and os.path.getsize(self.filepath) > 0
            )
            self._file = open(self.filepath, mode="a", newline="", encoding="utf-8")
            self._writer = csv.writer(
                self._file,
                delimiter=";",
                quotechar='"',
                quoting=csv.QUOTE_NONNUMERIC,
            )
            if not file_exists_and_nonempty:
                self._writer.writerow(["temps", "Amplitude", "date_heure"])
                self._file.flush()
            self._last_flush = time.monotonic()
            logger.info("Sauvegarde CSV activée : %s", self.filepath)

    def write(self, index: int, value: float, timestamp: datetime) -> None:
        """
        Ajoute une mesure au fichier (sans effet si le fichier n'est pas ouvert).

        Args:
            index (int): Numéro de la mesure depuis le lancement (colonne `temps`).
            value (float): Valeur brute du capteur (colonne `Amplitude`).
            timestamp (datetime): Heure de réception (colonne `date_heure`,
                à la milliseconde).

        Raises:
            OSError: Si l'écriture sur le disque échoue (disque plein...).
        """
        with self._lock:
            if self._writer is None or self._file is None:
                return
            self._writer.writerow([index, value, timestamp.isoformat(sep=" ", timespec="milliseconds")])
            self._pending += 1
            now = time.monotonic()
            if self._pending >= self.flush_every or (now - self._last_flush) >= self.flush_interval:
                self._file.flush()
                self._pending = 0
                self._last_flush = now

    def close(self) -> None:
        """
        Vide le tampon et ferme le fichier CSV.

        Peut être appelée plusieurs fois. Une erreur de fermeture est
        journalisée mais pas propagée.
        """
        with self._lock:
            if self._file is not None:
                try:
                    self._file.flush()
                    self._file.close()
                    logger.info("Fichier CSV '%s' fermé proprement.", self.filepath)
                except OSError as exc:
                    logger.error("Erreur lors de la fermeture du fichier CSV : %s", exc)
                finally:
                    self._file = None
                    self._writer = None


class SerialMqttPlotBridge:
    """
    Pont série <-> MQTT avec courbe Matplotlib en temps réel et sauvegarde CSV.

    Fonctionne comme la passerelle légère : un thread lit le port série et
    publie sur `<topic>/out/`, et les messages de `<topic>/in/` sont renvoyés
    au capteur. En plus, pour chaque mesure numérique :

    - la valeur brute est enregistrée dans le CSV ;
    - la valeur affichée `(valeur - ligne de base) * amp` est ajoutée à une
      fenêtre glissante de `max_points` points, lue par la courbe.

    La courbe tourne dans le thread principal, comme l'exige Matplotlib.

    Args:
        serial_port (str): Port série (`COM7`, `/dev/ttyUSB0`...) ou `auto`
            pour le détecter automatiquement à chaque (re)connexion.
        baudrate (int): Vitesse du port série en bauds (9600 pour le sismographe).
        mqtt_host (str): Adresse du broker MQTT.
        mqtt_port (int): Port du broker MQTT (443 en WebSocket sécurisé).
        mqtt_transport (str): Transport MQTT : `websockets` ou `tcp`.
        mqtt_topic (str): Topic racine. La passerelle publie sur
            `<mqtt_topic>/out/` et écoute `<mqtt_topic>/in/`.
        mqtt_username (str): Identifiant MQTT (chaîne vide : pas d'authentification).
        mqtt_password (str): Mot de passe MQTT.
        amp (float, optional): Facteur d'amplification de la courbe. Par défaut 50.
        offset (float or None, optional): Valeur au repos du capteur, soustraite
            avant amplification. None : ligne de base calculée en continu
            (moyenne glissante sur environ 60 s). Par défaut None.
        amax (float or None, optional): Demi-hauteur fixe de l'échelle
            verticale (de `-amax` à `+amax`). None : échelle automatique.
            Par défaut None.
        min_span (float, optional): Demi-hauteur minimale de l'échelle
            automatique, pour ne pas grossir le bruit de fond. Par défaut 5000.
        max_points (int, optional): Nombre de points visibles sur la courbe.
            Par défaut 500.
        refresh_ms (int, optional): Intervalle de rafraîchissement de la
            courbe en millisecondes. Par défaut 200.
        csv_file (str or None, optional): Chemin du CSV, ou None pour ne rien
            enregistrer. Par défaut `donnees.csv` (ou la variable `CSV_FILE`).
        enable_plot (bool, optional): False pour fonctionner sans écran
            (MQTT et CSV seulement). Par défaut True.
        serial_retry_delay (float, optional): Attente en secondes avant une
            nouvelle tentative d'ouverture du port série. Par défaut 3.0.
        arduino_reset_delay (float, optional): Attente en secondes après
            l'ouverture du port, le temps que l'Arduino redémarre. Par défaut 2.0.

    Attributes:
        topic_out (str): Topic de publication des mesures (`<topic>/out/`).
        topic_in (str): Topic des commandes à transmettre au capteur (`<topic>/in/`).
        auto_offset (bool): True si la ligne de base est calculée en continu.
        auto_scale (bool): True si l'échelle verticale est automatique.
        stop_event (threading.Event): Demande d'arrêt partagée par tous les threads.
        client (paho.mqtt.client.Client): Client MQTT de la passerelle.
    """

    def __init__(
        self,
        serial_port: str,
        baudrate: int,
        mqtt_host: str,
        mqtt_port: int,
        mqtt_transport: str,
        mqtt_topic: str,
        mqtt_username: str,
        mqtt_password: str,
        amp: float = DEFAULT_AMP,
        offset: float = DEFAULT_OFFSET,
        amax: Optional[float] = DEFAULT_AMAX,
        min_span: float = DEFAULT_MIN_SPAN,
        max_points: int = DEFAULT_MAX_POINTS,
        refresh_ms: int = DEFAULT_REFRESH_MS,
        csv_file: Optional[str] = DEFAULT_CSV_FILE,
        enable_plot: bool = True,
        serial_retry_delay: float = 3.0,
        arduino_reset_delay: float = 2.0,
    ) -> None:
        self.serial_port = serial_port
        self.baudrate = baudrate
        self.mqtt_host = mqtt_host
        self.mqtt_port = mqtt_port
        self.mqtt_transport = mqtt_transport

        base_topic = mqtt_topic.rstrip("/")
        self.topic_out = f"{base_topic}/out/"
        self.topic_in = f"{base_topic}/in/"

        self.mqtt_username = mqtt_username
        self.mqtt_password = mqtt_password

        self.amp = amp
        self.offset = offset
        self.auto_offset = offset is None
        self._baseline: Optional[float] = None
        self._baseline_count = 0
        self._last_sample_time = 0.0
        self.amax = amax
        self.auto_scale = amax is None
        self.min_span = min_span
        self.max_points = max_points
        self.refresh_ms = refresh_ms
        self.enable_plot = enable_plot
        self.serial_retry_delay = serial_retry_delay
        self.arduino_reset_delay = arduino_reset_delay

        self.stop_event = threading.Event()
        self._stopped = False
        self._serial_lock = threading.Lock()
        self._ser: Optional[serial.Serial] = None
        self._active_port: Optional[str] = None
        self._serial_thread: Optional[threading.Thread] = None

        # Tampon thread-safe pour le tracé Matplotlib (fenêtre glissante)
        self._data_lock = threading.Lock()
        self._x_data: Deque[int] = deque(maxlen=max_points)
        self._y_data: Deque[float] = deque(maxlen=max_points)
        self._sample_index = 0

        # Enregistreur CSV optionnel
        self._csv_recorder = CsvRecorder(csv_file) if csv_file else None

        self.client = self._create_mqtt_client()

    def _create_mqtt_client(self) -> mqtt.Client:
        """
        Crée et configure le client MQTT (compatible paho-mqtt 1.x et 2.x).

        L'identifiant client est tiré au hasard (`sismo-xxxxxxxx`) pour que
        plusieurs passerelles puissent tourner en même temps. Le chiffrement
        TLS est toujours activé, et la reconnexion automatique attend de 1 à
        120 s entre deux essais.

        Returns:
            paho.mqtt.client.Client: Client prêt à être connecté, avec les
                callbacks `_on_connect`, `_on_disconnect` et `_on_message`.
        """
        client_id = f"sismo-{secrets.token_hex(4)}"
        client_kwargs = {
            "client_id": client_id,
            "clean_session": True,
            "protocol": mqtt.MQTTv311,
            "transport": self.mqtt_transport,
        }

        if hasattr(mqtt, "CallbackAPIVersion"):
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, **client_kwargs)
        else:
            client = mqtt.Client(**client_kwargs)

        if self.mqtt_username:
            client.username_pw_set(
                username=self.mqtt_username,
                password=self.mqtt_password,
            )

        client.tls_set(ca_certs=CA_CERTS, tls_version=ssl.PROTOCOL_TLS_CLIENT)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=1, max_delay=120)

        logger.info("Client MQTT initialisé (id=%s, transport=%s)", client_id, self.mqtt_transport)
        return client

    # === Callbacks MQTT ===

    def _on_connect(self, client: mqtt.Client, userdata, flags, rc: int) -> None:
        """
        Callback paho appelé quand le broker répond à la demande de connexion.

        En cas de succès, la passerelle s'abonne au topic `<topic>/in/`.
        L'abonnement est refait à chaque reconnexion, car la session n'est pas
        conservée par le broker (`clean_session=True`).

        Args:
            client (paho.mqtt.client.Client): Client MQTT concerné.
            userdata (Any): Données utilisateur de paho (non utilisées).
            flags (dict): Drapeaux de réponse du broker (non utilisés).
            rc (int): Code de retour de la connexion (0 = succès).
        """
        if rc == 0:
            logger.info("Connexion MQTT établie sur %s:%s", self.mqtt_host, self.mqtt_port)
            result, _ = client.subscribe(self.topic_in)
            if result == mqtt.MQTT_ERR_SUCCESS:
                logger.info("Abonné au topic : %s", self.topic_in)
            else:
                logger.error("Échec d'abonnement au topic %s (code=%s)", self.topic_in, result)
        else:
            logger.error("Échec de connexion MQTT (code=%s)", rc)

    def _on_disconnect(self, client: mqtt.Client, userdata, rc: int) -> None:
        """
        Callback paho appelé à chaque déconnexion du broker.

        Une déconnexion inattendue est seulement signalée : paho relance
        lui-même la connexion.

        Args:
            client (paho.mqtt.client.Client): Client MQTT concerné.
            userdata (Any): Données utilisateur de paho (non utilisées).
            rc (int): Code de déconnexion (0 = déconnexion demandée).
        """
        if rc == 0:
            logger.info("Déconnexion MQTT propre.")
        else:
            logger.warning("Déconnexion MQTT inattendue (code=%s). Reconnexion automatique...", rc)

    def _on_message(self, client: mqtt.Client, userdata, msg: mqtt.MQTTMessage) -> None:
        """
        Callback paho appelé à chaque message reçu sur `<topic>/in/`.

        Le contenu est décodé en UTF-8, puis envoyé tel quel au capteur sur le
        port série, suivi d'un retour à la ligne.

        Args:
            client (paho.mqtt.client.Client): Client MQTT concerné.
            userdata (Any): Données utilisateur de paho (non utilisées).
            msg (paho.mqtt.client.MQTTMessage): Message reçu (topic et contenu).
        """
        try:
            payload = msg.payload.decode("utf-8", errors="replace").strip()
        except Exception as exc:
            logger.error("Impossible de décoder le message MQTT : %s", exc)
            return

        logger.info("Réception MQTT [%s] : %s", msg.topic, payload)
        self._write_serial(payload)

    # === Gestion du port série ===

    def _open_serial(self) -> Optional[serial.Serial]:
        """
        Ouvre le port série et attend le redémarrage de l'Arduino.

        Avec `serial_port="auto"`, le port est recherché par
        `detect_serial_port()` à chaque tentative : on peut donc débrancher et
        rebrancher la carte. L'ouverture du port redémarre la plupart des
        Arduino, d'où l'attente de `arduino_reset_delay` secondes, puis les
        tampons d'entrée et de sortie sont vidés.

        Returns:
            serial.Serial or None: Port ouvert, ou None si aucun port n'est
                détecté, si l'ouverture échoue ou si un arrêt est demandé
                pendant l'attente.
        """
        if self.serial_port.lower() == "auto":
            target_port = detect_serial_port()
            if target_port is None:
                logger.warning(
                    "Aucun port série USB détecté. Nouvelle tentative dans %.0fs...",
                    self.serial_retry_delay,
                )
                return None
        else:
            target_port = self.serial_port

        try:
            ser = serial.Serial(
                port=target_port,
                baudrate=self.baudrate,
                timeout=1.0,
                write_timeout=1.0,
            )
        except serial.SerialException as exc:
            logger.warning(
                "Impossible d'ouvrir le port série %s (%s). Nouvelle tentative dans %.0fs...",
                target_port,
                exc,
                self.serial_retry_delay,
            )
            return None

        if self.stop_event.wait(self.arduino_reset_delay):
            ser.close()
            return None

        try:
            ser.reset_input_buffer()
            ser.reset_output_buffer()
        except serial.SerialException:
            pass

        with self._serial_lock:
            self._ser = ser
            self._active_port = ser.port

        logger.info("Port série '%s' ouvert (%d bauds).", ser.port, self.baudrate)
        return ser

    def _close_serial(self) -> None:
        """
        Ferme le port série s'il est ouvert.

        La référence au port est d'abord retirée sous verrou, pour que le
        thread MQTT n'essaie plus d'y écrire, puis le port est fermé. Les
        erreurs de fermeture (câble déjà débranché...) sont ignorées.
        """
        with self._serial_lock:
            ser = self._ser
            port_name = self._active_port or self.serial_port
            self._ser = None
            self._active_port = None

        if ser is not None:
            try:
                if ser.is_open:
                    ser.close()
                    logger.info("Port série '%s' fermé.", port_name)
            except serial.SerialException as exc:
                logger.debug("Erreur lors de la fermeture du port série : %s", exc)

    def _write_serial(self, message: str) -> None:
        """
        Envoie une ligne au capteur sur le port série (thread-safe).

        Appelée depuis le thread MQTT. Si le port n'est pas ouvert, ou si
        l'écriture échoue ou dépasse le délai d'une seconde, le message est
        abandonné et l'erreur est journalisée.

        Args:
            message (str): Texte à envoyer, sans retour à la ligne (il est ajouté).
        """
        with self._serial_lock:
            ser = self._ser
            if ser is None or not ser.is_open:
                logger.warning("Port série indisponible : impossible d'envoyer '%s'", message)
                return
            try:
                ser.write(f"{message}\n".encode("utf-8"))
                logger.debug("Envoyé sur série : %r", message)
            except serial.SerialTimeoutException:
                logger.error("Timeout lors de l'écriture série pour '%s'", message)
            except serial.SerialException as exc:
                logger.error("Erreur d'écriture série : %s", exc)

    def _update_baseline(self, value: float, now: float) -> float:
        """
        Met à jour la ligne de base (valeur au repos du capteur) avec une nouvelle mesure.

        C'est une moyenne glissante exponentielle. Au démarrage, c'est la
        moyenne simple des mesures reçues (stabilisation rapide), puis une
        moyenne sur environ `BASELINE_SECONDS` (60 s) qui suit la dérive lente
        du capteur (température...) sans suivre les oscillations d'une
        secousse. Un trou de réception compte au plus pour une seconde.

        Args:
            value (float): Valeur brute de la mesure.
            now (float): Instant de la mesure en secondes (`time.monotonic()`).

        Returns:
            float: Nouvelle ligne de base.
        """
        self._baseline_count += 1
        if self._baseline is None:
            self._baseline = value
        else:
            dt = min(now - self._last_sample_time, 1.0)  # un trou de réception ne fait pas tout basculer
            alpha = max(1.0 / self._baseline_count, 1.0 - math.exp(-dt / BASELINE_SECONDS))
            self._baseline += (value - self._baseline) * alpha
        self._last_sample_time = now
        return self._baseline

    def _record_sample(self, raw_text: str) -> None:
        """
        Convertit une ligne reçue en nombre, l'ajoute à la courbe et l'enregistre en CSV.

        Les lignes non numériques et les valeurs non finies (`nan`, `inf`)
        sont ignorées, car elles bloqueraient l'échelle automatique. Le CSV
        reçoit la valeur brute ; la courbe reçoit `(valeur - référence) * amp`,
        où la référence est la ligne de base automatique ou l'offset fixe.

        Args:
            raw_text (str): Ligne reçue du port série, sans retour à la ligne.
        """
        try:
            value = float(raw_text)
        except ValueError:
            logger.debug("Ligne non numérique ignorée pour le graphe/CSV : %r", raw_text)
            return
        if not math.isfinite(value):  # "nan"/"inf" envoyés par l'Arduino bloqueraient l'échelle auto
            logger.debug("Valeur non finie ignorée : %r", raw_text)
            return

        timestamp = datetime.now()
        if self.auto_offset:
            reference = self._update_baseline(value, time.monotonic())
        else:
            reference = self.offset
        scaled = (value - reference) * self.amp

        with self._data_lock:
            self._sample_index += 1
            idx = self._sample_index
            self._x_data.append(idx)
            self._y_data.append(scaled)

        if self._csv_recorder is not None:
            try:
                self._csv_recorder.write(idx, value, timestamp)
            except OSError as exc:
                logger.error("Erreur d'écriture CSV : %s", exc)

    def _serial_loop(self) -> None:
        """
        Boucle du thread de lecture : lit le port série, enregistre et publie sur MQTT.

        Tant qu'aucun arrêt n'est demandé :

        - le port est (ré)ouvert si besoin, avec une attente de
          `serial_retry_delay` secondes entre deux échecs ;
        - les morceaux reçus sont accumulés jusqu'au retour à la ligne, pour
          ne jamais traiter une ligne coupée en deux par le délai de lecture ;
        - la première ligne après l'ouverture est ignorée, car elle commence
          souvent en plein milieu ;
        - chaque ligne non vide est d'abord enregistrée (CSV et courbe, même
          si MQTT est coupé), puis publiée sur `<topic>/out/` si MQTT est
          connecté.

        Une erreur de lecture (câble débranché) ferme le port, qui sera
        rouvert au tour suivant.
        """
        partial = b""
        skip_first_line = False
        while not self.stop_event.is_set():
            ser = self._ser
            if ser is None or not ser.is_open:
                ser = self._open_serial()
                if ser is None:
                    self.stop_event.wait(self.serial_retry_delay)
                    continue
                partial = b""
                skip_first_line = True  # la 1re ligne après ouverture commence souvent en plein milieu

            try:
                partial += ser.readline()
                if not partial.endswith(b"\n"):
                    # Timeout au milieu d'une ligne : on garde le début et on attend la suite
                    if len(partial) > MAX_LINE_BYTES:
                        logger.debug("Données sans fin de ligne ignorées : %r", partial[:40])
                        partial = b""
                    continue
                raw_line, partial = partial, b""
                if skip_first_line:
                    skip_first_line = False
                    logger.debug("Première ligne après ouverture ignorée (peut être tronquée) : %r", raw_line)
                    continue

                data = raw_line.decode("utf-8", errors="replace").strip()
                if not data:
                    continue

                # Enregistrement CSV + tampon graphique (même si MQTT est momentanément coupé)
                self._record_sample(data)

                # Publication MQTT
                if self.client.is_connected():
                    info = self.client.publish(self.topic_out, payload=data, qos=0)
                    if info.rc == mqtt.MQTT_ERR_SUCCESS:
                        logger.info("Envoi MQTT [%s] : %s", self.topic_out, data)
                    else:
                        logger.warning("Échec de publication MQTT (code=%s) pour : %s", info.rc, data)
                else:
                    logger.debug("MQTT déconnecté, publication ignorée : %s", data)

            except serial.SerialException as exc:
                logger.error("Erreur de lecture série (%s). Reconnexion...", exc)
                self._close_serial()
                self.stop_event.wait(self.serial_retry_delay)
            except Exception as exc:
                logger.exception("Erreur inattendue dans la boucle série : %s", exc)
                self.stop_event.wait(1.0)

    # === Tracé Matplotlib temps réel ===

    def _auto_ylim(self, ys, current_ylim):
        """
        Calcule les limites verticales de la courbe en mode échelle automatique.

        La fenêtre est centrée sur le signal visible, avec une marge de 10 % et
        une demi-hauteur d'au moins `min_span`. Elle s'agrandit tout de suite
        quand le signal dépasse (aucun pic n'est coupé), puis se resserre
        progressivement, en environ `AUTO_SHRINK_SECONDS` (3 s), quand
        l'amplitude diminue (pas de saccades).

        Args:
            ys (list[float]): Valeurs actuellement affichées.
            current_ylim (tuple[float, float]): Limites actuelles `(bas, haut)`.

        Returns:
            tuple[float, float]: Nouvelles limites `(bas, haut)`.
        """
        lo, hi = min(ys), max(ys)
        center = (lo + hi) / 2
        half = max((hi - lo) / 2 * (1 + AUTO_MARGIN), self.min_span)
        target_lo, target_hi = center - half, center + half

        cur_lo, cur_hi = current_ylim
        # Fraction du chemin parcourue à chaque image pour revenir en ~AUTO_SHRINK_SECONDS
        alpha = 1 - math.exp(-(self.refresh_ms / 1000.0) / AUTO_SHRINK_SECONDS)

        new_lo = target_lo if target_lo < cur_lo else cur_lo + (target_lo - cur_lo) * alpha
        new_hi = target_hi if target_hi > cur_hi else cur_hi + (target_hi - cur_hi) * alpha
        return new_lo, new_hi

    def _run_plot(self) -> None:
        """
        Ouvre la fenêtre Matplotlib et rafraîchit la courbe jusqu'à sa fermeture.

        Doit tourner dans le thread principal. Toutes les `refresh_ms`
        millisecondes, la courbe est redessinée à partir de la fenêtre
        glissante, et le titre rappelle le port utilisé. Commandes disponibles :

        - **Espace** : pause / reprise de l'affichage (les mesures continuent
          d'être enregistrées et publiées) ;
        - **loupe ou main** de la barre d'outils : tant que l'un des deux
          outils est actif, la courbe est figée pour zoomer ou se déplacer.

        Fermer la fenêtre arrête la passerelle.
        """
        import matplotlib.animation as animation
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(num=1, figsize=(10, 6), dpi=120, facecolor="w", edgecolor="k")
        (line,) = ax.plot([], [], lw=1.2, label="Données du port série")

        ax.set_xlabel("Index (échantillons)")
        if self.auto_offset:
            ax.set_ylabel("Amplitude ((valeur - ligne de base) * Amp)")
        else:
            ax.set_ylabel(f"Amplitude ((valeur - {self.offset:g}) * Amp)")
        current_title = f"Sismographe en temps réel ({self._active_port or self.serial_port})"
        ax.set_title(current_title)
        if self.auto_scale:
            ax.set_ylim(-self.min_span, self.min_span)
        else:
            ax.set_ylim(-self.amax, self.amax)
        ax.set_xlim(0, self.max_points)
        ax.legend(loc="upper right")
        ax.grid(True)

        def on_close(_event) -> None:
            logger.info("Fenêtre graphique fermée.")
            self.stop_event.set()

        fig.canvas.mpl_connect("close_event", on_close)

        # Pause (touche espace) : la courbe est figée, les mesures continuent d'être enregistrées
        paused = [False]

        def on_key(event) -> None:
            if event.key == " ":
                paused[0] = not paused[0]
                logger.info("Affichage %s.", "en pause" if paused[0] else "repris")

        fig.canvas.mpl_connect("key_press_event", on_key)

        def user_navigating() -> bool:
            """Vrai si la loupe ou la main de la barre d'outils est active (zoom/déplacement)."""
            toolbar = getattr(fig.canvas, "toolbar", None)
            return bool(getattr(toolbar, "mode", ""))

        fig.text(
            0.01, 0.01,
            "Espace : pause / reprise    -    Loupe ou main actives : courbe figée pour zoomer",
            fontsize=8, color="gray",
        )

        last_title = [current_title]

        def update_graph(_frame):
            if self.stop_event.is_set():
                plt.close(fig)
                return (line,)

            port_label = self._active_port or f"{self.serial_port} - en attente"
            new_title = f"Sismographe en temps réel ({port_label})"
            frozen = paused[0] or user_navigating()
            if paused[0]:
                new_title += " - PAUSE (espace pour reprendre)"
            elif frozen:
                new_title += " - zoom / déplacement actif"
            if new_title != last_title[0]:
                ax.set_title(new_title)
                last_title[0] = new_title

            if frozen:
                return (line,)  # on ne touche ni à la courbe ni aux axes pendant la pause / le zoom

            with self._data_lock:
                xs = list(self._x_data)
                ys = list(self._y_data)

            if xs:
                line.set_data(xs, ys)
                xmin = xs[0]
                xmax = max(xs[-1], xmin + 10)
                ax.set_xlim(xmin, xmax)
                if self.auto_scale:
                    ax.set_ylim(*self._auto_ylim(ys, ax.get_ylim()))

            return (line,)

        # Conserver une référence à `ani` jusqu'à la fin de plt.show()
        self._animation = animation.FuncAnimation(
            fig,
            update_graph,
            interval=self.refresh_ms,
            cache_frame_data=False,
        )

        plt.show()

    # === Cycle de vie ===

    def start(self) -> None:
        """
        Démarre la passerelle et bloque jusqu'à son arrêt.

        Dans l'ordre : ouverture du CSV, connexion MQTT en arrière-plan
        (`connect_async`, pas de plantage si le réseau est absent), thread de
        lecture série, puis la courbe dans le thread principal (ou une simple
        attente avec `enable_plot=False`). `stop()` est appelée en sortant,
        que l'arrêt vienne de la fermeture de la fenêtre, de Ctrl+C ou de
        SIGTERM.

        Raises:
            OSError: Si le fichier CSV ne peut pas être ouvert.
        """
        logger.info(
            "Démarrage de la passerelle série (%s) <-> MQTT (%s:%s)",
            self.serial_port,
            self.mqtt_host,
            self.mqtt_port,
        )

        if self._csv_recorder is not None:
            self._csv_recorder.open()

        self.client.connect_async(self.mqtt_host, self.mqtt_port, keepalive=60)
        self.client.loop_start()

        self._serial_thread = threading.Thread(
            target=self._serial_loop,
            name="SerialReader",
            daemon=True,
        )
        self._serial_thread.start()

        try:
            if self.enable_plot:
                self._run_plot()
            else:
                while not self.stop_event.is_set():
                    self.stop_event.wait(0.5)
        except KeyboardInterrupt:
            logger.info("Interruption clavier (Ctrl+C) reçue.")
        finally:
            self.stop()

    def stop(self) -> None:
        """
        Arrête proprement la passerelle (sans effet si elle est déjà arrêtée).

        Signale l'arrêt aux threads, attend la fin du thread de lecture série
        (2,5 s au plus), déconnecte le client MQTT, ferme le port série puis
        le fichier CSV.
        """
        if self._stopped:
            return
        self._stopped = True

        logger.info("Arrêt de la passerelle...")
        self.stop_event.set()

        if self._serial_thread is not None and self._serial_thread.is_alive():
            self._serial_thread.join(timeout=2.5)

        try:
            self.client.disconnect()
        except Exception as exc:
            logger.debug("Erreur lors de la déconnexion MQTT : %s", exc)

        self.client.loop_stop()
        self._close_serial()

        if self._csv_recorder is not None:
            self._csv_recorder.close()

        logger.info("Passerelle arrêtée proprement.")


def parse_args() -> argparse.Namespace:
    """
    Lit les options de la ligne de commande.

    Les valeurs par défaut viennent des variables d'environnement (voir en
    haut du module), ou à défaut des constantes `DEFAULT_*`.

    Returns:
        argparse.Namespace: Options lues : celles de la passerelle (`port`,
            `list_ports`, `baudrate`, `host`, `mqtt_port`, `transport`,
            `topic`, `username`, `password`, `debug`) et celles de la courbe
            et du CSV (`amp`, `offset`, `amax`, `min_span`, `max_points`,
            `refresh_ms`, `csv`, `no_csv`, `no_plot`).
    """
    parser = argparse.ArgumentParser(
        description="Passerelle Série <-> MQTT avec tracé Matplotlib et sauvegarde CSV."
    )
    parser.add_argument(
        "--port",
        default=DEFAULT_SERIAL_PORT,
        help="Port série (défaut: auto, ex: COM25 ou /dev/ttyUSB0)",
    )
    parser.add_argument(
        "--list-ports",
        action="store_true",
        help="Liste les ports série disponibles et quitte",
    )
    parser.add_argument("--baudrate", type=int, default=DEFAULT_BAUDRATE, help="Vitesse en bauds (défaut: 9600)")
    parser.add_argument("--host", default=DEFAULT_MQTT_HOST, help="Adresse du broker MQTT")
    parser.add_argument("--mqtt-port", type=int, default=DEFAULT_MQTT_PORT, help="Port du broker MQTT")
    parser.add_argument(
        "--transport",
        choices=["websockets", "tcp"],
        default=DEFAULT_MQTT_TRANSPORT,
        help="Transport MQTT (websockets ou tcp)",
    )
    parser.add_argument("--topic", default=DEFAULT_MQTT_TOPIC, help="Topic MQTT racine")
    parser.add_argument("--username", default=DEFAULT_MQTT_USERNAME, help="Identifiant MQTT")
    parser.add_argument("--password", default=DEFAULT_MQTT_PASSWORD, help="Mot de passe MQTT")

    # Options graphique & CSV
    parser.add_argument("--amp", type=float, default=DEFAULT_AMP, help="Facteur d'amplification (défaut: 50)")
    parser.add_argument(
        "--offset",
        type=parse_offset,
        default=DEFAULT_OFFSET,
        help="Valeur au repos du capteur, ou 'auto' pour une ligne de base calculée en continu (défaut: auto)",
    )
    parser.add_argument(
        "--amax",
        type=float,
        default=DEFAULT_AMAX,
        help="Fixe l'échelle verticale à +/- Amax (défaut: échelle automatique adaptée à l'amplitude)",
    )
    parser.add_argument(
        "--min-span",
        type=float,
        default=DEFAULT_MIN_SPAN,
        help="Demi-hauteur minimale de la fenêtre en mode automatique (défaut: 5000)",
    )
    parser.add_argument(
        "--max-points",
        type=int,
        default=DEFAULT_MAX_POINTS,
        help="Nombre de points affichés sur la fenêtre glissante (défaut: 500)",
    )
    parser.add_argument(
        "--refresh-ms",
        type=int,
        default=DEFAULT_REFRESH_MS,
        help="Intervalle de rafraîchissement du graphe en ms (défaut: 200)",
    )
    parser.add_argument(
        "--csv",
        default=DEFAULT_CSV_FILE,
        help="Nom de base du CSV ; la date et l'heure de lancement sont ajoutées "
             "(défaut: donnees.csv -> donnees_AAAA-MM-JJ_HHhMMmSS.csv)",
    )
    parser.add_argument("--no-csv", action="store_true", help="Désactive l'enregistrement CSV")
    parser.add_argument("--no-plot", action="store_true", help="Désactive l'affichage Matplotlib (mode sans écran)")
    parser.add_argument("--debug", action="store_true", help="Active les logs détaillés (DEBUG)")
    return parser.parse_args()


def main() -> None:
    """
    Point d'entrée : lit les options, configure les logs et lance la passerelle.

    Avec `--list-ports`, affiche seulement les ports série et quitte. Le CSV
    de la session est nommé d'après l'heure de lancement (voir
    `session_csv_path()`). Ctrl+C (SIGINT) et SIGTERM déclenchent un arrêt
    propre de la passerelle.
    """
    args = parse_args()

    if args.list_ports:
        list_available_ports()
        return

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    bridge = SerialMqttPlotBridge(
        serial_port=args.port,
        baudrate=args.baudrate,
        mqtt_host=args.host,
        mqtt_port=args.mqtt_port,
        mqtt_transport=args.transport,
        mqtt_topic=args.topic,
        mqtt_username=args.username,
        mqtt_password=args.password,
        amp=args.amp,
        offset=args.offset,
        amax=args.amax,
        min_span=args.min_span,
        max_points=args.max_points,
        refresh_ms=args.refresh_ms,
        csv_file=None if args.no_csv else session_csv_path(args.csv, datetime.now()),
        enable_plot=not args.no_plot,
    )

    def handle_signal(signum, frame) -> None:
        bridge.stop_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_signal)

    bridge.start()


if __name__ == "__main__":
    main()
