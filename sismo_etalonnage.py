"""
Étalonnage du sismographe à partir des séismes identifiés par le détecteur.

Le capteur donne des amplitudes en unités brutes, sans lien connu avec le
mouvement réel du sol. Pour qu'il puisse estimer lui-même une magnitude, on
compare ses mesures aux magnitudes officielles des séismes déjà identifiés par
`sismo_detecteur.py` (lignes `seisme` de `evenements.csv`).

On utilise la formule de la magnitude des ondes de surface (Ms), dans laquelle
une constante C remplace l'étalonnage inconnu du capteur :

`M = log10(A) + b × log10(Δ) + C`

avec A l'amplitude mesurée, Δ la distance en degrés et b = 1,66. Pour chaque
séisme, `C = M_officielle - log10(A) - b × log10(Δ)` ; l'étalonnage retenu est
la moyenne. La précision est mesurée par validation croisée : chaque séisme est
estimé avec un étalonnage calculé sans lui.

Le résultat est écrit dans `etalonnage.json`, que le détecteur charge au
démarrage pour afficher la magnitude estimée par le capteur.

Exemples d'utilisation :

```bash
python sismo_etalonnage.py                     # étalonne à partir de evenements.csv
python sismo_etalonnage.py --ajuster-distance  # ajuste aussi b (6 séismes au moins)
python sismo_etalonnage.py --demo              # démonstration sur des données simulées
```
"""

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime
import json
import math
import random
import sys
from typing import List, Optional, Tuple

from sismo_detecteur import (
    DEFAULT_CALIBRATION_FILE,
    DEFAULT_EVENTS_CSV,
    KM_PER_DEGREE,
    MS_DISTANCE_COEF,
    sensor_magnitude,
)

MIN_RELIABLE_QUAKES = 5  # en dessous, l'étalonnage est calculé mais signalé comme peu fiable
MIN_QUAKES_FIT_DISTANCE = 6  # nombre minimal de séismes pour ajuster aussi le coefficient b
DEMO_CONSTANT = 0.35  # constante « cachée » utilisée pour simuler les séismes en mode --demo


@dataclass
class CalibrationPoint:
    """
    Séisme identifié, utilisable pour l'étalonnage.

    Attributes:
        debut (str): Heure de début de la secousse détectée (ISO 8601).
        region (str): Région du séisme.
        magnitude (float): Magnitude officielle (catalogue EMSC ou USGS).
        amplitude (float): Amplitude maximale mesurée par le capteur (unités brutes).
        dist_km (float): Distance entre l'épicentre et le capteur (km).
    """

    debut: str
    region: str
    magnitude: float
    amplitude: float
    dist_km: float

    @property
    def log_distance(self) -> float:
        """log10 de la distance en degrés."""
        return math.log10(self.dist_km / KM_PER_DEGREE)

    @property
    def reduced_magnitude(self) -> float:
        """Magnitude officielle moins log10(A) : la partie que doivent expliquer b et C."""
        return self.magnitude - math.log10(self.amplitude)


def read_calibration_points(path: str) -> Tuple[List[CalibrationPoint], int]:
    """
    Lit les séismes identifiés dans le journal du détecteur.

    L'amplitude est prise sur la ligne `seisme` elle-même ; pour les journaux
    plus anciens, où elle n'y figurait pas, elle est reprise de la ligne
    `detection` de la même secousse. Les doublons (deux détecteurs lancés en
    même temps) ne sont comptés qu'une fois.

    Args:
        path (str): Chemin du journal (`evenements.csv`).

    Returns:
        tuple[list[CalibrationPoint], int]: Séismes utilisables, et nombre de
            lignes `seisme` ignorées car incomplètes ou invalides.

    Raises:
        OSError: Si le fichier ne peut pas être ouvert.
    """
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter=";"))

    peaks = {r["debut"]: r["amplitude_max"] for r in rows if r.get("type") == "detection" and r.get("amplitude_max")}
    points: List[CalibrationPoint] = []
    seen = set()
    skipped = 0
    for row in rows:
        if row.get("type") != "seisme":
            continue
        key = (row.get("debut"), row.get("heure_origine_utc"))
        if key in seen:
            continue
        seen.add(key)
        try:
            point = CalibrationPoint(
                debut=row["debut"],
                region=row.get("region") or "",
                magnitude=float(row["magnitude"]),
                amplitude=float(row.get("amplitude_max") or peaks[row["debut"]]),
                dist_km=float(row["distance_km"]),
            )
        except (KeyError, TypeError, ValueError):
            skipped += 1
            continue
        if point.amplitude < 1 or point.dist_km <= 0:
            skipped += 1
            continue
        points.append(point)
    return points, skipped


