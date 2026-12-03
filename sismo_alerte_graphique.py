"""
Graphique en temps réel du sismographe, avec alerte au-delà d'un seuil.

La fenêtre affiche le signal du capteur et le rapport STA/LTA des dernières
secondes. Quand le rapport atteint le seuil (4 par défaut, soit une amplitude
2 fois plus grande que le bruit de fond), elle passe en alerte : bandeau rouge
« SECOUSSE DÉTECTÉE » avec la magnitude relative, zone rouge sur les courbes et
bip.

Avec la position du capteur (`--lat`, `--lon`), chaque secousse est ensuite
vérifiée dans les catalogues officiels (EMSC, puis USGS), avec la même méthode
que `sismo_detecteur.py`. Le verdict s'affiche sous les courbes : séisme
identifié avec sa magnitude officielle, ou vibration locale probable.

Les mesures viennent de MQTT, comme pour le détecteur, ou d'un enregistrement
CSV rejoué à vitesse réelle (`--file`). C'est pratique pour une démonstration
sans capteur.

Le journal `evenements.csv` reste le rôle de `sismo_detecteur.py`, qui peut
tourner en même temps.

Exemples d'utilisation :

```bash
python sismo_alerte_graphique.py --lat 43.70 --lon 7.27     # en direct (la passerelle doit tourner)
python sismo_alerte_graphique.py --lat 43.70 --lon 7.27 --seuil 6
python sismo_alerte_graphique.py --file donnees_2026-11-26_10h09m47.csv --debut 10:13:30 --lat 43.70 --lon 7.27
```
"""

import argparse
from collections import deque
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import queue
import threading
import time
from typing import Deque, List, Optional, Tuple

import sismo_detecteur as det

DEFAULT_WINDOW_S = 60.0  # durée affichée sur le graphique
REFRESH_MS = 200  # rafraîchissement du graphique
MIN_SIGNAL_SPAN = 500.0  # demi-hauteur minimale de la courbe du signal (unités du capteur)
VERDICT_LINES = 3  # nombre de secousses dont le verdict reste affiché

# Couleurs (palette de référence, thème clair) : le rouge est réservé à l'alerte.
COLORS = {
    "surface": "#fcfcfb", "ink": "#0b0b0b", "ink2": "#52514e", "muted": "#898781",
    "grid": "#e1e0d9", "axis": "#c3c2b7", "signal": "#2a78d6", "ratio": "#eb6834",
    "alert": "#d03b3b",
}

logger = logging.getLogger("sismo_alerte_graphique")


def beep() -> None:
    """Émet un bip sans bloquer l'affichage (Windows), ou le caractère « cloche » ailleurs."""
    try:
        import winsound

        threading.Thread(target=winsound.Beep, args=(1200, 400), daemon=True).start()
    except ImportError:
        print("\a", end="", flush=True)


# =====================================================================
# Vérification dans les catalogues
# =====================================================================

@dataclass
class Verdict:
    """
    Résultat, éventuellement provisoire, de la vérification d'une secousse.

    Attributes:
        label (str): Résumé de la secousse (heure, durée, magnitude relative).
        kind (str): `attente`, `seisme`, `locale`, `recente` ou `erreur`.
        text (str): Verdict affiché sous les courbes.
    """

    label: str
    kind: str
    text: str


