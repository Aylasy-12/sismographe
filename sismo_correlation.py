"""
Met en correspondance un enregistrement du capteur avec les séismes du monde entier.

Pour la période d'un fichier `donnees_*.csv`, le script :

1. rejoue la détection STA/LTA sur les mesures (mêmes réglages que le détecteur) ;
2. demande aux catalogues EMSC / USGS tous les séismes dont les ondes ont pu
   arriver au capteur pendant l'enregistrement ;
3. calcule pour chacun l'heure d'arrivée des ondes P au capteur et s'il était
   assez fort pour être vu à cette distance ;
4. regarde ce que le capteur a enregistré à ce moment-là, et quelles secousses
   détectées un séisme explique.

Il affiche un bilan et trace une figure (signal + séismes du catalogue) dans
`docs/images/correlation_<date>_clair.png` et `..._sombre.png`.

Usage:
    python sismo_correlation.py                          # dernier enregistrement, capteur à Nice
    python sismo_correlation.py --file donnees_2026-12-03_11h03m03.csv
    python sismo_correlation.py --lat 43.70 --lon 7.27 --no-figure
"""

import argparse
import csv
import glob
import math
import os
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional, Tuple

import sismo_detecteur as det

ICI = Path(__file__).parent
NICE = (43.70, 7.27)


@dataclass
class Enregistrement:
    """
    Mesures d'un fichier CSV, avec le résultat de la détection STA/LTA.

    Attributes:
        heures (list[datetime]): Heure de chaque mesure (UTC, avec fuseau).
        signal (list[float]): Mesure moins la ligne de base (unités du capteur).
        rapport (list[float]): Rapport STA/LTA après chaque mesure (0 pendant le préchauffage).
        secousses (list[det.Event]): Secousses détectées.
    """

    heures: List[datetime]
    signal: List[float]
    rapport: List[float]
    secousses: List[det.Event]


@dataclass
class Passage:
    """
    Séisme du catalogue dont les ondes ont pu arriver pendant l'enregistrement.

    Attributes:
        seisme (det.Quake): Séisme du catalogue.
        distance_km (float): Distance entre l'épicentre et le capteur (km).
        arrivee_p (datetime): Arrivée estimée des ondes P au capteur (UTC).
        fenetre (tuple[datetime, datetime]): Période où une secousse peut lui
            être attribuée (voir `det.arrival_window_s()`).
        marge (float): Magnitude moins la magnitude minimale visible à cette
            distance. Positive : assez fort pour être vu.
        rapport_max (float or None): Rapport STA/LTA maximal enregistré dans
            les 5 minutes suivant l'arrivée des ondes P, ou None si cette
            période n'a pas été enregistrée.
        secousse (det.Event or None): Secousse détectée pendant sa fenêtre.
    """

    seisme: det.Quake
    distance_km: float
    arrivee_p: datetime
    fenetre: Tuple[datetime, datetime]
    marge: float
    rapport_max: Optional[float] = None
    secousse: Optional[det.Event] = None

    @property
    def visible(self) -> bool:
        """Indique si le séisme était assez fort pour être vu par le capteur."""
        return self.marge >= 0


def dernier_enregistrement() -> str:
    """
    Renvoie le fichier `donnees_*.csv` le plus récent du dossier du projet.

    Raises:
        FileNotFoundError: S'il n'y a aucun enregistrement.
    """
    fichiers = sorted(glob.glob(str(ICI / "donnees_*.csv")), key=os.path.getmtime)
    if not fichiers:
        raise FileNotFoundError("aucun fichier donnees_*.csv dans le dossier")
    return fichiers[-1]


def lire_enregistrement(chemin: str) -> Enregistrement:
    """
    Lit un CSV de la passerelle et rejoue la détection STA/LTA dessus.

    Les heures du fichier sont en heure locale du PC ; elles sont converties
    en UTC, comme celles des catalogues.

    Args:
        chemin (str): Fichier CSV (`temps;Amplitude;date_heure`).

    Returns:
        Enregistrement: Mesures, signal sans ligne de base, rapport STA/LTA et secousses.
    """
    secousses: List[det.Event] = []
    detecteur = det.StaLtaDetector(det.DEFAULT_STA_S, det.DEFAULT_LTA_S, det.DEFAULT_TRIGGER,
                                   det.DEFAULT_DETRIGGER, on_start=lambda ev: None, on_end=secousses.append)
    heures, signal, rapport = [], [], []
    with open(chemin, encoding="utf-8") as f:
        for ligne in csv.DictReader(f, delimiter=";"):
            try:
                valeur = float(ligne["Amplitude"])
                locale = datetime.strptime(ligne["date_heure"], "%Y-%m-%d %H:%M:%S.%f")
            except (KeyError, TypeError, ValueError):
                continue  # ligne coupée ou incomplète
            heure = locale.astimezone(timezone.utc)
            detecteur.process(valeur, heure.timestamp(), heure)
            heures.append(heure)
            signal.append(valeur - detecteur.baseline)
            rapport.append(detecteur.ratio if detecteur.ready else 0.0)
    detecteur.flush()
    return Enregistrement(heures, signal, rapport, secousses)


