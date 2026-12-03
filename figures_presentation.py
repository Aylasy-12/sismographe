"""Génère la figure « secousses du 26/11 » de la page Présentation.

Lit evenements.csv et écrit docs/images/secousses_26-11_clair.png et
docs/images/secousses_26-11_sombre.png (mêmes couleurs que les autres figures).
Lit aussi l'enregistrement du 26/11 et écrit includes/sismogramme.html : le
vrai signal de la secousse de 10:14:03, tracé en SVG sur la page de titre.

Usage :
    python figures_presentation.py
"""

import csv
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

ICI = Path(__file__).parent
JOUR = "2026-11-26"

THEMES = {
    "clair": {"fond": "#fcfcfb", "grille": "#e1e0d9", "axe": "#c9c8be", "texte": "#0b0b0b",
              "texte2": "#6b6a64", "point": "#2a78d6"},
    "sombre": {"fond": "#1a1a19", "grille": "#2c2c2a", "axe": "#343431", "texte": "#f0efec",
               "texte2": "#898781", "point": "#3987e5"},
}


def lire_secousses():
    """Renvoie les (heure, magnitude relative) des secousses du jour."""
    with open(ICI / "evenements.csv", encoding="utf-8") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    points = []
    for ligne in lignes:
        if ligne["debut"].startswith(JOUR) and ligne.get("magnitude_relative"):
            heure = datetime.fromisoformat(ligne["debut"]).replace(tzinfo=None)
            points.append((heure, float(ligne["magnitude_relative"])))
    return points


def tracer(points, nom, t):
    plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]
    fig, ax = plt.subplots(figsize=(13.13, 5.6), dpi=100)
    fig.patch.set_facecolor(t["fond"])
    ax.set_facecolor(t["fond"])

    heures = [p[0] for p in points]
    duree = round((heures[-1] - heures[0]).total_seconds() / 60)
    mags = [p[1] for p in points]
    ax.vlines(heures, 0, mags, color=t["point"], linewidth=2, alpha=0.35)
    ax.scatter(heures, mags, s=70, color=t["point"], edgecolors=t["fond"], linewidths=2, zorder=3)

    # La secousse la plus forte, commentée à l'oral
    plus_forte = max(points, key=lambda p: p[1])
    ax.annotate(f"la plus forte : {plus_forte[1]:.1f}".replace(".", ","),
                plus_forte, xytext=(12, 6), textcoords="offset points",
                color=t["texte"], fontsize=12)

    ax.set_ylim(0, 2)
    ax.set_yticks([0, 0.5, 1, 1.5, 2])
    ax.set_yticklabels(["0", "0,5", "1", "1,5", "2"])
    ax.set_ylabel("magnitude relative", color=t["texte2"], fontsize=12)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    ax.xaxis.set_major_locator(mdates.MinuteLocator(byminute=range(0, 60, 5)))
    ax.grid(axis="y", color=t["grille"], linewidth=1)
    ax.set_axisbelow(True)
    for cote in ("top", "right", "left"):
        ax.spines[cote].set_visible(False)
    ax.spines["bottom"].set_color(t["axe"])
    ax.tick_params(colors=t["texte2"], labelsize=12, length=0, pad=8)

    ax.set_title(f"Les {len(points)} secousses détectées en {duree} minutes, le 26/11/2026",
                 loc="left", color=t["texte"], fontsize=14, fontweight="bold", pad=14)
    fig.text(0.012, 0.02, "Une secousse par point, hauteur = magnitude relative · 0 = niveau du bruit de fond, 1 = 10 fois le bruit",
             color=t["texte2"], fontsize=10)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(ICI / "docs" / "images" / f"secousses_26-11_{nom}.png", facecolor=t["fond"])
    plt.close(fig)


def sismogramme(debut="10:13:30", fin="10:14:35", largeur=1000, hauteur=160):
    """Écrit le signal brut entre deux heures sous forme de tracé SVG."""
    valeurs = []
    with open(ICI / "donnees_2026-11-26_10h09m47.csv", encoding="utf-8") as f:
        for ligne in csv.DictReader(f, delimiter=";"):
            heure = ligne["date_heure"][11:19]
            if debut <= heure <= fin:
                valeurs.append(float(ligne["Amplitude"]))
    base = sorted(valeurs)[len(valeurs) // 2]
    ecart = max(abs(v - base) for v in valeurs)
    pas = largeur / (len(valeurs) - 1)
    points = " ".join(f"{i * pas:.1f},{hauteur / 2 - (v - base) / ecart * (hauteur / 2 - 4):.1f}"
                      for i, v in enumerate(valeurs))
    svg = (f'<svg class="pres-sismogramme" viewBox="0 0 {largeur} {hauteur}" preserveAspectRatio="none" '
           f'role="img" aria-label="Signal réel du capteur pendant une secousse, le 26/11/2026">'
           f'<polyline points="{points}"/></svg>\n')
    (ICI / "includes" / "sismogramme.html").write_text(
        "<!-- Généré par figures_presentation.py : signal réel du 26/11/2026, "
        f"{debut} à {fin} -->\n" + svg, encoding="utf-8", newline="\n")
    return len(valeurs)


if __name__ == "__main__":
    print(f"{sismogramme()} mesures dans le sismogramme de la page de titre")
    secousses = lire_secousses()
    for nom, theme in THEMES.items():
        tracer(secousses, nom, theme)
    print(f"{len(secousses)} secousses tracées")
