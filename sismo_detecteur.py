"""
Détecteur de tremblements de terre pour le sismographe (script indépendant de la passerelle).

Fonctionnement :

1. Le script écoute les mesures publiées par la passerelle sur MQTT
   (`<topic>/out/`), ou relit un fichier CSV enregistré (`--file`).
2. Il détecte les secousses avec la méthode STA/LTA, utilisée par les
   réseaux sismologiques : on compare l'énergie du signal sur la dernière
   seconde (STA) au bruit de fond des 30 dernières secondes (LTA). Au-delà
   d'un rapport de 4, une secousse commence.
3. Il cherche dans les catalogues officiels (EMSC, puis USGS) le séisme dont
   les ondes arrivent au capteur au bon moment, et donne sa **magnitude**, sa
   région et sa distance.

Pourquoi la magnitude vient des catalogues : un capteur seul et non étalonné
ne peut pas mesurer une magnitude (il faudrait connaître sa réponse en
mouvement réel du sol et la distance du séisme). Le script donne donc :

- immédiatement : l'alerte locale (heure, durée, amplitude, rapport STA/LTA)
  et une magnitude relative, log10(amplitude / bruit de fond), qui permet de
  comparer les secousses entre elles ;
- quelques minutes plus tard : la magnitude officielle si un séisme
  correspond, sinon l'indication « vibration locale probable » (porte,
  passage, travaux...).

Exemples d'utilisation :

```bash
python sismo_detecteur.py --lat 48.85 --lon 2.35
python sismo_detecteur.py --file donnees_2026-11-19_14h30m05.csv --lat 48.85 --lon 2.35
python sismo_detecteur.py --file donnees.csv --rate 20   # ancien CSV sans colonne date_heure
```

Sorties : console, MQTT `<topic>/alerte` (JSON) et fichier `evenements.csv`.
Seule une plage horaire est envoyée aux catalogues : la position du capteur
reste sur cette machine.

Si le capteur a été étalonné avec `sismo_etalonnage.py` (fichier
`etalonnage.json`), la magnitude estimée par le capteur est affichée à côté
de la magnitude officielle.
"""

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import logging
import math
import os
import secrets
import signal
import ssl
import threading
import time
from typing import Callable, List, Optional, Tuple
import urllib.error
import urllib.parse
import urllib.request

# Certificats racines pour vérifier le broker MQTT. Ceux de certifi sont préférés : le magasin
# de Windows peut contenir un intermédiaire Let's Encrypt expiré qui fait échouer la connexion
# TLS ("certificate has expired"). Sans certifi, le magasin du système est utilisé.
try:
    import certifi
    CA_CERTS: Optional[str] = certifi.where()
except ImportError:
    CA_CERTS = None

# === Configuration MQTT (identique à la passerelle) ===
DEFAULT_MQTT_HOST = os.getenv("MQTT_HOST", "wss.webprofs.fr")
DEFAULT_MQTT_PORT = int(os.getenv("MQTT_PORT", "443"))
DEFAULT_MQTT_TRANSPORT = os.getenv("MQTT_TRANSPORT", "websockets")
DEFAULT_MQTT_TOPIC = os.getenv("MQTT_TOPIC", "FABLAB_21_22/irem/sismo")
DEFAULT_MQTT_USERNAME = os.getenv("MQTT_USERNAME", "fablab2122")
DEFAULT_MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "2122")

# === Détection STA/LTA ===
DEFAULT_STA_S = 1.0  # moyenne courte : ce qui se passe maintenant
DEFAULT_LTA_S = 30.0  # moyenne longue : le bruit de fond habituel
DEFAULT_TRIGGER = 4.0  # une secousse commence quand STA/LTA dépasse ce rapport
DEFAULT_DETRIGGER = 1.5  # elle se termine quand le rapport redescend sous celui-ci
BASELINE_SECONDS = 60.0  # ligne de base (valeur au repos) : suit la dérive lente du capteur
MAX_EVENT_S = 600.0  # au-delà, la secousse est clôturée de force
NOISE_FLOOR = 1.0  # bruit minimal (unités²) : évite les fausses alertes sur un signal parfaitement plat
DEFAULT_RATE = 60.0  # mesures/s supposées pour un CSV sans colonne date_heure
DEFAULT_EVENTS_CSV = "evenements.csv"
SILENCE_WARNING_S = 30.0

# === Catalogues sismologiques ===
CATALOGS = (
    ("EMSC", "https://www.seismicportal.eu/fdsnws/event/1/query", "json"),
    ("USGS", "https://earthquake.usgs.gov/fdsnws/event/1/query", "geojson"),
)
CATALOG_MIN_MAG = 1.5
CATALOG_RETRY_DELAYS_S = (60, 180, 420, 900, 1800)  # les catalogues publient en quelques minutes
CATALOG_LAG_WARNING_S = 1800
EARTH_RADIUS_KM = 6371.0
KM_PER_DEGREE = 111.19
SURFACE_WAVE_KM_S = 2.8  # ondes de surface les plus lentes : fin de la fenêtre d'arrivée

# Première arrivée des ondes P (approximation IASP91, foyer superficiel) : (distance en degrés, secondes)
P_FIRST_ARRIVAL = (
    (0, 0), (1, 20), (2, 35), (5, 77), (10, 148), (15, 213), (20, 277), (25, 327),
    (30, 373), (40, 458), (50, 538), (60, 606), (70, 666), (80, 722), (90, 770),
    (100, 815), (120, 905), (140, 1150), (180, 1212),
)

# === Étalonnage du capteur (calculé par sismo_etalonnage.py) ===
DEFAULT_CALIBRATION_FILE = "etalonnage.json"
MS_DISTANCE_COEF = 1.66  # coefficient de distance de la magnitude des ondes de surface (formule de Prague)

logger = logging.getLogger("sismo_detecteur")


# =====================================================================
# Outils de sismologie
# =====================================================================