def passages(enr: Enregistrement, lat: float, lon: float) -> List[Passage]:
    """
    Liste les séismes du catalogue dont les ondes ont pu atteindre le capteur pendant l'enregistrement.

    Args:
        enr (Enregistrement): Enregistrement analysé.
        lat (float): Latitude du capteur (degrés).
        lon (float): Longitude du capteur (degrés).

    Returns:
        list[Passage]: Séismes concernés, du plus visible au moins visible.

    Raises:
        ConnectionError: Si aucun catalogue n'a répondu.
    """
    debut, fin = enr.heures[0], enr.heures[-1]
    plus_long = det.arrival_window_s(math.pi * det.EARTH_RADIUS_KM)[1]
    seismes = det.fetch_quakes(debut - timedelta(seconds=plus_long), fin)
    resultat = []
    for q in seismes:
        dist = det.distance_km(lat, lon, q.lat, q.lon)
        bas, haut = det.arrival_window_s(dist)
        fenetre = (q.time + timedelta(seconds=bas), q.time + timedelta(seconds=haut))
        if fenetre[1] < debut or fenetre[0] > fin:
            continue
        p = Passage(q, dist, q.time + timedelta(seconds=det.p_travel_time_s(dist)), fenetre,
                    q.mag - det.min_detectable_magnitude(dist))
        # Ce que le capteur a enregistré dans les 5 min suivant l'arrivée des ondes P
        i = bisect_left(enr.heures, p.arrivee_p)
        j = bisect_right(enr.heures, p.arrivee_p + timedelta(minutes=5))
        if i < j:
            p.rapport_max = max(enr.rapport[i:j])
        p.secousse = next((ev for ev in enr.secousses if fenetre[0] <= ev.start <= fenetre[1]), None)
        resultat.append(p)
    resultat.sort(key=lambda p: -p.marge)
    return resultat


def heure_locale(h: datetime) -> str:
    """Formate une heure UTC en heure locale du PC (HH:MM:SS)."""
    return h.astimezone().strftime("%H:%M:%S")


def bilan(enr: Enregistrement, liste: List[Passage], lat: float, lon: float) -> None:
    """
    Affiche le bilan de la mise en correspondance dans la console.

    Args:
        enr (Enregistrement): Enregistrement analysé.
        liste (list[Passage]): Séismes concernés (voir `passages()`).
        lat (float): Latitude du capteur (degrés).
        lon (float): Longitude du capteur (degrés).
    """
    debut, fin = enr.heures[0], enr.heures[-1]
    duree = (fin - debut).total_seconds() / 60
    visibles = [p for p in liste if p.visible]
    print(f"\nEnregistrement : {heure_locale(debut)} → {heure_locale(fin)} ({duree:.0f} min, "
          f"{len(enr.heures)} mesures)")
    print(f"Secousses détectées par le capteur : {len(enr.secousses)}")
    print(f"Séismes du monde dont les ondes ont pu arriver pendant l'enregistrement : {len(liste)}")
    print(f"  dont assez forts pour être vus à cette distance : {len(visibles)}\n")

    print("Les séismes les plus proches d'être visibles :")
    print(f"  {'arrivée P':>9}  {'mag':>4}  {'seuil':>5}  {'distance':>9}  {'STA/LTA':>7}  région")
    for p in liste[:10]:
        seuil = p.seisme.mag - p.marge
        rapport = "-" if p.rapport_max is None else f"{p.rapport_max:.1f}"
        marque = "  <- assez fort" if p.visible else ""
        print(f"  {heure_locale(p.arrivee_p):>9}  {p.seisme.mag:4.1f}  {seuil:5.1f}  {p.distance_km:7.0f} km"
              f"  {rapport:>7}  {p.seisme.region}{marque}")

    print("\nSecousses détectées :")
    seismes = [p.seisme for p in liste]
    expliquees = 0
    for ev in enr.secousses:
        match = det.find_matching_quake(seismes, ev.start, lat, lon)
        if match:
            expliquees += 1
            verdict = (f"SÉISME : magnitude {match.quake.mag:.1f}, {match.quake.region}, "
                       f"à {match.dist_km:.0f} km")
        else:
            verdict = "vibration locale (aucun séisme assez fort au bon moment)"
        mag = det.relative_magnitude(ev.peak, ev.noise)
        print(f"  {heure_locale(ev.start)}  {ev.duration:5.1f} s  magnitude relative {mag:.1f}  →  {verdict}")
    print(f"\nBilan : {expliquees} secousse(s) sur {len(enr.secousses)} expliquée(s) par un séisme ; "
          f"{sum(1 for p in visibles if p.secousse)} séisme(s) visible(s) sur {len(visibles)} "
          "accompagné(s) d'une secousse.")