class CatalogVerifier:
    """
    Vérifie chaque secousse dans les catalogues officiels, sans bloquer l'affichage.

    Même méthode que `sismo_detecteur.py` : on demande aux catalogues EMSC puis
    USGS les séismes des 2 heures précédentes (`fetch_quakes()`), et on garde
    celui dont les ondes arrivent au bon moment et qui est assez fort à cette
    distance (`find_matching_quake()`). Chaque vérification tourne dans son
    propre thread ; les verdicts sont lus par le graphique.

    En direct, les catalogues mettant quelques minutes à publier un séisme, la
    recherche est faite 1, 3, 7, 15 puis 30 min après la fin de la secousse.
    En relecture d'un enregistrement, elle est faite une seule fois, tout de
    suite.

    Args:
        lat (float): Latitude du capteur (degrés).
        lon (float): Longitude du capteur (degrés).
        live (bool): True en direct (essais répétés), False en relecture.
        stop_event (threading.Event): Interrompt les vérifications à la fermeture.
    """

    def __init__(self, lat: float, lon: float, live: bool, stop_event: threading.Event) -> None:
        self.lat = lat
        self.lon = lon
        self.live = live
        self.stop_event = stop_event
        self._lock = threading.Lock()
        self._verdicts: Deque[Verdict] = deque(maxlen=VERDICT_LINES)

    def verdicts(self) -> List[Verdict]:
        """
        Renvoie les derniers verdicts, du plus récent au plus ancien.

        Returns:
            list[Verdict]: Au plus `VERDICT_LINES` verdicts.
        """
        with self._lock:
            return list(reversed(self._verdicts))

    def check(self, ev: det.Event, rel_mag: float) -> None:
        """
        Lance la vérification d'une secousse terminée, dans un thread séparé.

        Args:
            ev (Event): Secousse terminée.
            rel_mag (float): Sa magnitude relative, rappelée dans le verdict.
        """
        heure = ev.start.strftime("%H:%M:%S") if ev.start else ev.label()
        label = f"{heure} · {ev.duration:.0f} s · magnitude relative {rel_mag:.1f}".replace(".", ",")
        verdict = Verdict(label, "attente", "vérification dans les catalogues...")
        with self._lock:
            self._verdicts.append(verdict)
        if ev.start is None:
            verdict.kind, verdict.text = "erreur", "heure inconnue : vérification impossible"
            return
        threading.Thread(target=self._run, args=(ev, verdict), name="Catalogues", daemon=True).start()

    def _run(self, ev: det.Event, verdict: Verdict) -> None:
        """
        Corps du thread de vérification : interroge les catalogues et met à jour le verdict.

        Args:
            ev (Event): Secousse terminée, avec son heure réelle.
            verdict (Verdict): Verdict affiché, mis à jour au fil des essais.
        """
        detected = ev.start.astimezone(timezone.utc)
        delays = det.CATALOG_RETRY_DELAYS_S if self.live else (0,)
        begin = time.monotonic()
        for attempt, delay in enumerate(delays, start=1):
            wait = delay - (time.monotonic() - begin)
            if wait > 0:
                next_try = (datetime.now() + timedelta(seconds=wait)).strftime("%H:%M")
                verdict.kind = "attente"
                if attempt == 1:
                    verdict.text = f"vérification dans les catalogues à {next_try} (ils publient en quelques minutes)"
                else:
                    verdict.text = f"aucun séisme catalogué pour l'instant - essai {attempt}/{len(delays)} à {next_try}"
                if self.stop_event.wait(wait):
                    return
            try:
                start, end = det.search_window(detected)
                match = det.find_matching_quake(det.fetch_quakes(start, end), detected, self.lat, self.lon)
            except ConnectionError as exc:
                logger.warning("Catalogues injoignables (%s).", exc)
                verdict.kind, verdict.text = "erreur", "catalogues injoignables (pas d'Internet ?)"
                continue
            if match:
                q = match.quake
                verdict.kind = "seisme"
                magnitude = f"{q.mag:.1f}".replace(".", ",")
                distance = f"{match.dist_km:,.0f}".replace(",", " ")
                verdict.text = (f"SÉISME IDENTIFIÉ : magnitude {magnitude} {q.mag_type} - {q.region} - "
                                f"{distance} km ({q.source})")
                logger.warning("Secousse du %s : %s", ev.label(), verdict.text)
                return
        age = (datetime.now(timezone.utc) - ev.start).total_seconds()
        if verdict.kind == "erreur" and not self.live:
            return
        if not self.live and age < det.CATALOG_LAG_WARNING_S:
            verdict.kind = "recente"
            verdict.text = "aucun séisme catalogué pour l'instant (secousse trop récente pour être sûr)"
        else:
            verdict.kind = "locale"
            verdict.text = "aucun séisme catalogué : vibration locale probable"
        logger.info("Secousse du %s : %s", ev.label(), verdict.text)


