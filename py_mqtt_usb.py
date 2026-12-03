"""
Passerelle bidirectionnelle port série (USB/Arduino) <-> MQTT configurée par un fichier JSON.

Même principe que la passerelle légère (`<topic>/out/` pour les mesures,
`<topic>/in/` pour les commandes), mais le broker et le topic sont lus dans
un fichier JSON, et les identifiants MQTT sont demandés au lancement. Les
protocoles `mqtt`, `mqtts`, `ws` et `wss` sont pris en charge.

Exemples d'utilisation :

```bash
python py_mqtt_usb.py
python py_mqtt_usb.py COM25
python py_mqtt_usb.py COM25 115200
python py_mqtt_usb.py /dev/ttyUSB0 9600 --config arduino_mqtt_data.json
python py_mqtt_usb.py --list-ports
```

Le fichier JSON de configuration (par défaut `arduino_mqtt_data.json`) doit
contenir :

```json
{
  "broker_url": "wss.webprofs.fr",
  "broker_port": 443,
  "broker_protocol_mqtt_mqtts_ws_wss": "wss",
  "salle": "FABLAB_21_22",
  "KEY": "irem/sismo"
}
```
"""

import argparse
import getpass
import json
import logging
import os
import secrets
import signal
import ssl
import sys
import threading
from typing import Dict, Optional, Tuple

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

DEFAULT_CONFIG_FILE = "arduino_mqtt_data.json"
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

SUPPORTED_PROTOCOLS: Dict[str, Tuple[str, bool]] = {
    "mqtt": ("tcp", False),
    "mqtts": ("tcp", True),
    "ws": ("websockets", False),
    "wss": ("websockets", True),
}

MAX_LINE_BYTES = 256  # au-delà, une "ligne" sans fin de ligne est considérée comme du bruit

logger = logging.getLogger("py_mqtt_usb")