THEMES = {
    "clair": {"fond": "#fcfcfb", "grille": "#e1e0d9", "axe": "#c9c8be", "texte": "#0b0b0b",
              "texte2": "#6b6a64", "signal": "#2a78d6", "zone": "#f0efec", "seisme": "#eb6834"},
    "sombre": {"fond": "#1a1a19", "grille": "#2c2c2a", "axe": "#343431", "texte": "#f0efec",
               "texte2": "#898781", "signal": "#3987e5", "zone": "#2c2c2a", "seisme": "#d95926"},
}


def figure(enr: Enregistrement, liste: List[Passage], nom: str, theme: dict, dossier: Path) -> Path:
    """
    Trace le signal du capteur et, en dessous, l'arrivée des ondes de chaque séisme.

    Args:
        enr (Enregistrement): Enregistrement analysé.
        liste (list[Passage]): Séismes concernés (voir `passages()`).
        nom (str): `clair` ou `sombre`.
        theme (dict): Couleurs de la figure.
        dossier (Path): Dossier de sortie.

    Returns:
        Path: Fichier PNG écrit.
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    t = theme
    plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]
    fig, (haut, bas) = plt.subplots(2, 1, figsize=(13.13, 7.4), dpi=100, sharex=True,
                                    gridspec_kw={"height_ratios": [1.15, 1], "hspace": 0.35})
    fig.patch.set_facecolor(t["fond"])
    locale = lambda h: h.astimezone().replace(tzinfo=None)  # noqa: E731

    heures = [locale(h) for h in enr.heures]
    haut.plot(heures, enr.signal, color=t["signal"], linewidth=0.8)
    for ev in enr.secousses:
        haut.axvspan(locale(ev.start), locale(ev.start + timedelta(seconds=max(ev.duration, 2))),
                     color=t["zone"], zorder=0)
    lim = max(abs(v) for v in enr.signal[int(len(enr.signal) * 0.02):]) * 1.1 or 1
    haut.set_ylim(-lim, lim)
    haut.set_title(f"Signal du capteur · {len(enr.secousses)} secousses détectées (zones grisées)",
                   loc="left", color=t["texte"], fontsize=13, fontweight="bold")

    dans = [p for p in liste if enr.heures[0] <= p.arrivee_p <= enr.heures[-1]]
    x = [locale(p.arrivee_p) for p in dans]
    y = [p.marge for p in dans]
    y_min = min([-1.0] + [v - 0.7 for v in y])
    y_max = max([0.8] + [v + 0.8 for v in y])
    bas.set_ylim(y_min, y_max)
    bas.axhspan(0, y_max, color=t["zone"], zorder=0)
    bas.axhline(0, color=t["texte2"], linewidth=1, linestyle="--")
    if not dans:
        bas.text(0.5, 0.35, "Aucune onde de séisme n'est arrivée pendant l'enregistrement",
                 transform=bas.transAxes, ha="center", color=t["texte2"], fontsize=12)
    bas.text(0.005, 0.03, "assez fort pour être vu ↑", transform=bas.get_yaxis_transform(),
             color=t["texte2"], fontsize=10, va="bottom")
    # Arrivée des ondes P de chaque séisme, reportée sur le signal pour comparer
    for h in x:
        for ax in (haut, bas):
            ax.axvline(h, color=t["seisme"], linewidth=1, linestyle=(0, (4, 3)), alpha=0.7, zorder=1)
    bas.scatter(x, y, s=60, color=t["seisme"], edgecolors=t["fond"], linewidths=1.5, zorder=3)
    # Étiquettes alternées au-dessus / en dessous pour qu'elles ne se chevauchent pas
    for k, p in enumerate(sorted(sorted(dans, key=lambda p: -p.marge)[:5], key=lambda p: p.arrivee_p)):
        bas.annotate(f"M{p.seisme.mag:.1f} {p.seisme.region.title()[:26]}".replace(".", ","),
                     (locale(p.arrivee_p), p.marge), xytext=(6, 10 if k % 2 == 0 else -18),
                     textcoords="offset points", color=t["texte"], fontsize=10,
                     bbox={"boxstyle": "round,pad=0.15", "fc": t["fond"], "ec": "none", "alpha": 0.85})
    if dans and max(y) < 0:
        manque = -max(y)
        facteur = 10 ** manque  # +1 de magnitude = amplitude 10 fois plus grande
        ordre = 10 ** math.floor(math.log10(facteur))
        arrondi = int(facteur // ordre * ordre)  # un seul chiffre significatif, par défaut
        bas.text(0.995, 0.97, f"Il manquait au moins {manque:.1f} points de magnitude".replace(".", ",")
                 + f" : des ondes plus de {arrondi:,} fois trop faibles".replace(",", " "),
                 transform=bas.transAxes, ha="right", va="top", color=t["texte"], fontsize=11,
                 fontweight="bold")
    bas.set_ylabel("magnitude − seuil visible", color=t["texte2"], fontsize=11)
    bas.set_title(f"Arrivée à Nice des ondes des {len(dans)} séismes du catalogue",
                  loc="left", color=t["texte"], fontsize=13, fontweight="bold")

    for ax in (haut, bas):
        ax.set_facecolor(t["fond"])
        ax.grid(axis="y", color=t["grille"], linewidth=1)
        ax.set_axisbelow(True)
        for cote in ("top", "right", "left"):
            ax.spines[cote].set_visible(False)
        ax.spines["bottom"].set_color(t["axe"])
        ax.tick_params(colors=t["texte2"], labelsize=11, length=0, pad=6)
    bas.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    jour = enr.heures[0].astimezone().strftime("%d/%m/%Y")
    fig.text(0.012, 0.012, f"Mesures du {jour} · séismes EMSC/USGS de magnitude 1,5 ou plus · "
             "arrivée des ondes P estimée (modèle IASP91)", color=t["texte2"], fontsize=9.5)
    fig.subplots_adjust(left=0.08, right=0.98, top=0.93, bottom=0.1)
    dossier.mkdir(parents=True, exist_ok=True)
    sortie = dossier / f"correlation_{enr.heures[0].astimezone():%Y-%m-%d}_{nom}.png"
    fig.savefig(sortie, facecolor=t["fond"])
    plt.close(fig)
    return sortie


def parse_args() -> argparse.Namespace:
    """Lit les options de la ligne de commande."""
    parser = argparse.ArgumentParser(description="Met en correspondance un enregistrement et les séismes des catalogues")
    parser.add_argument("--file", help="Enregistrement donnees_*.csv (défaut : le plus récent)")
    parser.add_argument("--lat", type=float, default=NICE[0], help="Latitude du capteur (défaut : Nice)")
    parser.add_argument("--lon", type=float, default=NICE[1], help="Longitude du capteur (défaut : Nice)")
    parser.add_argument("--no-figure", action="store_true", help="N'écrit pas la figure")
    parser.add_argument("--dossier", default=str(ICI / "docs" / "images"), help="Dossier des figures")
    return parser.parse_args()


def main() -> None:
    """Point d'entrée : lit l'enregistrement, interroge les catalogues, affiche le bilan."""
    args = parse_args()
    chemin = args.file or dernier_enregistrement()
    print(f"Fichier : {chemin}")
    enr = lire_enregistrement(chemin)
    if len(enr.heures) < 2:
        raise SystemExit("Enregistrement vide ou illisible.")
    liste = passages(enr, args.lat, args.lon)
    bilan(enr, liste, args.lat, args.lon)
    if not args.no_figure:
        for nom, theme in THEMES.items():
            print(f"Figure : {figure(enr, liste, nom, theme, Path(args.dossier))}")


if __name__ == "__main__":
    main()