# =====================================================================
# Graphique
# =====================================================================

class AlertChart:
    """
    Graphique en temps réel du signal et du rapport STA/LTA, avec alerte.

    Les mesures sont déposées par `push()` depuis n'importe quel thread (MQTT
    ou relecture), puis traitées dans le thread de la fenêtre, à chaque
    rafraîchissement, par le même détecteur STA/LTA que `sismo_detecteur.py`.
    Une alerte commence quand le rapport atteint le seuil et se termine quand
    il repasse sous le seuil de fin.

    Args:
        threshold (float): Rapport STA/LTA qui déclenche l'alerte.
        end_threshold (float): Rapport STA/LTA qui termine l'alerte.
        window_s (float): Durée affichée sur le graphique (s).
        sound (bool): True pour émettre un bip au début de chaque alerte.
        verifier (CatalogVerifier or None, optional): Vérifie chaque secousse
            terminée dans les catalogues ; None si la position du capteur
            n'est pas connue. Par défaut None.
        sta_s (float, optional): Durée de la moyenne courte (s). Par défaut 1.
        lta_s (float, optional): Durée du bruit de fond (s). Par défaut 30.
    """

    def __init__(
        self,
        threshold: float,
        end_threshold: float,
        window_s: float,
        sound: bool,
        verifier: Optional[CatalogVerifier] = None,
        sta_s: float = det.DEFAULT_STA_S,
        lta_s: float = det.DEFAULT_LTA_S,
    ) -> None:
        self.threshold = threshold
        self.window_s = window_s
        self.sound = sound
        self.verifier = verifier
        self.status_suffix = ""
        self._samples: "queue.Queue[Tuple[float, float, Optional[datetime]]]" = queue.Queue()
        self._detector = det.StaLtaDetector(sta_s, lta_s, threshold, end_threshold, self._on_start, self._on_end)
        self._times: Deque[float] = deque()
        self._signal: Deque[float] = deque()
        self._ratios: Deque[float] = deque()
        self._alerts: List[List[Optional[float]]] = []  # [début, fin] (fin = None tant que l'alerte dure)
        self._last_event: Optional[Tuple[str, float, float]] = None  # (heure, durée, magnitude relative)
        self._spans: list = []
        self.figure = self._build_figure()

    # === Réception des mesures ===

    def push(self, value: float, t: float, when: Optional[datetime]) -> None:
        """
        Dépose une mesure, qui sera traitée au prochain rafraîchissement (thread-safe).

        Args:
            value (float): Valeur brute du capteur.
            t (float): Instant de la mesure (s), sur une horloge croissante.
            when (datetime or None): Heure réelle de la mesure, si elle est connue.
        """
        self._samples.put((value, t, when))

    def _on_start(self, ev: det.Event) -> None:
        """Début d'une alerte : message, bip et nouvelle zone rouge."""
        logger.warning("=== ALERTE : SECOUSSE DÉTECTÉE (%s) - rapport STA/LTA %.1f ===", ev.label(), ev.ratio_max)
        self._alerts.append([ev.start_t, None])
        if self.sound:
            beep()

    def _on_end(self, ev: det.Event) -> None:
        """Fin d'une alerte : zone rouge refermée, secousse résumée, vérification dans les catalogues lancée."""
        rel_mag = det.relative_magnitude(ev.peak, ev.noise)
        if self._alerts and self._alerts[-1][1] is None:
            self._alerts[-1][1] = ev.start_t + ev.duration
        self._last_event = (ev.start.strftime("%H:%M:%S") if ev.start else ev.label(), ev.duration, rel_mag)
        logger.warning("Fin de l'alerte : durée %.1f s, amplitude max %.0f, magnitude relative %.1f",
                       ev.duration, ev.peak, rel_mag)
        if self.verifier is not None:
            self.verifier.check(ev, rel_mag)

    def _consume_samples(self) -> None:
        """Passe les mesures reçues au détecteur et garde celles de la fenêtre affichée."""
        while True:
            try:
                value, t, when = self._samples.get_nowait()
            except queue.Empty:
                break
            self._detector.process(value, t, when)
            self._times.append(t)
            self._signal.append(value - self._detector.baseline)
            # Pas de rapport pendant le préchauffage : la courbe commence quand il a un sens.
            self._ratios.append(self._detector.ratio if self._detector.ready else float("nan"))
        if self._times:
            oldest = self._times[-1] - self.window_s
            while self._times and self._times[0] < oldest:
                self._times.popleft()
                self._signal.popleft()
                self._ratios.popleft()

    # === Affichage ===

    def _build_figure(self):
        """Crée la fenêtre : bandeau d'état, courbe du signal, courbe du rapport STA/LTA."""
        import matplotlib.pyplot as plt
        from matplotlib.ticker import FuncFormatter, LogLocator, NullLocator

        plt.rcParams.update({"font.family": ["Segoe UI", "Segoe UI Symbol", "DejaVu Sans"], "font.size": 10})
        fig, (ax_sig, ax_ratio) = plt.subplots(
            2, 1, figsize=(10, 7.4), sharex=True,
            gridspec_kw=dict(height_ratios=[1, 1], hspace=0.35, top=0.86, bottom=0.24),
        )
        manager = getattr(fig.canvas, "manager", None)
        if manager is not None:
            manager.set_window_title("Sismographe - alerte")
        fig.patch.set_facecolor(COLORS["surface"])
        for ax in (ax_sig, ax_ratio):
            ax.set_facecolor(COLORS["surface"])
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)
            for side in ("left", "bottom"):
                ax.spines[side].set_color(COLORS["axis"])
            ax.tick_params(colors=COLORS["muted"], labelcolor=COLORS["ink2"], length=3)
            ax.grid(True, color=COLORS["grid"], linewidth=0.6)
            ax.set_axisbelow(True)

        (self._line_sig,) = ax_sig.plot([], [], color=COLORS["signal"], linewidth=1.0)
        ax_sig.set_title("Signal du capteur, ligne de base retirée (unités du capteur)",
                         loc="left", color=COLORS["ink"], fontsize=10.5, fontweight="semibold")
        (self._line_ratio,) = ax_ratio.plot([], [], color=COLORS["ratio"], linewidth=1.4)
        ax_ratio.set_yscale("log")
        ax_ratio.yaxis.set_major_locator(LogLocator(base=10))
        ax_ratio.yaxis.set_minor_locator(NullLocator())
        ax_ratio.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}".replace(".", ",")))
        ax_ratio.axhline(self.threshold, color=COLORS["alert"], linewidth=1.2, linestyle=(0, (5, 3)))
        self._threshold_label = ax_ratio.text(
            0.01, self.threshold * 1.12, f"seuil d'alerte : {self.threshold:g}".replace(".", ","),
            transform=ax_ratio.get_yaxis_transform(), color=COLORS["alert"], fontsize=9, va="bottom",
        )
        ax_ratio.set_title("Rapport STA/LTA (échelle logarithmique)", loc="left", color=COLORS["ink"],
                           fontsize=10.5, fontweight="semibold")
        ax_ratio.set_xlabel("secondes (0 = maintenant)", color=COLORS["ink2"])
        ax_ratio.set_xlim(-self.window_s, 0)

        self._banner = fig.text(0.5, 0.945, "", ha="center", va="center", fontsize=15, fontweight="bold")
        self._details = fig.text(0.5, 0.905, "", ha="center", va="center", fontsize=9.5, color=COLORS["ink2"])

        # Zone des verdicts des catalogues, sous les courbes
        fig.add_artist(plt.Line2D([0.04, 0.96], [0.145, 0.145], color=COLORS["grid"], linewidth=1))
        fig.text(0.04, 0.12, "Vérification dans les catalogues EMSC / USGS", fontsize=10,
                 fontweight="semibold", color=COLORS["ink"], va="center")
        self._verdict_lines = [
            fig.text(0.04, 0.088 - 0.03 * i, "", fontsize=9.5, va="center", color=COLORS["ink2"])
            for i in range(VERDICT_LINES)
        ]
        self._ax_sig, self._ax_ratio = ax_sig, ax_ratio
        return fig

    def _draw_verdicts(self) -> None:
        """Affiche les derniers verdicts des catalogues sous les courbes (le plus récent en haut)."""
        if self.verifier is None:
            lines = [("désactivée : ajoutez --lat et --lon (position du capteur)", COLORS["muted"], "normal")]
        else:
            lines = []
            for v in self.verifier.verdicts():
                if v.kind == "seisme":
                    lines.append((f"⚠ {v.label}  →  {v.text}", COLORS["alert"], "bold"))
                else:
                    color = COLORS["muted"] if v.kind == "attente" else COLORS["ink2"]
                    lines.append((f"{v.label}  →  {v.text}", color, "normal"))
            if not lines:
                lines = [("aucune secousse terminée pour l'instant", COLORS["muted"], "normal")]
        for i, artist in enumerate(self._verdict_lines):
            text, color, weight = lines[i] if i < len(lines) else ("", COLORS["muted"], "normal")
            artist.set_text(text)
            artist.set_color(color)
            artist.set_fontweight(weight)

    def _draw_status(self) -> None:
        """Met à jour le bandeau : alerte en cours, préchauffage ou calme."""
        ev = self._detector.event
        if ev is not None:
            rel_mag = det.relative_magnitude(ev.peak, ev.noise)
            self._banner.set_text(f"⚠  SECOUSSE DÉTECTÉE  -  magnitude relative {rel_mag:.1f}".replace(".", ","))
            self._banner.set_color("white")
            self._banner.set_bbox(dict(facecolor=COLORS["alert"], edgecolor="none", boxstyle="round,pad=0.45"))
            self._details.set_text(f"rapport STA/LTA {self._detector.ratio:.1f}  -  amplitude max {ev.peak:,.0f}"
                                   .replace(",", " ").replace(".", ","))
            return
        self._banner.set_bbox(None)
        if not self._detector.ready:
            self._banner.set_text("Préchauffage : mesure du bruit de fond (30 s)...")
            self._banner.set_color(COLORS["muted"])
            details = "aucune alerte possible pendant le préchauffage"
        else:
            self._banner.set_text(f"Calme  -  rapport STA/LTA {self._detector.ratio:.1f}  (alerte à {self.threshold:g})"
                                  .replace(".", ","))
            self._banner.set_color(COLORS["ink"])
            details = ""
            if self._last_event:
                heure, duree, rel_mag = self._last_event
                details = (f"dernière secousse : {heure}, {duree:.0f} s, magnitude relative {rel_mag:.1f}"
                           .replace(".", ","))
        self._details.set_text(" - ".join(x for x in (details, self.status_suffix) if x))

    def update(self, _frame=None):
        """
        Rafraîchit le graphique : traite les nouvelles mesures, redessine les courbes et l'état.

        Appelée par l'animation Matplotlib toutes les `REFRESH_MS` millisecondes.

        Returns:
            tuple: Éléments graphiques modifiés.
        """
        self._consume_samples()
        if self._times:
            now = self._times[-1]
            xs = [t - now for t in self._times]
            self._line_sig.set_data(xs, list(self._signal))
            self._line_ratio.set_data(xs, [max(r, 0.05) for r in self._ratios])  # nan (préchauffage) reste nan
            span = max(max(abs(v) for v in self._signal) * 1.2, MIN_SIGNAL_SPAN)
            self._ax_sig.set_ylim(-span, span)
            highest = max((r for r in self._ratios if r == r), default=0.0)  # r == r écarte les nan
            self._ax_ratio.set_ylim(0.05, max(highest * 1.6, self.threshold * 3))

            for artist in self._spans:
                artist.remove()
            self._spans = []
            for start, end in self._alerts:
                end = now if end is None else end
                if end >= now - self.window_s:
                    for ax in (self._ax_sig, self._ax_ratio):
                        self._spans.append(ax.axvspan(start - now, end - now, color=COLORS["alert"],
                                                      alpha=0.13, linewidth=0, zorder=0))
        self._draw_status()
        self._draw_verdicts()
        return self._line_sig, self._line_ratio, self._banner, self._details