def list_available_ports() -> None:
    """
    Affiche tous les ports série détectés sur la machine.

    Pour chaque port : son nom (`COM7`, `/dev/ttyUSB0`...), sa description,
    son fabricant et son identifiant USB `VID:PID`. Pratique pour savoir quel
    port passer en argument quand plusieurs cartes sont branchées.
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
            "Passez le port en argument pour en choisir un autre.",
            others,
            chosen.device,
            chosen.description,
        )
    else:
        logger.info("Port série détecté automatiquement : %s (%s)", chosen.device, chosen.description)

    return chosen.device


def load_mqtt_config(config_path: str) -> dict:
    """
    Charge et vérifie le fichier JSON de configuration MQTT.

    Le fichier doit contenir les clés `broker_url`, `broker_port`,
    `broker_protocol_mqtt_mqtts_ws_wss` (`mqtt`, `mqtts`, `ws` ou `wss`),
    `salle` et `KEY`. Le topic racine est `<salle>/<KEY>`.

    Args:
        config_path (str): Chemin du fichier JSON.

    Returns:
        dict: Configuration prête à l'emploi, avec les clés `broker_url` (str),
            `broker_port` (int), `protocol_name` (str), `transport` (`tcp` ou
            `websockets`), `use_tls` (bool) et `base_topic` (str).

    Raises:
        RuntimeError: Si le fichier est introuvable ou n'est pas du JSON
            valide, ou si une clé manque ou a une valeur invalide. Le message
            explique le problème en français.
    """
    try:
        with open(config_path, mode="r", encoding="utf-8") as file:
            raw = json.load(file)
    except OSError as exc:
        raise RuntimeError(
            f"Le fichier de configuration '{config_path}' est introuvable ou illisible ({exc})."
        ) from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Le fichier JSON '{config_path}' est invalide (ligne {exc.lineno}, colonne {exc.colno}) : {exc.msg}"
        ) from exc

    required_keys = (
        "broker_url",
        "broker_port",
        "broker_protocol_mqtt_mqtts_ws_wss",
        "salle",
        "KEY",
    )
    missing = [k for k in required_keys if k not in raw]
    if missing:
        raise RuntimeError(
            f"Clé(s) manquante(s) dans '{config_path}' : {', '.join(missing)}"
        )

    proto_raw = str(raw["broker_protocol_mqtt_mqtts_ws_wss"]).strip().lower()
    if proto_raw not in SUPPORTED_PROTOCOLS:
        raise RuntimeError(
            f"Protocole '{proto_raw}' non supporté dans '{config_path}'. "
            f"Valeurs attendues : {', '.join(SUPPORTED_PROTOCOLS)}"
        )

    try:
        broker_port = int(raw["broker_port"])
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"'broker_port' invalide dans '{config_path}' : {raw['broker_port']!r}") from exc

    transport, use_tls = SUPPORTED_PROTOCOLS[proto_raw]
    salle = str(raw["salle"]).strip().strip("/")
    key = str(raw["KEY"]).strip().strip("/")

    return {
        "broker_url": str(raw["broker_url"]).strip(),
        "broker_port": broker_port,
        "protocol_name": proto_raw,
        "transport": transport,
        "use_tls": use_tls,
        "base_topic": f"{salle}/{key}",
    }


class UsbMqttBridge:
    """
    Pont thread-safe entre un port série USB et un broker MQTT.

    Un thread lit le port série en continu et publie chaque ligne sur
    `<base_topic>/out/`. Le client MQTT, dont la boucle réseau tourne dans son
    propre thread, renvoie au port série les messages reçus sur
    `<base_topic>/in/`. Un verrou protège le port série, partagé par ces deux
    threads.

    Args:
        serial_port (str): Port série (`COM25`, `/dev/ttyUSB0`...) ou `auto`
            pour le détecter automatiquement à chaque (re)connexion.
        baudrate (int): Vitesse du port série en bauds.
        mqtt_host (str): Adresse du broker MQTT.
        mqtt_port (int): Port du broker MQTT.
        mqtt_transport (str): Transport MQTT : `websockets` ou `tcp`.
        use_tls (bool): True pour chiffrer la connexion (`mqtts`, `wss`).
        base_topic (str): Topic racine (`<salle>/<KEY>` dans le JSON).
        mqtt_username (str): Identifiant MQTT (chaîne vide : pas d'authentification).
        mqtt_password (str): Mot de passe MQTT.
        serial_retry_delay (float, optional): Attente en secondes avant une
            nouvelle tentative d'ouverture du port série. Par défaut 3.0.
        arduino_reset_delay (float, optional): Attente en secondes après
            l'ouverture du port, le temps que l'Arduino redémarre. Par défaut 2.0.

    Attributes:
        topic_out (str): Topic de publication des mesures (`<base_topic>/out/`).
        topic_in (str): Topic des commandes à transmettre au capteur (`<base_topic>/in/`).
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
        use_tls: bool,
        base_topic: str,
        mqtt_username: str,
        mqtt_password: str,
        serial_retry_delay: float = 3.0,
        arduino_reset_delay: float = 2.0,
    ) -> None:
        self.serial_port = serial_port
        self.baudrate = baudrate
        self.mqtt_host = mqtt_host
        self.mqtt_port = mqtt_port
        self.mqtt_transport = mqtt_transport
        self.use_tls = use_tls

        clean_topic = base_topic.strip("/")
        self.topic_out = f"{clean_topic}/out/"
        self.topic_in = f"{clean_topic}/in/"

        self.mqtt_username = mqtt_username
        self.mqtt_password = mqtt_password
        self.serial_retry_delay = serial_retry_delay
        self.arduino_reset_delay = arduino_reset_delay

        self.stop_event = threading.Event()
        self._stopped = False
        self._serial_lock = threading.Lock()
        self._ser: Optional[serial.Serial] = None
        self._active_port: Optional[str] = None
        self._serial_thread: Optional[threading.Thread] = None

        self.client = self._create_mqtt_client()

    def _create_mqtt_client(self) -> mqtt.Client:
        """
        Crée et configure le client MQTT (compatible paho-mqtt 1.x et 2.x).

        L'identifiant client est tiré au hasard (`pymqttusb-xxxxxxxx`) pour que
        plusieurs passerelles puissent tourner en même temps. Le chiffrement
        TLS n'est activé que si `use_tls` est vrai, et la reconnexion
        automatique attend de 1 à 120 s entre deux essais.

        Returns:
            paho.mqtt.client.Client: Client prêt à être connecté, avec les
                callbacks `_on_connect`, `_on_disconnect` et `_on_message`.
        """
        client_id = f"pymqttusb-{secrets.token_hex(4)}"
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

        if self.use_tls:
            client.tls_set(ca_certs=CA_CERTS, tls_version=ssl.PROTOCOL_TLS_CLIENT)

        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.reconnect_delay_set(min_delay=1, max_delay=120)

        logger.info(
            "Client MQTT initialisé (id=%s, transport=%s, tls=%s)",
            client_id,
            self.mqtt_transport,
            "oui" if self.use_tls else "non",
        )
        return client

    # === Callbacks MQTT ===

    def _on_connect(self, client: mqtt.Client, userdata, flags, rc: int) -> None:
        """
        Callback paho appelé quand le broker répond à la demande de connexion.

        En cas de succès, la passerelle s'abonne au topic `<base_topic>/in/`.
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
            logger.error("Problème de connexion MQTT (code=%s)", rc)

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
        Callback paho appelé à chaque message reçu sur `<base_topic>/in/`.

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
        Arduino, d'où l'attente de `arduino_reset_delay` secondes, puis le
        tampon de réception est vidé.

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

    def _serial_loop(self) -> None:
        """
        Boucle du thread de lecture : lit le port série et publie sur MQTT.

        Tant qu'aucun arrêt n'est demandé :

        - le port est (ré)ouvert si besoin, avec une attente de
          `serial_retry_delay` secondes entre deux échecs ;
        - les morceaux reçus sont accumulés jusqu'au retour à la ligne, pour
          ne jamais publier une ligne coupée en deux par le délai de lecture ;
        - la première ligne après l'ouverture est ignorée, car elle commence
          souvent en plein milieu ;
        - chaque ligne non vide est publiée sur `<base_topic>/out/`. Si MQTT
          est déconnecté, elle est perdue (pas de mise en mémoire tampon).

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
                    # Timeout au milieu d'une ligne (ou aucune donnée) : on attend la suite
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

                if self.client.is_connected():
                    info = self.client.publish(self.topic_out, payload=data, qos=0)
                    if info.rc == mqtt.MQTT_ERR_SUCCESS:
                        logger.info("Envoi MQTT [%s] : %s", self.topic_out, data)
                    else:
                        logger.warning("Échec de publication MQTT (code=%s) pour : %s", info.rc, data)
                else:
                    logger.debug("MQTT déconnecté, donnée ignorée : %s", data)

            except serial.SerialException as exc:
                logger.error("Erreur de lecture série (%s). Reconnexion...", exc)
                self._close_serial()
                self.stop_event.wait(self.serial_retry_delay)
            except Exception as exc:
                logger.exception("Erreur inattendue dans la boucle série : %s", exc)
                self.stop_event.wait(1.0)

    # === Cycle de vie ===

    def start(self) -> None:
        """
        Démarre la passerelle et bloque jusqu'à son arrêt.

        La connexion MQTT est lancée en arrière-plan (`connect_async`), ce qui
        évite un plantage si le réseau est absent au démarrage, puis le thread
        de lecture série démarre. La méthode attend ensuite `stop_event`
        (Ctrl+C, SIGTERM) et appelle `stop()` en sortant.
        """
        logger.info(
            "Démarrage de py_mqtt_usb : série (%s) <-> MQTT (%s:%s)",
            self.serial_port,
            self.mqtt_host,
            self.mqtt_port,
        )

        self.client.connect_async(self.mqtt_host, self.mqtt_port, keepalive=60)
        self.client.loop_start()

        self._serial_thread = threading.Thread(
            target=self._serial_loop,
            name="SerialReader",
            daemon=True,
        )
        self._serial_thread.start()

        try:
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
        (2,5 s au plus), déconnecte le client MQTT puis ferme le port série.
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
        logger.info("Passerelle arrêtée proprement.")