def fit_calibration(points: List[CalibrationPoint], fit_distance: bool = False) -> Tuple[float, float]:
    """
    Calcule l'étalonnage (C et b) à partir de séismes identifiés.

    Avec b fixé à 1,66 (formule officielle), C est la moyenne des valeurs
    `M - log10(A) - b × log10(Δ)` de chaque séisme. Avec `fit_distance=True`,
    b et C sont ajustés ensemble par régression linéaire (moindres carrés) de
    `M - log10(A)` en fonction de `log10(Δ)`, ce qui corrige la formule pour les
    distances où elle s'applique mal (séismes à moins de 2 000 km).

    Args:
        points (list[CalibrationPoint]): Séismes identifiés (au moins un, ou
            au moins deux à des distances différentes si `fit_distance`).
        fit_distance (bool, optional): True pour ajuster aussi b. Par défaut False.

    Returns:
        tuple[float, float]: Constante C et coefficient de distance b.

    Raises:
        ValueError: Si la liste est vide, ou si les distances sont trop
            proches pour ajuster b.
    """
    if not points:
        raise ValueError("aucun séisme pour l'étalonnage")
    if not fit_distance:
        b = MS_DISTANCE_COEF
        c = sum(p.reduced_magnitude - b * p.log_distance for p in points) / len(points)
        return c, b

    xs = [p.log_distance for p in points]
    ys = [p.reduced_magnitude for p in points]
    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx < 1e-6:
        raise ValueError("distances trop proches pour ajuster le coefficient de distance")
    b = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / sxx
    return mean_y - b * mean_x, b


def cross_validate(points: List[CalibrationPoint], fit_distance: bool = False) -> Optional[List[float]]:
    """
    Mesure la précision de l'étalonnage par validation croisée (« leave-one-out »).

    Chaque séisme est estimé avec un étalonnage calculé sur tous les autres :
    on obtient ainsi l'erreur à laquelle s'attendre sur un nouveau séisme, et
    non l'erreur sur les séismes qui ont servi au calcul (forcément plus faible).

    Args:
        points (list[CalibrationPoint]): Séismes identifiés.
        fit_distance (bool, optional): True si b est aussi ajusté. Par défaut False.

    Returns:
        list[float] or None: Pour chaque séisme, écart entre la magnitude
            estimée et la magnitude officielle ; None s'il n'y a pas assez de
            séismes (2 au minimum, 3 si b est ajusté).
    """
    if len(points) < (3 if fit_distance else 2):
        return None
    errors = []
    for i, point in enumerate(points):
        try:
            c, b = fit_calibration(points[:i] + points[i + 1:], fit_distance)
        except ValueError:
            return None
        errors.append(sensor_magnitude(point.amplitude, point.dist_km, c, b) - point.magnitude)
    return errors


def demo_points(count: int = 8, seed: int = 1) -> List[CalibrationPoint]:
    """
    Simule des séismes enregistrés, pour montrer la méthode sans données réelles.

    Les amplitudes sont calculées avec la constante `DEMO_CONSTANT` (0,35),
    plus un bruit aléatoire de ±0,3 en magnitude, comme le ferait un vrai
    capteur. L'étalonnage doit retrouver une constante proche de 0,35.

    Args:
        count (int, optional): Nombre de séismes simulés. Par défaut 8.
        seed (int, optional): Graine du hasard (même graine = mêmes séismes).
            Par défaut 1.

    Returns:
        list[CalibrationPoint]: Séismes simulés.
    """
    rng = random.Random(seed)
    points = []
    for i in range(count):
        dist_km = rng.uniform(2500, 15000)
        magnitude = round(rng.uniform(5.6, 7.2), 1)
        log_amplitude = (
            magnitude - MS_DISTANCE_COEF * math.log10(dist_km / KM_PER_DEGREE) - DEMO_CONSTANT + rng.gauss(0, 0.3)
        )
        points.append(CalibrationPoint(
            debut=f"simulé n°{i + 1}",
            region="séisme simulé",
            magnitude=magnitude,
            amplitude=round(10 ** log_amplitude),
            dist_km=round(dist_km),
        ))
    return points


