# Mise en route

## Avant de commencer

- **Une passerelle doit tourner** : c'est elle qui lit le capteur et publie
  les mesures sur MQTT. Le détecteur ne lit pas le port série lui-même. Voir
  [Passerelles](../passerelles.md).
- **Python** avec `paho-mqtt` et `certifi` (déjà présents avec Anaconda) :

    ```bash
    pip install paho-mqtt certifi
    ```

- **La position du capteur** (latitude et longitude en degrés décimaux). Elle
  sert à calculer la distance des séismes : sans elle, le détecteur repère
  les secousses mais ne cherche pas de magnitude officielle. On la trouve par
  exemple avec un clic droit sur Google Maps ou sur geoportail.gouv.fr.

!!! warning "Mettre la vraie position"
    Les exemples utilisent `--lat 48.85 --lon 2.35`, la position de Paris.
    Avec une position fausse, les distances et donc l'identification des
    séismes sont fausses.

## Écouter en direct

```bash
python sismo_detecteur.py --lat 48.85 --lon 2.35
```

Ce qui s'affiche, dans l'ordre :

```text
[INFO] Préchauffage : 30 s de mesures nécessaires pour connaître le bruit de fond.
[INFO] Connecté à wss.webprofs.fr, écoute des mesures sur FABLAB_21_22/irem/sismo/out/
[INFO] En écoute (prêt) : 1140 mesures reçues, 19.0 mesures/s, rapport STA/LTA actuel 0.85
```

1. **Préchauffage** : pendant 30 s, le détecteur apprend le niveau du bruit de
   fond. Aucune secousse ne peut être détectée pendant ce temps.
2. **Connexion** au broker MQTT et abonnement aux mesures de la passerelle.
3. **Message d'état chaque minute** : nombre de mesures reçues, débit (environ
   19 mesures/s avec le capteur du FabLab) et rapport STA/LTA du moment
   (autour de 1 quand tout est calme).

Puis, à chaque secousse :

```text
[WARNING] === SECOUSSE DÉTECTÉE (26/11/2026 10:14:03) - rapport STA/LTA 4.2 ===
[WARNING] Fin de la secousse du 26/11/2026 10:14:03 : durée 15.1 s, amplitude max 2851,
          rapport STA/LTA max 14.9, magnitude relative 0.7 (...)
```

Quelques minutes plus tard, le verdict des catalogues : `SÉISME IDENTIFIÉ`
avec la magnitude officielle, ou « vibration locale probable » au bout de
30 min si aucun séisme ne correspond. Voir [Alertes et journal](sorties.md).

!!! tip "Un bip à chaque secousse"
    Ajoutez `--beep` pour être prévenu sans regarder l'écran.

## Analyser un enregistrement

La passerelle avec courbe enregistre toutes les mesures dans un CSV
(`donnees_<date>.csv`). Le détecteur peut le relire après coup, beaucoup plus
vite que le temps réel :

```bash
python sismo_detecteur.py --file donnees_2026-11-26_10h09m47.csv --lat 48.85 --lon 2.35
```

La recherche dans les catalogues est alors immédiate. Pour une secousse de
moins de 30 min, le détecteur prévient que les catalogues ne l'ont peut-être
pas encore publiée.

Pour seulement compter les secousses, sans catalogue ni journal :

```bash
python sismo_detecteur.py --file donnees_2026-11-26_10h09m47.csv --no-catalog --no-events-csv
```

## Arrêter

`Ctrl+C` dans le terminal du détecteur. Une secousse en cours est clôturée
et enregistrée.

!!! note "Un seul détecteur à la fois"
    Deux détecteurs lancés en même temps signalent chaque secousse deux fois et
    l'écrivent deux fois dans `evenements.csv`.