def parse_args() -> argparse.Namespace:
    """
    Lit les options de la ligne de commande.

    Le port et la vitesse sont des arguments positionnels facultatifs
    (`python py_mqtt_usb.py COM25 115200`).

    Returns:
        argparse.Namespace: Options lues : `port`, `baudrate`, `config`,
            `list_ports`, `username`, `password` et `debug`.
    """
    parser = argparse.ArgumentParser(
        description="Passerelle USB Série <-> MQTT configurée via arduino_mqtt_data.json."
    )
    parser.add_argument(
        "port",
        nargs="?",
        default=DEFAULT_SERIAL_PORT,
        help="Port série (défaut: auto, ex: COM25 ou /dev/ttyUSB0)",
    )
    parser.add_argument(
        "baudrate",
        nargs="?",
        type=int,
        default=DEFAULT_BAUDRATE,
        help="Vitesse de communication en bauds (défaut: 9600)",
    )
    parser.add_argument(
        "--config",
        default=DEFAULT_CONFIG_FILE,
        help="Fichier JSON de configuration MQTT (défaut: arduino_mqtt_data.json)",
    )
    parser.add_argument(
        "--list-ports",
        action="store_true",
        help="Liste les ports série disponibles et quitte",
    )
    parser.add_argument(
        "--username",
        default=os.getenv("MQTT_USERNAME"),
        help="Identifiant MQTT (sinon demandé au clavier)",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("MQTT_PASSWORD"),
        help="Mot de passe MQTT (sinon demandé de façon masquée)",
    )
    parser.add_argument("--debug", action="store_true", help="Active les logs détaillés (DEBUG)")
    return parser.parse_args()