# =====================================================================
# Sources de mesures
# =====================================================================

def _parse_start(text: str, day: datetime) -> datetime:
    """Convertit `--debut` (HH:MM ou HH:MM:SS) en heure du jour de l'enregistrement."""
    parts = [int(p) for p in text.split(":")]
    if len(parts) == 2:
        parts.append(0)
    return day.replace(hour=parts[0], minute=parts[1], second=parts[2], microsecond=0)


def replay_csv(path: str, chart: AlertChart, speed: float, start: Optional[str], stop_event: threading.Event) -> None:
    """
    Rejoue un enregistrement CSV à vitesse réelle (ou accélérée) vers le graphique.

    Avec `start`, les mesures des 35 s précédentes sont envoyées d'un coup pour
    terminer le préchauffage, puis la relecture continue en temps réel à partir
    de cette heure.

    Args:
        path (str): CSV enregistré par la passerelle (colonnes `Amplitude` et `date_heure`).
        chart (AlertChart): Graphique qui reçoit les mesures.
        speed (float): Vitesse de relecture (1 = temps réel, 2 = deux fois plus vite).
        start (str or None): Heure de départ `HH:MM` ou `HH:MM:SS`, ou None pour
            tout rejouer depuis le début.
        stop_event (threading.Event): Interrompt la relecture (fenêtre fermée).
    """
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter=";")
        if "date_heure" not in (reader.fieldnames or []):
            logger.error("%s n'a pas de colonne date_heure : relecture en temps réel impossible.", path)
            chart.status_suffix = "fichier sans colonne date_heure"
            return
        start_ts = None
        wall0 = data0 = None
        for row in reader:
            if stop_event.is_set():
                return
            try:
                value = float(row["Amplitude"])
                when = datetime.fromisoformat(row["date_heure"]).astimezone()
            except (TypeError, ValueError):
                continue
            ts = when.timestamp()
            if start and start_ts is None:
                start_ts = _parse_start(start, when).timestamp()
            if start_ts is not None and ts < start_ts:
                if ts >= start_ts - det.DEFAULT_LTA_S - 5:
                    chart.push(value, ts, when)  # préchauffage instantané
                continue
            if wall0 is None:
                wall0, data0 = time.monotonic(), ts
            delay = (ts - data0) / speed - (time.monotonic() - wall0)
            if delay > 0 and stop_event.wait(delay):
                return
            chart.push(value, ts, when)
    chart.status_suffix = "fin de l'enregistrement"
    logger.info("Fin de l'enregistrement %s.", path)