def print_report(points: List[CalibrationPoint], c: float, b: float, errors: Optional[List[float]]) -> None:
    """
    Affiche le tableau des séismes et le résultat de l'étalonnage.

    Args:
        points (list[CalibrationPoint]): Séismes utilisés.
        c (float): Constante C retenue.
        b (float): Coefficient de distance b retenu.
        errors (list[float] or None): Écarts de la validation croisée, s'ils
            ont pu être calculés.
    """
    print(f"{'Secousse':<20} {'Région':<28} {'M off.':>6} {'Ampl.':>7} {'Dist. km':>8} {'M capteur':>9} {'Écart':>6}")
    for i, p in enumerate(points):
        estimate = sensor_magnitude(p.amplitude, p.dist_km, c, b)
        gap = f"{errors[i]:+.1f}" if errors else ""
        print(f"{p.debut[:19]:<20} {p.region[:28]:<28} {p.magnitude:>6.1f} {p.amplitude:>7.0f} "
              f"{p.dist_km:>8.0f} {estimate:>9.1f} {gap:>6}")
    print()
    print(f"Étalonnage : M = log10(A) + {b:.2f} × log10(Δ en degrés) + {c:.2f}")
    if errors:
        rms = math.sqrt(sum(e * e for e in errors) / len(errors))
        print(f"Précision attendue sur un nouveau séisme : ±{rms:.1f} en magnitude (validation croisée)")
    if len(points) < MIN_RELIABLE_QUAKES:
        print(f"Attention : seulement {len(points)} séisme(s). L'étalonnage sera fiable à partir "
              f"de {MIN_RELIABLE_QUAKES} séismes environ.")
    print("La colonne « Écart » compare chaque séisme à un étalonnage calculé sans lui.")


def parse_args() -> argparse.Namespace:
    """
    Lit les options de la ligne de commande.

    Returns:
        argparse.Namespace: Options lues : `events_csv`, `sortie`,
            `ajuster_distance` et `demo`.
    """
    parser = argparse.ArgumentParser(
        description="Étalonne le sismographe à partir des séismes identifiés par sismo_detecteur.py."
    )
    parser.add_argument("--events-csv", default=DEFAULT_EVENTS_CSV,
                        help="Journal du détecteur (défaut: evenements.csv)")
    parser.add_argument("--sortie", default=DEFAULT_CALIBRATION_FILE,
                        help="Fichier d'étalonnage à écrire (défaut: etalonnage.json)")
    parser.add_argument("--ajuster-distance", action="store_true",
                        help=f"Ajuste aussi le coefficient de distance (au moins {MIN_QUAKES_FIT_DISTANCE} séismes)")
    parser.add_argument("--demo", action="store_true",
                        help="Démonstration sur des séismes simulés (n'écrit aucun fichier)")
    return parser.parse_args()


def main() -> int:
    """
    Point d'entrée : lit les séismes, calcule l'étalonnage, l'affiche et l'enregistre.

    En mode `--demo`, les séismes sont simulés et aucun fichier n'est écrit.

    Returns:
        int: Code de sortie : 0 si l'étalonnage a été calculé, 1 sinon.
    """
    args = parse_args()

    if args.demo:
        print(f"*** DÉMONSTRATION : séismes SIMULÉS, constante cachée C = {DEMO_CONSTANT} ***\n")
        points, skipped = demo_points(), 0
    else:
        try:
            points, skipped = read_calibration_points(args.events_csv)
        except OSError as exc:
            print(f"Lecture de {args.events_csv} impossible : {exc}")
            return 1
        if skipped:
            print(f"{skipped} ligne(s) « seisme » ignorée(s) (amplitude ou distance manquante).")

    if not points:
        print(f"Aucun séisme identifié dans {args.events_csv} : rien à étalonner pour l'instant.")
        print("Laissez tourner la passerelle et le détecteur (avec --lat et --lon) jusqu'à ce qu'il identifie")
        print("des séismes, puis relancez ce script. Pour voir la méthode : python sismo_etalonnage.py --demo")
        return 1

    fit_distance = args.ajuster_distance
    if fit_distance and len(points) < MIN_QUAKES_FIT_DISTANCE:
        print(f"Seulement {len(points)} séisme(s) : le coefficient de distance reste fixé à {MS_DISTANCE_COEF} "
              f"(il en faut {MIN_QUAKES_FIT_DISTANCE} pour l'ajuster).")
        fit_distance = False
    try:
        c, b = fit_calibration(points, fit_distance)
    except ValueError as exc:
        print(f"Ajustement du coefficient de distance impossible ({exc}) : il reste fixé à {MS_DISTANCE_COEF}.")
        fit_distance = False
        c, b = fit_calibration(points)
    errors = cross_validate(points, fit_distance)

    print_report(points, c, b, errors)

    if args.demo:
        verdict = "proche de" if abs(c - DEMO_CONSTANT) <= 0.2 else "éloignée de"
        print(f"\nLa constante retrouvée ({c:.2f}) est {verdict} la constante cachée ({DEMO_CONSTANT}).")
        return 0

    result = {
        "constante": round(c, 3),
        "coef_distance": round(b, 3),
        "nb_seismes": len(points),
        "erreur_rms": round(math.sqrt(sum(e * e for e in errors) / len(errors)), 2) if errors else None,
        "date": datetime.now().isoformat(timespec="seconds"),
        "source": args.events_csv,
    }
    try:
        with open(args.sortie, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    except OSError as exc:
        print(f"Écriture de {args.sortie} impossible : {exc}")
        return 1
    print(f"\nÉtalonnage enregistré dans {args.sortie}. Relancez le détecteur pour qu'il l'utilise.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