def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calcule la distance entre deux points à la surface de la Terre (formule de haversine).

    La Terre est assimilée à une sphère de rayon `EARTH_RADIUS_KM` (6371 km).

    Args:
        lat1 (float): Latitude du premier point (degrés).
        lon1 (float): Longitude du premier point (degrés).
        lat2 (float): Latitude du second point (degrés).
        lon2 (float): Longitude du second point (degrés).

    Returns:
        float: Distance le long de la surface (km).
    """
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def p_travel_time_s(dist_km: float) -> float:
    """
    Estime le temps de trajet des premières ondes P jusqu'au capteur.

    Interpolation linéaire dans la table `P_FIRST_ARRIVAL` (approximation du
    modèle IASP91 pour un foyer superficiel).

    Args:
        dist_km (float): Distance entre l'épicentre et le capteur (km).

    Returns:
        float: Temps de trajet des ondes P (s).
    """
    deg = dist_km / KM_PER_DEGREE
    for (d0, t0), (d1, t1) in zip(P_FIRST_ARRIVAL, P_FIRST_ARRIVAL[1:]):
        if deg <= d1:
            return t0 + (t1 - t0) * (deg - d0) / (d1 - d0)
    return float(P_FIRST_ARRIVAL[-1][1])


def arrival_window_s(dist_km: float) -> Tuple[float, float]:
    """
    Donne l'intervalle de temps pendant lequel un séisme peut être détecté par le capteur.

    Le début correspond aux premières ondes P (90 % du temps de trajet, moins
    60 s de marge), la fin aux ondes de surface les plus lentes
    (`SURFACE_WAVE_KM_S`, 2,8 km/s), plus 180 s de marge.

    Args:
        dist_km (float): Distance entre l'épicentre et le capteur (km).

    Returns:
        tuple[float, float]: Délais minimal et maximal (s) entre l'heure
            d'origine du séisme et sa détection.
    """
    return 0.9 * p_travel_time_s(dist_km) - 60.0, dist_km / SURFACE_WAVE_KM_S + 180.0


def min_detectable_magnitude(dist_km: float) -> float:
    """
    Estime la magnitude minimale qu'un séisme doit avoir pour être vu par le capteur.

    Estimation prudente pour un capteur pédagogique, à ajuster selon la
    sensibilité de votre capteur : environ 2,6 à 100 km, 4,2 à 1 000 km et
    5,8 à 10 000 km. En dessous de 10 km, la valeur à 10 km est utilisée.

    Args:
        dist_km (float): Distance entre l'épicentre et le capteur (km).

    Returns:
        float: Magnitude minimale détectable à cette distance.
    """
    return 1.0 + 1.6 * math.log10(max(dist_km, 10.0) / 10.0)


def sensor_magnitude(
    amplitude: float,
    dist_km: float,
    constant: float,
    distance_coef: float = MS_DISTANCE_COEF,
) -> float:
    """
    Estime la magnitude d'un séisme à partir de l'amplitude mesurée par le capteur.

    On utilise la formule de la magnitude des ondes de surface (Ms), dans
    laquelle la constante C remplace l'étalonnage inconnu du capteur :

    `M = log10(A) + b × log10(Δ) + C`

    avec A l'amplitude en unités du capteur, Δ la distance en degrés
    (1° ≈ 111 km) et b le coefficient de distance (1,66 dans la formule
    officielle). C, et éventuellement b, sont calculés par
    `sismo_etalonnage.py` à partir de séismes déjà identifiés.

    Args:
        amplitude (float): Amplitude maximale mesurée, en unités du capteur
            (par rapport à la ligne de base).
        dist_km (float): Distance entre l'épicentre et le capteur (km).
        constant (float): Constante d'étalonnage C du capteur.
        distance_coef (float, optional): Coefficient de distance b.
            Par défaut 1,66.

    Returns:
        float: Magnitude estimée.
    """
    degrees = max(dist_km / KM_PER_DEGREE, 0.1)
    return math.log10(max(amplitude, 1.0)) + distance_coef * math.log10(degrees) + constant


def relative_magnitude(peak: float, noise: float) -> float:
    """
    Calcule la magnitude relative d'une secousse : log10(amplitude maximale / bruit de fond).

    C'est le même principe que l'échelle de Richter, qui est le logarithme
    d'une amplitude comparée à une amplitude de référence. Ici, la référence
    est le bruit de fond du capteur juste avant la secousse :

    - 0 : secousse au niveau du bruit de fond ;
    - 1 : amplitude 10 fois plus grande que le bruit ;
    - 2 : amplitude 100 fois plus grande, et ainsi de suite.

    Ce n'est **pas** une magnitude de Richter. Elle ne tient compte ni de la
    distance de la source ni du mouvement réel du sol : elle sert à comparer
    les secousses enregistrées par ce capteur. Une secousse locale (table,
    porte, pas) peut avoir une magnitude relative élevée. Prendre directement
    log10 de l'amplitude brute donnerait des valeurs de 3 à 4, trompeuses car
    elles ressemblent à de vrais séismes.

    Args:
        peak (float): Amplitude maximale de la secousse (unités du capteur).
        noise (float): Bruit de fond avant la secousse (unités du capteur).

    Returns:
        float: Magnitude relative (peut être négative si l'amplitude reste
            sous le bruit de fond).
    """
    return math.log10(max(peak, 1e-6) / max(noise, 1e-6))


def load_calibration(path: Optional[str]) -> Optional[dict]:
    """
    Charge l'étalonnage du capteur écrit par `sismo_etalonnage.py`.

    Args:
        path (str or None): Chemin du fichier JSON (`etalonnage.json` par défaut).

    Returns:
        dict or None: Étalonnage avec les clés `constante`, `coef_distance`,
            `nb_seismes` et `erreur_rms`, ou None si le fichier n'existe pas ou
            est illisible (la magnitude du capteur n'est alors pas calculée).
    """
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        calibration = {
            "constante": float(data["constante"]),
            "coef_distance": float(data.get("coef_distance", MS_DISTANCE_COEF)),
            "nb_seismes": int(data.get("nb_seismes", 0)),
            "erreur_rms": data.get("erreur_rms"),
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Étalonnage %s illisible (%s) : magnitude du capteur non calculée.", path, exc)
        return None
    logger.info(
        "Étalonnage chargé (%s) : C = %.2f, b = %.2f, établi sur %d séisme(s).",
        path, calibration["constante"], calibration["coef_distance"], calibration["nb_seismes"],
    )
    return calibration


@dataclass
class Quake:
    """
    Séisme publié par un catalogue sismologique (EMSC ou USGS).

    Attributes:
        time (datetime): Heure d'origine du séisme (UTC).
        lat (float): Latitude de l'épicentre (degrés).
        lon (float): Longitude de l'épicentre (degrés).
        depth_km (float or None): Profondeur du foyer (km), si elle est connue.
        mag (float): Magnitude.
        mag_type (str): Type de magnitude (`mb`, `ml`, `mw`...).
        region (str): Nom de la région.
        source (str): Catalogue d'origine (`EMSC` ou `USGS`).
    """

    time: datetime  # heure d'origine (UTC)
    lat: float
    lon: float
    depth_km: Optional[float]
    mag: float
    mag_type: str
    region: str
    source: str


@dataclass
class Match:
    """
    Séisme de catalogue associé à une secousse détectée.

    Attributes:
        quake (Quake): Séisme retenu.
        dist_km (float): Distance entre son épicentre et le capteur (km).
    """

    quake: Quake
    dist_km: float


def _parse_catalog_time(value) -> datetime:
    """
    Convertit l'heure donnée par un catalogue en datetime UTC.

    L'USGS donne des millisecondes depuis le 1er janvier 1970, l'EMSC un texte
    ISO (ex. `2026-11-19T14:30:05.1Z`). La partie décimale est complétée à
    6 chiffres pour rester compatible avec Python < 3.11.

    Args:
        value (int, float or str): Heure telle que fournie par le catalogue.

    Returns:
        datetime: Heure avec fuseau UTC.

    Raises:
        ValueError: Si le texte n'est pas une date reconnue.
    """
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000.0, tz=timezone.utc)
    text = str(value).strip().replace("T", " ").replace("Z", "").split("+")[0]
    if "." in text:  # compatibilité Python < 3.11 : 6 chiffres après la virgule
        main, frac = text.split(".", 1)
        text = f"{main}.{(frac + '000000')[:6]}"
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def _parse_feature(feature: dict, source: str) -> Optional[Quake]:
    """
    Convertit un séisme au format GeoJSON (EMSC ou USGS) en `Quake`.

    Les deux catalogues ne nomment pas les champs de la même façon
    (`magtype` ou `magType`, `flynn_region` ou `place`, profondeur dans les
    propriétés ou dans les coordonnées) : les deux variantes sont acceptées.

    Args:
        feature (dict): Élément de la liste `features` renvoyée par le catalogue.
        source (str): Nom du catalogue (`EMSC` ou `USGS`).

    Returns:
        Quake or None: Le séisme, ou None si un champ indispensable (heure,
            magnitude, position) manque ou est invalide.
    """
    props = feature.get("properties") or {}
    coords = (feature.get("geometry") or {}).get("coordinates") or [None, None, None]
    try:
        depth = props.get("depth")
        if depth is None and len(coords) > 2 and coords[2] is not None:
            depth = abs(coords[2])
        return Quake(
            time=_parse_catalog_time(props["time"]),
            lat=float(props.get("lat", coords[1])),
            lon=float(props.get("lon", coords[0])),
            depth_km=float(depth) if depth is not None else None,
            mag=float(props["mag"]),
            mag_type=str(props.get("magtype") or props.get("magType") or ""),
            region=str(props.get("flynn_region") or props.get("place") or "région inconnue"),
            source=source,
        )
    except (KeyError, TypeError, ValueError):
        return None


def fetch_quakes(start_utc: datetime, end_utc: datetime) -> List[Quake]:
    """
    Liste les séismes d'une plage horaire dans les catalogues officiels.

    Interroge le service web FDSN de l'EMSC, puis celui de l'USGS si l'EMSC
    ne répond pas. Seuls les séismes de magnitude au moins `CATALOG_MIN_MAG`
    (1,5) sont demandés. Aucune position n'est envoyée, seulement la plage
    horaire.

    Args:
        start_utc (datetime): Début de la plage (heure d'origine, UTC).
        end_utc (datetime): Fin de la plage (heure d'origine, UTC).

    Returns:
        list[Quake]: Séismes trouvés (liste vide s'il n'y en a aucun).

    Raises:
        ConnectionError: Si aucun des deux catalogues n'a pu être joint ou
            n'a renvoyé une réponse lisible.
    """
    params = {
        "starttime": start_utc.strftime("%Y-%m-%dT%H:%M:%S"),
        "endtime": end_utc.strftime("%Y-%m-%dT%H:%M:%S"),
        "minmagnitude": CATALOG_MIN_MAG,
        "orderby": "time",
        "limit": 2000,
    }
    last_error: Optional[Exception] = None
    for source, url, fmt in CATALOGS:
        query = urllib.parse.urlencode({**params, "format": fmt})
        request = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": "sismo-detecteur/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=30) as resp:
                body = resp.read()
        except (urllib.error.URLError, OSError) as exc:
            logger.debug("Catalogue %s indisponible : %s", source, exc)
            last_error = exc
            continue
        if not body.strip():  # EMSC répond « 204 No Content » quand il n'y a aucun séisme
            return []
        try:
            features = json.loads(body).get("features", [])
        except ValueError as exc:
            last_error = exc
            continue
        return [q for q in (_parse_feature(f, source) for f in features) if q is not None]
    raise ConnectionError(f"aucun catalogue joignable ({last_error})")


def find_matching_quake(quakes: List[Quake], detected_utc: datetime, lat: float, lon: float) -> Optional[Match]:
    """
    Cherche le séisme qui explique une secousse détectée.

    Un séisme est retenu si la détection tombe dans sa fenêtre d'arrivée (voir
    `arrival_window_s()`) et si sa magnitude atteint la magnitude minimale
    visible à cette distance (voir `min_detectable_magnitude()`). S'il y en a
    plusieurs, on garde celui qui dépasse ce seuil de la plus grande marge.

    Args:
        quakes (list[Quake]): Séismes candidats (voir `fetch_quakes()`).
        detected_utc (datetime): Heure de début de la secousse (UTC).
        lat (float): Latitude du capteur (degrés).
        lon (float): Longitude du capteur (degrés).

    Returns:
        Match or None: Le séisme retenu et sa distance, ou None si aucun ne
            correspond.
    """
    best: Optional[Tuple[float, Match]] = None
    for q in quakes:
        dist = distance_km(lat, lon, q.lat, q.lon)
        delay = (detected_utc - q.time).total_seconds()
        low, high = arrival_window_s(dist)
        if not low <= delay <= high:
            continue
        margin = q.mag - min_detectable_magnitude(dist)
        if margin < 0:
            continue
        if best is None or margin > best[0]:
            best = (margin, Match(q, dist))
    return best[1] if best else None


def search_window(detected_utc: datetime) -> Tuple[datetime, datetime]:
    """
    Calcule la plage d'heures d'origine à demander aux catalogues.

    Elle remonte assez loin pour inclure un séisme aux antipodes dont les
    ondes de surface arriveraient seulement maintenant, et va jusqu'à 2 min
    après la détection.

    Args:
        detected_utc (datetime): Heure de début de la secousse (UTC).

    Returns:
        tuple[datetime, datetime]: Début et fin de la plage (UTC).
    """
    longest = arrival_window_s(math.pi * EARTH_RADIUS_KM)[1]
    return detected_utc - timedelta(seconds=longest), detected_utc + timedelta(minutes=2)


# =====================================================================
# Détection STA/LTA
# =====================================================================

@dataclass
class Event:
    """
    Secousse détectée localement par le STA/LTA.

    Attributes:
        start_t (float): Instant du début (s), sur l'horloge interne du détecteur.
        start (datetime or None): Heure réelle du début, avec fuseau horaire, ou
            None si elle est inconnue (ancien CSV sans colonne `date_heure`).
        peak (float): Amplitude maximale, en unités du capteur, par rapport à
            la ligne de base.
        ratio_max (float): Rapport STA/LTA maximal atteint.
        duration (float): Durée de la secousse (s), connue à sa fin.
        noise (float): Bruit de fond juste avant la secousse (moyenne
            quadratique du signal sur `lta_s` secondes, en unités du capteur).
            Sert de référence à la magnitude relative.
    """

    start_t: float  # secondes (horloge interne)
    start: Optional[datetime]  # heure réelle avec fuseau, si connue
    peak: float  # amplitude maximale (unités du capteur, par rapport à la ligne de base)
    ratio_max: float
    duration: float = 0.0
    noise: float = 0.0  # bruit de fond avant la secousse (unités du capteur)

    def label(self) -> str:
        """
        Renvoie l'heure de début sous une forme lisible, pour les messages.

        Returns:
            str: Date et heure (ex. `19/11/2026 14:30:05`), ou temps relatif
                (ex. `t = +12.5 s`) si l'heure réelle est inconnue.
        """
        if self.start is not None:
            return self.start.strftime("%d/%m/%Y %H:%M:%S")
        return f"t = +{self.start_t:.1f} s"


class StaLtaDetector:
    """
    Détecteur de secousses STA/LTA récursif.

    Pour chaque mesure, on retire la ligne de base (valeur au repos, moyenne
    sur environ 60 s), puis on calcule l'énergie `x²` du signal. Deux moyennes
    glissantes exponentielles de cette énergie sont suivies :

    - STA (*short term average*) sur `sta_s` secondes : ce qui se passe maintenant ;
    - LTA (*long term average*) sur `lta_s` secondes : le bruit de fond habituel.

    Une secousse commence quand STA/LTA atteint `trigger`, et se termine quand
    le rapport redescend sous `detrigger` (ou au bout de `MAX_EVENT_S`, soit
    10 min). Le rapport compare des énergies, c'est-à-dire des amplitudes au
    carré : le seuil par défaut de 4 correspond à une amplitude 2 fois plus
    grande que le bruit de fond. Le LTA est gelé pendant une secousse, sinon elle s'éteindrait
    d'elle-même, et il vaut au moins `NOISE_FLOOR` pour éviter les fausses
    alertes sur un signal parfaitement plat. Aucune détection n'a lieu pendant
    les `lta_s` premières secondes (préchauffage).

    Args:
        sta_s (float): Durée de la moyenne courte (s).
        lta_s (float): Durée de la moyenne longue (s), et donc du préchauffage.
        trigger (float): Rapport STA/LTA de début de secousse.
        detrigger (float): Rapport STA/LTA de fin de secousse (inférieur à `trigger`).
        on_start (Callable[[Event], None]): Fonction appelée au début de
            chaque secousse.
        on_end (Callable[[Event], None]): Fonction appelée à la fin de chaque
            secousse, quand sa durée et son amplitude maximale sont connues.

    Attributes:
        count (int): Nombre de mesures traitées.
        ratio (float): Dernier rapport STA/LTA calculé.
        event (Event or None): Secousse en cours, ou None.
    """

    def __init__(
        self,
        sta_s: float,
        lta_s: float,
        trigger: float,
        detrigger: float,
        on_start: Callable[[Event], None],
        on_end: Callable[[Event], None],
    ) -> None:
        self.sta_s = sta_s
        self.lta_s = lta_s
        self.trigger = trigger
        self.detrigger = detrigger
        self.on_start = on_start
        self.on_end = on_end

        self.count = 0
        self.ratio = 0.0
        self.event: Optional[Event] = None
        self._last_t: Optional[float] = None
        self._dt: Optional[float] = None  # intervalle moyen entre mesures
        self._elapsed = 0.0
        self._baseline = 0.0
        self._sta = 0.0
        self._lta = 0.0

    @property
    def rate(self) -> float:
        """
        Fréquence moyenne des mesures reçues (mesures par seconde).

        Vaut 0 tant que moins de deux mesures ont été reçues.
        """
        return 1.0 / self._dt if self._dt else 0.0

    @property
    def ready(self) -> bool:
        """
        Indique si le préchauffage est terminé (`lta_s` secondes de mesures reçues).

        Tant qu'il ne l'est pas, le bruit de fond n'est pas connu et aucune
        secousse ne peut être détectée.
        """
        return self._elapsed >= self.lta_s

    @property
    def baseline(self) -> float:
        """
        Ligne de base actuelle : valeur au repos du capteur, en unités du capteur.

        La mesure moins la ligne de base donne le signal utilisé par la détection.
        """
        return self._baseline

    @property
    def noise(self) -> float:
        """
        Bruit de fond actuel : moyenne quadratique du signal sur `lta_s` secondes.

        En unités du capteur. Il est gelé pendant une secousse, comme le LTA.
        """
        return math.sqrt(max(self._lta, NOISE_FLOOR))

    def process(self, value: float, t: float, when: Optional[datetime]) -> None:
        """
        Traite une mesure brute et met à jour la détection.

        L'intervalle entre deux mesures est lissé, ce qui résiste aux paquets
        de mesures arrivant d'un coup par le réseau ; un trou de réception
        compte au plus pour une seconde. Selon le rapport STA/LTA, `on_start`
        ou `on_end` peut être appelée.

        Args:
            value (float): Valeur brute du capteur (de l'ordre de 32 900 au repos).
            t (float): Instant de la mesure (s), sur une horloge croissante
                (`time.monotonic()` en direct, heure du CSV en relecture).
            when (datetime or None): Heure réelle de la mesure, avec fuseau,
                ou None si elle est inconnue.
        """
        self.count += 1
        if self._last_t is None:
            self._last_t = t
            self._baseline = value
            return

        # Intervalle moyen lissé : résiste aux paquets de mesures arrivant d'un coup par le réseau
        dt = min(max(t - self._last_t, 0.0), 1.0)
        self._last_t = t
        self._dt = dt if self._dt is None else self._dt + (dt - self._dt) * 0.02
        step = max(self._dt, 1e-3)
        self._elapsed += step
        warmup = 1.0 / self.count  # au démarrage : moyenne simple, stabilisation rapide

        self._baseline += (value - self._baseline) * max(warmup, 1 - math.exp(-step / BASELINE_SECONDS))
        x = value - self._baseline
        energy = x * x

        self._sta += (energy - self._sta) * (1 - math.exp(-step / self.sta_s))
        if self.event is None:  # bruit de fond gelé pendant une secousse, sinon elle s'éteindrait d'elle-même
            self._lta += (energy - self._lta) * max(warmup, 1 - math.exp(-step / self.lta_s))

        if not self.ready:
            return
        self.ratio = self._sta / max(self._lta, NOISE_FLOOR)

        if self.event is None:
            if self.ratio >= self.trigger:
                self.event = Event(start_t=t, start=when, peak=abs(x), ratio_max=self.ratio, noise=self.noise)
                self.on_start(self.event)
            return

        ev = self.event
        ev.peak = max(ev.peak, abs(x))
        ev.ratio_max = max(ev.ratio_max, self.ratio)
        if self.ratio < self.detrigger or t - ev.start_t > MAX_EVENT_S:
            ev.duration = t - ev.start_t
            self.event = None
            self.on_end(ev)

    def flush(self) -> None:
        """
        Clôture la secousse en cours, s'il y en a une.

        Appelée en fin de fichier ou à l'arrêt du programme : `on_end` reçoit
        la secousse, avec sa durée jusqu'à la dernière mesure.
        """
        if self.event is not None and self._last_t is not None:
            ev, self.event = self.event, None
            ev.duration = self._last_t - ev.start_t
            self.on_end(ev)


# =====================================================================
# Alertes : console, MQTT, fichier CSV
# =====================================================================

class EventLog:
    """
    Journal CSV des secousses et des séismes identifiés.

    Une ligne par événement, avec le séparateur `;` comme les autres CSV du
    projet. Les colonnes sont celles de `HEADER`. La colonne `type` vaut
    `detection` (secousse terminée), `seisme` (séisme identifié) ou `locale`
    (aucun séisme ne correspond).

    Args:
        path (str or None): Chemin du fichier (complété s'il existe déjà), ou
            None pour ne rien enregistrer.
    """

    # Nouvelles colonnes toujours ajoutées à la fin : un journal plus ancien reste lisible.
    HEADER = [
        "type", "debut", "duree_s", "amplitude_max", "rapport_sta_lta_max", "magnitude",
        "type_magnitude", "region", "distance_km", "profondeur_km", "heure_origine_utc", "source",
        "magnitude_relative",
    ]

    def __init__(self, path: Optional[str]) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._header_checked = False

    def _upgrade_old_header(self) -> None:
        """
        Ajoute les colonnes manquantes à un journal créé par une version précédente.

        Le fichier est réécrit avec l'en-tête actuel : les anciennes lignes
        sont conservées, avec les nouvelles colonnes vides. Un fichier dont
        l'en-tête contient des colonnes inconnues n'est pas modifié.

        Raises:
            OSError: Si le fichier ne peut pas être lu ou réécrit.
        """
        with open(self.path, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f, delimiter=";")
            fields = reader.fieldnames or []
            if fields == self.HEADER or not set(fields) <= set(self.HEADER):
                return
            rows = list(reader)
        tmp_path = f"{self.path}.tmp"
        with open(tmp_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self.HEADER, delimiter=";", extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp_path, self.path)
        logger.info("Journal %s mis à jour avec les nouvelles colonnes.", self.path)

    def write(self, row: dict) -> None:
        """
        Ajoute une ligne au journal (thread-safe).

        L'en-tête est écrit si le fichier est nouveau ou vide ; un journal
        créé par une version précédente reçoit d'abord les nouvelles colonnes.
        Les colonnes absentes de `row` restent vides, et les clés qui ne sont
        pas dans `HEADER` sont ignorées. Une erreur d'écriture est journalisée
        sans interrompre la détection.

        Args:
            row (dict): Valeurs de la ligne, indexées par nom de colonne.
        """
        if not self.path:
            return
        with self._lock:
            try:
                if not self._header_checked:
                    self._header_checked = True
                    if os.path.exists(self.path) and os.path.getsize(self.path) > 0:
                        self._upgrade_old_header()
                new_file = not os.path.exists(self.path) or os.path.getsize(self.path) == 0
                with open(self.path, "a", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=self.HEADER, delimiter=";", extrasaction="ignore")
                    if new_file:
                        writer.writeheader()
                    writer.writerow(row)
            except OSError as exc:
                logger.error("Écriture impossible dans %s : %s", self.path, exc)


class Alerter:
    """
    Signale les secousses et les séismes identifiés.

    Chaque signalement est affiché dans la console, publié en JSON sur
    `<topic>/alerte` (champ `type` : `debut`, `detection`, `seisme` ou
    `locale`) et, sauf pour `debut`, ajouté au journal CSV.

    Args:
        client (paho.mqtt.client.Client or None): Client MQTT qui publie les
            alertes, ou None pour ne rien publier (relecture d'un fichier).
        topic_alert (str): Topic des alertes (`<topic>/alerte`).
        log (EventLog): Journal CSV des événements.
        beep (bool): True pour émettre un bip au début de chaque secousse.
        calibration (dict or None, optional): Étalonnage du capteur (voir
            `load_calibration()`). S'il est fourni, la magnitude estimée par le
            capteur est donnée à côté de la magnitude officielle. Par défaut None.
    """

    def __init__(
        self, client, topic_alert: str, log: EventLog, beep: bool, calibration: Optional[dict] = None
    ) -> None:
        self.client = client
        self.topic_alert = topic_alert
        self.log = log
        self.beep = beep
        self.calibration = calibration

    def _publish(self, payload: dict) -> None:
        """
        Publie une alerte JSON sur MQTT (QoS 1).

        Ne fait rien sans client MQTT. Un échec est seulement signalé : une
        alerte ratée ne doit pas arrêter la détection.

        Args:
            payload (dict): Contenu de l'alerte.
        """
        if self.client is None:
            return
        try:
            self.client.publish(self.topic_alert, json.dumps(payload, ensure_ascii=False), qos=1)
        except Exception as exc:  # une alerte MQTT ratée ne doit pas arrêter la détection
            logger.warning("Alerte MQTT non envoyée : %s", exc)

    @staticmethod
    def _iso(ev: Event) -> str:
        """
        Renvoie l'heure de début au format ISO 8601, pour les alertes et le journal.

        Args:
            ev (Event): Secousse concernée.

        Returns:
            str: Heure ISO (ex. `2026-11-19T14:30:05+01:00`), ou temps relatif
                (ex. `+12.5s`) si l'heure réelle est inconnue.
        """
        return ev.start.isoformat(timespec="seconds") if ev.start else f"+{ev.start_t:.1f}s"

    def started(self, ev: Event) -> None:
        """
        Signale le début d'une secousse (alerte `debut`, et bip si demandé).

        Args:
            ev (Event): Secousse qui commence.
        """
        logger.warning("=== SECOUSSE DÉTECTÉE (%s) - rapport STA/LTA %.1f ===", ev.label(), ev.ratio_max)
        self._publish({"type": "debut", "debut": self._iso(ev), "rapport_sta_lta": round(ev.ratio_max, 1)})
        if self.beep:
            _beep()

    def ended(self, ev: Event) -> None:
        """
        Signale la fin d'une secousse (alerte `detection`) et l'ajoute au journal.

        Le message donne sa durée, son amplitude maximale, son rapport STA/LTA
        maximal et sa magnitude relative (voir `relative_magnitude()`).

        Args:
            ev (Event): Secousse terminée.
        """
        rel_mag = relative_magnitude(ev.peak, ev.noise)
        logger.warning(
            "Fin de la secousse du %s : durée %.1f s, amplitude max %.0f, rapport STA/LTA max %.1f, "
            "magnitude relative %.1f (log10 de l'amplitude / bruit de fond, pas une magnitude de Richter)",
            ev.label(), ev.duration, ev.peak, ev.ratio_max, rel_mag,
        )
        summary = {
            "debut": self._iso(ev),
            "duree_s": round(ev.duration, 1),
            "amplitude_max": round(ev.peak),
            "rapport_sta_lta_max": round(ev.ratio_max, 1),
            "magnitude_relative": round(rel_mag, 1),
        }
        self._publish({"type": "detection", **summary})
        self.log.write({"type": "detection", **summary})

    def confirmed(self, ev: Event, match: Match) -> None:
        """
        Signale le séisme identifié pour une secousse (alerte `seisme`) et l'ajoute au journal.

        Le message donne sa magnitude, sa région, sa distance, sa profondeur,
        son heure d'origine et le catalogue source. L'amplitude mesurée est
        aussi enregistrée : c'est elle qui sert à l'étalonnage. Si le capteur
        est étalonné, la magnitude qu'il estime est affichée et publiée
        (champ `magnitude_capteur`) pour la comparer à la magnitude officielle.

        Args:
            ev (Event): Secousse détectée.
            match (Match): Séisme associé et sa distance au capteur.
        """
        q = match.quake
        depth = f"{q.depth_km:.0f} km" if q.depth_km is not None else "?"
        logger.warning(
            "*** SÉISME IDENTIFIÉ pour la secousse du %s : magnitude %.1f %s - %s - à %.0f km - "
            "profondeur %s - heure d'origine %s (source %s) ***",
            ev.label(), q.mag, q.mag_type, q.region, match.dist_km, depth,
            q.time.astimezone().strftime("%H:%M:%S"), q.source,
        )
        info = {
            "debut": self._iso(ev),
            "amplitude_max": round(ev.peak),
            "magnitude": q.mag,
            "type_magnitude": q.mag_type,
            "region": q.region,
            "distance_km": round(match.dist_km),
            "profondeur_km": round(q.depth_km) if q.depth_km is not None else None,
            "heure_origine_utc": q.time.isoformat(timespec="seconds"),
            "source": q.source,
        }
        if self.calibration is not None:
            estimate = sensor_magnitude(
                ev.peak, match.dist_km, self.calibration["constante"], self.calibration["coef_distance"]
            )
            logger.warning(
                "Magnitude estimée par le capteur : %.1f (officielle %.1f, écart %+.1f)",
                estimate, q.mag, estimate - q.mag,
            )
            info["magnitude_capteur"] = round(estimate, 1)  # MQTT seulement : absente des colonnes du CSV
        self._publish({"type": "seisme", **info})
        self.log.write({"type": "seisme", **info})

    def unconfirmed(self, ev: Event) -> None:
        """
        Signale qu'aucun séisme catalogué ne correspond (alerte `locale`) et l'ajoute au journal.

        La secousse vient alors probablement d'une vibration locale : porte,
        passage, travaux, véhicule...

        Args:
            ev (Event): Secousse détectée.
        """
        logger.info(
            "Aucun séisme catalogué ne correspond à la secousse du %s : vibration locale probable "
            "(porte, passage, travaux, véhicule...).", ev.label(),
        )
        self._publish({"type": "locale", "debut": self._iso(ev)})
        self.log.write({"type": "locale", "debut": self._iso(ev)})


def _beep() -> None:
    """
    Émet un bip sans bloquer la détection.

    Sous Windows, bip de 1 200 Hz pendant 0,5 s dans un thread séparé ;
    ailleurs, caractère « cloche » du terminal.
    """
    try:
        import winsound

        threading.Thread(target=winsound.Beep, args=(1200, 500), daemon=True).start()
    except ImportError:
        print("\a", end="", flush=True)


# =====================================================================
# Recherche dans les catalogues
# =====================================================================

class CatalogMatcher:
    """
    Cherche dans les catalogues le séisme correspondant à chaque secousse.

    La position du capteur sert à calculer les distances ; elle n'est jamais
    envoyée sur Internet. Une secousse sans heure réelle (ancien CSV) ne peut
    pas être recherchée.

    Args:
        lat (float): Latitude du capteur (degrés).
        lon (float): Longitude du capteur (degrés).
        alerter (Alerter): Reçoit le résultat de la recherche.
        stop_event (threading.Event): Interrompt les recherches différées à
            l'arrêt du programme.
    """

    def __init__(self, lat: float, lon: float, alerter: Alerter, stop_event: threading.Event) -> None:
        self.lat = lat
        self.lon = lon
        self.alerter = alerter
        self.stop_event = stop_event

    def _attempt(self, ev: Event) -> Optional[Match]:
        """
        Fait une recherche dans les catalogues pour une secousse.

        Args:
            ev (Event): Secousse dont l'heure réelle (`ev.start`) est connue.

        Returns:
            Match or None: Le séisme correspondant, ou None.

        Raises:
            ConnectionError: Si aucun catalogue n'est joignable.
        """
        detected = ev.start.astimezone(timezone.utc)
        start, end = search_window(detected)
        return find_matching_quake(fetch_quakes(start, end), detected, self.lat, self.lon)

    def search_now(self, ev: Event) -> None:
        """
        Recherche immédiate, pour la relecture d'un enregistrement passé.

        Si aucun séisme ne correspond, la secousse est déclarée locale, sauf
        si elle date de moins de `CATALOG_LAG_WARNING_S` (30 min) : les
        catalogues ne l'ont peut-être pas encore publiée. Un catalogue
        injoignable est signalé sans arrêter la relecture.

        Args:
            ev (Event): Secousse terminée.
        """
        if ev.start is None:
            return
        age = (datetime.now(timezone.utc) - ev.start).total_seconds()
        try:
            match = self._attempt(ev)
        except ConnectionError as exc:
            logger.error("Recherche du séisme impossible : %s", exc)
            return
        if match:
            self.alerter.confirmed(ev, match)
        elif age < CATALOG_LAG_WARNING_S:
            logger.info("Secousse du %s trop récente : les catalogues ne l'ont peut-être pas encore publiée.", ev.label())
        else:
            self.alerter.unconfirmed(ev)

    def search_later(self, ev: Event) -> None:
        """
        Recherche différée, pour l'écoute en direct (ne bloque pas).

        Les catalogues mettent quelques minutes à publier un séisme. La
        recherche se fait donc dans un thread séparé, 1, 3, 7, 15 et 30 min
        après la fin de la secousse (`CATALOG_RETRY_DELAYS_S`), jusqu'à trouver
        un séisme correspondant. Après le dernier essai, la secousse est
        déclarée locale.

        Args:
            ev (Event): Secousse terminée.
        """
        if ev.start is None:
            return
        threading.Thread(target=self._search_loop, args=(ev,), name="Catalogue", daemon=True).start()

    def _search_loop(self, ev: Event) -> None:
        """
        Corps du thread lancé par `search_later()`.

        Args:
            ev (Event): Secousse terminée.
        """
        begin = time.monotonic()
        for delay in CATALOG_RETRY_DELAYS_S:
            if self.stop_event.wait(max(0.0, delay - (time.monotonic() - begin))):
                return
            try:
                match = self._attempt(ev)
            except ConnectionError as exc:
                logger.warning("Catalogues injoignables (%s), nouvel essai plus tard.", exc)
                continue
            if match:
                self.alerter.confirmed(ev, match)
                return
            logger.debug("Pas encore de séisme correspondant pour la secousse du %s.", ev.label())
        self.alerter.unconfirmed(ev)


# =====================================================================
# Sources de mesures : MQTT (direct) ou fichier CSV (relecture)
# =====================================================================

def create_mqtt_client(args, on_value: Callable[[float], None]):
    """
    Crée le client MQTT qui écoute les mesures de la passerelle.

    Le client s'abonne à `<topic>/out/` à chaque connexion. Chaque message
    numérique et fini est transmis à `on_value`, les autres sont ignorés.
    Compatible paho-mqtt 1.x et 2.x. paho n'est importé qu'ici : la relecture
    d'un fichier fonctionne donc sans lui.

    Args:
        args (argparse.Namespace): Options du programme (`host`, `transport`,
            `topic`, `username`, `password`).
        on_value (Callable[[float], None]): Fonction appelée pour chaque mesure.

    Returns:
        paho.mqtt.client.Client: Client configuré, pas encore connecté.
    """
    import paho.mqtt.client as mqtt

    base = args.topic.rstrip("/")
    topic_out = f"{base}/out/"
    kwargs = {"client_id": f"sismo-detect-{secrets.token_hex(4)}", "clean_session": True,
              "protocol": mqtt.MQTTv311, "transport": args.transport}
    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, **kwargs)
    else:
        client = mqtt.Client(**kwargs)
    if args.username:
        client.username_pw_set(args.username, args.password)
    client.tls_set(ca_certs=CA_CERTS, tls_version=ssl.PROTOCOL_TLS_CLIENT)
    client.reconnect_delay_set(min_delay=1, max_delay=120)

    def on_connect(c, userdata, flags, rc):
        if rc == 0:
            c.subscribe(topic_out)
            logger.info("Connecté à %s, écoute des mesures sur %s", args.host, topic_out)
        else:
            logger.error("Échec de connexion MQTT (code=%s)", rc)

    def on_disconnect(c, userdata, rc):
        if rc != 0:
            logger.warning("Déconnexion MQTT inattendue (code=%s). Reconnexion automatique...", rc)

    def on_message(c, userdata, msg):
        try:
            value = float(msg.payload.decode("utf-8", errors="replace").strip())
        except ValueError:
            return
        if math.isfinite(value):
            on_value(value)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    return client


def replay_file(path: str, rate: float, detector: StaLtaDetector) -> bool:
    """
    Relit un CSV de mesures enregistré et le transmet au détecteur.

    Chaque ligne est passée à `detector.process()` avec son heure réelle
    (colonne `date_heure`) si elle existe, sinon avec un temps relatif calculé
    à partir de `rate`. Les lignes illisibles sont ignorées. Une secousse
    encore en cours à la fin du fichier est clôturée.

    Args:
        path (str): Chemin du CSV (séparateur `;`, colonne `Amplitude` obligatoire).
        rate (float): Mesures par seconde supposées quand la colonne
            `date_heure` est absente (anciens CSV).
        detector (StaLtaDetector): Détecteur qui reçoit les mesures.

    Returns:
        bool: True si les heures réelles étaient disponibles (la magnitude
            peut alors être cherchée dans les catalogues), False sinon.

    Raises:
        ValueError: Si la colonne `Amplitude` est absente du fichier.
        OSError: Si le fichier ne peut pas être ouvert.
    """
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        fields = reader.fieldnames or []
        if "Amplitude" not in fields:
            raise ValueError(f"colonne 'Amplitude' absente de {path} (colonnes : {fields})")
        has_time = "date_heure" in fields
        if not has_time:
            logger.warning("Pas de colonne date_heure : %.0f mesures/s supposées (--rate), heures relatives.", rate)
        for i, row in enumerate(reader):
            try:
                value = float(row["Amplitude"])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(value):
                continue
            if has_time:
                try:
                    when = datetime.fromisoformat(row["date_heure"]).astimezone()
                except (TypeError, ValueError):
                    continue
                detector.process(value, when.timestamp(), when)
            else:
                detector.process(value, i / rate, None)
    detector.flush()
    return has_time


# =====================================================================
# Programme principal
# =====================================================================

def parse_args() -> argparse.Namespace:
    """
    Lit et vérifie les options de la ligne de commande.

    Returns:
        argparse.Namespace: Options lues (détection, catalogues, journal et MQTT).

    Raises:
        SystemExit: Si `--lat` est donné sans `--lon` (ou l'inverse), ou si
            `--detrigger` n'est pas inférieur à `--trigger` (argparse affiche
            alors le message d'erreur).
    """
    parser = argparse.ArgumentParser(
        description="Détecte les tremblements de terre et donne leur magnitude officielle (EMSC/USGS)."
    )
    parser.add_argument("--lat", type=float, help="Latitude du capteur (ex: 48.85), nécessaire pour la magnitude")
    parser.add_argument("--lon", type=float, help="Longitude du capteur (ex: 2.35), nécessaire pour la magnitude")
    parser.add_argument("--file", help="Relit un CSV enregistré au lieu d'écouter MQTT")
    parser.add_argument("--rate", type=float, default=DEFAULT_RATE,
                        help="Mesures/s pour un CSV sans colonne date_heure (défaut: 20)")
    parser.add_argument("--sta", type=float, default=DEFAULT_STA_S, help="Durée de la moyenne courte en s (défaut: 1)")
    parser.add_argument("--lta", type=float, default=DEFAULT_LTA_S, help="Durée du bruit de fond en s (défaut: 30)")
    parser.add_argument("--trigger", type=float, default=DEFAULT_TRIGGER,
                        help="Rapport STA/LTA de début de secousse (défaut: 4 ; plus haut = moins sensible)")
    parser.add_argument("--detrigger", type=float, default=DEFAULT_DETRIGGER,
                        help="Rapport STA/LTA de fin de secousse (défaut: 1.5)")
    parser.add_argument("--events-csv", default=DEFAULT_EVENTS_CSV, help="Journal des secousses (défaut: evenements.csv)")
    parser.add_argument("--no-events-csv", action="store_true", help="N'enregistre pas le journal des secousses")
    parser.add_argument("--no-catalog", action="store_true", help="Ne cherche pas la magnitude dans les catalogues")
    parser.add_argument("--etalonnage", default=DEFAULT_CALIBRATION_FILE,
                        help="Étalonnage du capteur créé par sismo_etalonnage.py (défaut: etalonnage.json)")
    parser.add_argument("--beep", action="store_true", help="Émet un bip à chaque secousse détectée")
    parser.add_argument("--host", default=DEFAULT_MQTT_HOST, help="Adresse du broker MQTT")
    parser.add_argument("--mqtt-port", type=int, default=DEFAULT_MQTT_PORT, help="Port du broker MQTT")
    parser.add_argument("--transport", choices=["websockets", "tcp"], default=DEFAULT_MQTT_TRANSPORT)
    parser.add_argument("--topic", default=DEFAULT_MQTT_TOPIC, help="Topic MQTT racine (comme la passerelle)")
    parser.add_argument("--username", default=DEFAULT_MQTT_USERNAME, help="Identifiant MQTT")
    parser.add_argument("--password", default=DEFAULT_MQTT_PASSWORD, help="Mot de passe MQTT")
    parser.add_argument("--debug", action="store_true", help="Active les logs détaillés (DEBUG)")
    args = parser.parse_args()
    if (args.lat is None) != (args.lon is None):
        parser.error("--lat et --lon doivent être donnés ensemble")
    if args.detrigger >= args.trigger:
        parser.error("--detrigger doit être inférieur à --trigger")
    return args


def main() -> None:
    """
    Point d'entrée : relit un fichier (`--file`) ou écoute MQTT en direct.

    En direct, un message d'état est affiché chaque minute, et un
    avertissement si aucune mesure n'arrive pendant `SILENCE_WARNING_S`
    (30 s). Ctrl+C ou SIGTERM arrête l'écoute et clôture la secousse en cours,
    s'il y en a une.

    Raises:
        SystemExit: Avec le code 1 si le fichier à relire est illisible.
    """
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stop_event = threading.Event()
    live = args.file is None
    alerter = Alerter(
        None, f"{args.topic.rstrip('/')}/alerte",
        EventLog(None if args.no_events_csv else args.events_csv), args.beep,
        load_calibration(args.etalonnage),
    )

    matcher: Optional[CatalogMatcher] = None
    if args.no_catalog:
        logger.info("Recherche de magnitude désactivée (--no-catalog).")
    elif args.lat is None:
        logger.warning("Position du capteur inconnue : ajoutez --lat et --lon pour obtenir la magnitude officielle.")
    else:
        matcher = CatalogMatcher(args.lat, args.lon, alerter, stop_event)

    def on_end(ev: Event) -> None:
        alerter.ended(ev)
        if matcher is not None:
            if live:
                matcher.search_later(ev)
            else:
                matcher.search_now(ev)

    detector = StaLtaDetector(args.sta, args.lta, args.trigger, args.detrigger, alerter.started, on_end)

    # --- Relecture d'un fichier ---
    if not live:
        try:
            has_time = replay_file(args.file, args.rate, detector)
        except (OSError, ValueError) as exc:
            logger.error("Lecture de %s impossible : %s", args.file, exc)
            raise SystemExit(1)
        if matcher is not None and not has_time:
            logger.warning("Fichier sans heures réelles : impossible de retrouver la magnitude dans les catalogues.")
        logger.info("Relecture terminée : %d mesures analysées.", detector.count)
        return

    # --- Écoute en direct ---
    signal.signal(signal.SIGINT, lambda *_: stop_event.set())
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, lambda *_: stop_event.set())

    client = create_mqtt_client(
        args, lambda value: detector.process(value, time.monotonic(), datetime.now().astimezone())
    )
    alerter.client = client

    logger.info("Préchauffage : %.0f s de mesures nécessaires pour connaître le bruit de fond.", args.lta)
    client.connect_async(args.host, args.mqtt_port, keepalive=60)
    client.loop_start()

    last_count, last_status, last_data = 0, time.monotonic(), time.monotonic()
    warned_silence = False
    while not stop_event.wait(1.0):
        now = time.monotonic()
        if detector.count != last_count:
            last_count, last_data, warned_silence = detector.count, now, False
        elif now - last_data > SILENCE_WARNING_S and not warned_silence:
            logger.warning("Aucune mesure reçue depuis %.0f s : la passerelle est-elle lancée ?", SILENCE_WARNING_S)
            warned_silence = True
        if now - last_status >= 60:
            last_status = now
            state = "prêt" if detector.ready else "préchauffage"
            logger.info("En écoute (%s) : %d mesures reçues, %.1f mesures/s, rapport STA/LTA actuel %.2f",
                        state, detector.count, detector.rate, detector.ratio)

    logger.info("Arrêt du détecteur...")
    client.disconnect()
    client.loop_stop()  # plus aucune mesure n'arrive : on peut clôturer sans conflit
    detector.flush()


if __name__ == "__main__":
    main()