def parse_args() -> argparse.Namespace:
    """
    Lit les options de la ligne de commande.

    Returns:
        argparse.Namespace: Options lues (seuils, affichage, source des mesures et MQTT).
    """
    parser = argparse.ArgumentParser(description="Graphique en temps réel du sismographe, avec alerte au-delà d'un seuil.")
    parser.add_argument("--seuil", type=float, default=det.DEFAULT_TRIGGER,
                        help="Rapport STA/LTA qui déclenche l'alerte (défaut: 4)")
    parser.add_argument("--fin", type=float, default=det.DEFAULT_DETRIGGER,
                        help="Rapport STA/LTA qui termine l'alerte (défaut: 1.5)")
    parser.add_argument("--fenetre", type=float, default=DEFAULT_WINDOW_S,
                        help="Durée affichée en secondes (défaut: 60)")
    parser.add_argument("--muet", action="store_true", help="Pas de bip au début des alertes")
    parser.add_argument("--lat", type=float, help="Latitude du capteur (ex: 43.70 pour Nice), pour la vérification")
    parser.add_argument("--lon", type=float, help="Longitude du capteur (ex: 7.27 pour Nice), pour la vérification")
    parser.add_argument("--no-catalog", action="store_true", help="Pas de vérification dans les catalogues")
    parser.add_argument("--file", help="Rejoue un CSV enregistré au lieu d'écouter MQTT")
    parser.add_argument("--debut", help="Avec --file : heure de départ HH:MM ou HH:MM:SS (ex: 10:13:30)")
    parser.add_argument("--vitesse", type=float, default=1.0,
                        help="Avec --file : vitesse de relecture (défaut: 1 = temps réel)")
    parser.add_argument("--host", default=det.DEFAULT_MQTT_HOST, help="Adresse du broker MQTT")
    parser.add_argument("--mqtt-port", type=int, default=det.DEFAULT_MQTT_PORT, help="Port du broker MQTT")
    parser.add_argument("--transport", choices=["websockets", "tcp"], default=det.DEFAULT_MQTT_TRANSPORT)
    parser.add_argument("--topic", default=det.DEFAULT_MQTT_TOPIC, help="Topic MQTT racine (comme la passerelle)")
    parser.add_argument("--username", default=det.DEFAULT_MQTT_USERNAME, help="Identifiant MQTT")
    parser.add_argument("--password", default=det.DEFAULT_MQTT_PASSWORD, help="Mot de passe MQTT")
    parser.add_argument("--debug", action="store_true", help="Active les logs détaillés (DEBUG)")
    args = parser.parse_args()
    if (args.lat is None) != (args.lon is None):
        parser.error("--lat et --lon doivent être donnés ensemble")
    if args.fin >= args.seuil:
        parser.error("--fin doit être inférieur à --seuil")
    if args.vitesse <= 0:
        parser.error("--vitesse doit être positive")
    if args.debut and not args.file:
        parser.error("--debut ne s'utilise qu'avec --file")
    return args


