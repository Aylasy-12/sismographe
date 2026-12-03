# Détecteur de séismes

Un sismographe pédagogique (capteur sur carte Arduino) envoie environ
**19 mesures par seconde**. Le détecteur `sismo_detecteur.py` les analyse en
continu pour :

1. **repérer les secousses** au moment où elles se produisent, avec la méthode
   STA/LTA des réseaux sismologiques ;
2. **leur donner une magnitude relative**, sur une échelle logarithmique comme
   celle de Richter ;
3. **retrouver le séisme responsable** dans les catalogues officiels (EMSC,
   USGS), avec sa magnitude, sa région et sa distance, ou conclure à une
   vibration locale (porte, pas, table...).

--8<-- "includes/chaine.html"

## Démarrage rapide

Double-cliquer sur `lancer.bat` dans le dossier du projet, ou taper dans le
terminal :

```powershell
.\lancer 1    # passerelle + détecteur, chacun dans sa fenêtre
.\lancer 7    # démo en direct : passerelle + graphique d'alerte
.\lancer 5    # démo sans carte : rejoue l'enregistrement du 26/11
.\lancer 6    # ce site
```

Le lanceur trouve tout seul le port de la carte et utilise la position du
capteur à Nice (`--lat 43.70 --lon 7.27`).

Après 30 s de préchauffage, chaque secousse s'affiche ainsi (mesures réelles
du 26/11/2026) :

```text
[WARNING] === SECOUSSE DÉTECTÉE (26/11/2026 10:14:03) - rapport STA/LTA 4.2 ===
[WARNING] Fin de la secousse du 26/11/2026 10:14:03 : durée 15.1 s, amplitude max 2851,
          rapport STA/LTA max 14.9, magnitude relative 0.7 (...)
```

Le détail est dans [Mise en route](detecteur/demarrage.md).

## Comprendre le détecteur

<div class="grid cards" markdown>

-   **[Graphique d'alerte](detecteur/graphique.md)**

    ---

    Le signal en direct, un bandeau rouge avec un bip dès qu'une secousse
    dépasse le seuil, puis le verdict des catalogues.

-   **[Détecter une secousse](detecteur/sta-lta.md)**

    ---

    La méthode STA/LTA : comparer l'énergie de la dernière seconde au bruit de
    fond des 30 dernières secondes.

-   **[Identifier le séisme](detecteur/identification.md)**

    ---

    Retrouver dans les catalogues le séisme dont les ondes arrivent au bon
    moment et assez fort pour être vu.

-   **[Magnitude](detecteur/magnitude.md)**

    ---

    Magnitude relative, magnitude officielle, et pourquoi le capteur ne peut
    pas mesurer seul une magnitude de Richter.

-   **[Étalonnage](detecteur/etalonnage.md)**

    ---

    Apprendre au capteur à estimer lui-même la magnitude à partir de vrais
    séismes.

-   **[Alertes et journal](detecteur/sorties.md)**

    ---

    Messages de la console, alertes MQTT et fichier `evenements.csv`.

-   **[Dépannage](detecteur/depannage.md)**

    ---

    « 0 mesures reçues », trop de fausses alertes, erreur de certificat...

</div>

## Le reste du projet

Les **passerelles** lisent le capteur sur le port série, publient les mesures
sur MQTT et, pour l'une d'elles, affichent la courbe et enregistrent un CSV :
voir [Passerelles](passerelles.md). Le détail de chaque fonction se trouve dans
la [référence du code](reference/index.md).