def main() -> None:
    """
    Point d'entrée : charge la configuration, demande les identifiants et lance la passerelle.

    Si `--username` (ou `MQTT_USERNAME`) n'est pas donné, l'identifiant est
    demandé au clavier, puis le mot de passe est demandé sans être affiché.
    Ctrl+C (SIGINT) et SIGTERM déclenchent un arrêt propre de la passerelle.

    Raises:
        SystemExit: Avec le code 1 si la configuration JSON est invalide, ou
            le code 0 si la saisie des identifiants est interrompue.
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

    try:
        conf = load_mqtt_config(args.config)
    except RuntimeError as exc:
        logger.error("%s", exc)
        sys.exit(1)

    username = args.username
    password = args.password
    if username is None:
        try:
            username = input("Entrez votre identifiant MQTT (laisser vide si aucun) : ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            sys.exit(0)
    if username and password is None:
        try:
            password = getpass.getpass("Entrez votre mot de passe MQTT : ")
        except (EOFError, KeyboardInterrupt):
            print()
            sys.exit(0)

    bridge = UsbMqttBridge(
        serial_port=args.port,
        baudrate=args.baudrate,
        mqtt_host=conf["broker_url"],
        mqtt_port=conf["broker_port"],
        mqtt_transport=conf["transport"],
        use_tls=conf["use_tls"],
        base_topic=conf["base_topic"],
        mqtt_username=username or "",
        mqtt_password=password or "",
    )

    def handle_signal(signum, frame) -> None:
        bridge.stop_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_signal)

    bridge.start()


if __name__ == "__main__":
    main()
