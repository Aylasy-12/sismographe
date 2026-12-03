# Graphique d'alerte

`sismo_alerte_graphique.py` affiche en temps réel le signal du capteur et le
rapport STA/LTA, **passe en alerte dès que le rapport atteint un seuil**, puis
**vérifie la secousse dans les catalogues officiels** :

- bandeau rouge **« SECOUSSE DÉTECTÉE »** avec la [magnitude relative](magnitude.md#la-magnitude-relative) en direct ;
- zone rouge sur les deux courbes pendant toute la secousse ;
- bip au début de l'alerte ;
- sous les courbes, le **verdict des catalogues** EMSC / USGS pour les
  dernières secousses : séisme identifié (en rouge, avec sa magnitude
  officielle) ou vibration locale probable.

![Graphique d'alerte : secousse en cours et verdict de la précédente](../images/alerte_graphique.png)

Il utilise exactement les mêmes méthodes que le détecteur :
[Détecter une secousse](sta-lta.md) pour l'alerte, et
[Identifier le séisme](identification.md) pour la vérification. Le seuil par
défaut, 4, correspond à une amplitude 2 fois plus grande que le bruit de fond.

## En direct

La passerelle doit tourner. Donnez la position du capteur pour activer la
vérification :

```bash
python sismo_alerte_graphique.py --lat 43.70 --lon 7.27
```

Après 30 s de préchauffage, le bandeau indique « Calme » et le rapport
STA/LTA du moment. Tapez sur la table près du capteur : l'alerte se déclenche.

À la fin de la secousse, la zone de vérification affiche l'heure du premier
essai. Les catalogues mettent quelques minutes à publier un séisme : la
recherche est faite **1, 3, 7, 15 puis 30 min** après la fin de la secousse.
Le verdict « vibration locale probable » n'arrive donc qu'au bout de 30 min,
mais un séisme identifié s'affiche dès qu'il est publié.

## Rejouer un enregistrement (démonstration)

Pour une présentation sans capteur, le graphique peut rejouer un
enregistrement de la passerelle **à vitesse réelle** :

```bash
python sismo_alerte_graphique.py --file donnees_2026-11-26_10h09m47.csv --debut 10:13:30 --lat 43.70 --lon 7.27
```

- Avec `--debut`, le préchauffage est fait instantanément sur les mesures
  précédentes : la secousse de 10:14 arrive au bout d'une trentaine de
  secondes.
- La vérification est **immédiate** : le verdict s'affiche une ou deux
  secondes après la fin de la secousse (il faut Internet).
- `--vitesse 2` rejoue deux fois plus vite.

## Options

| Option | Défaut | Description |
| --- | --- | --- |
| `--lat`, `--lon` | — | Position du capteur (Nice : `43.70`, `7.27`), nécessaire pour la vérification |
| `--no-catalog` | désactivé | Pas de vérification dans les catalogues |
| `--seuil` | `4` | Rapport STA/LTA qui déclenche l'alerte (plus haut = moins sensible) |
| `--fin` | `1.5` | Rapport STA/LTA qui termine l'alerte (doit être inférieur à `--seuil`) |
| `--fenetre` | `60` | Durée affichée (s) |
| `--muet` | désactivé | Pas de bip |
| `--file` | — | Rejoue un CSV enregistré au lieu d'écouter MQTT |
| `--debut` | — | Avec `--file` : heure de départ (`HH:MM` ou `HH:MM:SS`) |
| `--vitesse` | `1` | Avec `--file` : vitesse de relecture |

Les options MQTT (`--host`, `--topic`, `--username`...) sont les mêmes que
pour le [détecteur](options.md#mqtt).

!!! note "Graphique ou détecteur ?"
    Le graphique **montre** les secousses et leur verdict. Le détecteur, lui,
    les **enregistre** dans `evenements.csv` (utile pour l'[étalonnage](etalonnage.md))
    et publie les alertes sur MQTT. Ils peuvent tourner en même temps : les deux
    reçoivent les mesures par MQTT.

Le code est décrit dans la [référence du graphique](../reference/alerte_graphique.md).