def main() -> None:
    """
    Point d'entrée : ouvre le graphique et l'alimente en direct (MQTT) ou depuis un fichier.

    Avec `--lat` et `--lon`, chaque secousse terminée est vérifiée dans les
    catalogues. Fermer la fenêtre (ou Ctrl+C) arrête le programme.
    """
    args = parse_args()
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    import matplotlib.animation as animation
    import matplotlib.pyplot as plt

    stop_event = threading.Event()
    verifier = None
    if args.lat is not None and not args.no_catalog:
        verifier = CatalogVerifier(args.lat, args.lon, live=args.file is None, stop_event=stop_event)
    elif not args.no_catalog:
        logger.warning("Position du capteur inconnue : ajoutez --lat et --lon pour vérifier dans les catalogues.")
    chart = AlertChart(args.seuil, args.fin, args.fenetre, sound=not args.muet, verifier=verifier)
    chart.figure.canvas.mpl_connect("close_event", lambda _e: stop_event.set())

    client = None
    if args.file:
        chart.status_suffix = f"relecture de {args.file}" + (f" (x{args.vitesse:g})" if args.vitesse != 1 else "")
        threading.Thread(target=replay_csv, args=(args.file, chart, args.vitesse, args.debut, stop_event),
                         name="Relecture", daemon=True).start()
    else:
        client = det.create_mqtt_client(
            args, lambda value: chart.push(value, time.monotonic(), datetime.now().astimezone())
        )
        client.connect_async(args.host, args.mqtt_port, keepalive=60)
        client.loop_start()
        logger.info("Écoute des mesures sur MQTT. Alerte quand le rapport STA/LTA atteint %g.", args.seuil)

    chart.animation = animation.FuncAnimation(chart.figure, chart.update, interval=REFRESH_MS,
                                              cache_frame_data=False)
    try:
        plt.show()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        if client is not None:
            client.disconnect()
            client.loop_stop()


if __name__ == "__main__":
    main()
