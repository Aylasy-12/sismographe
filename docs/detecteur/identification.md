# Identifier le séisme

Le STA/LTA dit **qu'il s'est passé quelque chose**, pas **quoi**. Un séisme
lointain, un camion ou une porte qui claque peuvent donner la même secousse.
Pour trancher, le détecteur cherche dans les catalogues officiels un séisme
qui **explique** la secousse.

!!! note "Position du capteur nécessaire"
    Cette recherche n'a lieu que si `--lat` et `--lon` sont donnés. La
    position reste sur l'ordinateur : seule une **plage horaire** est envoyée
    aux catalogues.

## Les catalogues

- **EMSC** (Centre sismologique euro-méditerranéen), interrogé en premier ;
- **USGS** (Institut d'études géologiques des États-Unis), si l'EMSC ne
  répond pas.

Le détecteur demande tous les séismes de magnitude **1,5 ou plus** survenus
entre **2 h avant** et **2 min après** la détection. 2 h, c'est le temps que
mettent les ondes les plus lentes pour arriver d'un séisme aux antipodes.

## Deux conditions pour qu'un séisme soit retenu

### 1. Ses ondes arrivent au bon moment

Un séisme lointain n'est pas ressenti tout de suite : ses ondes voyagent.
Les premières, les **ondes P**, vont à 6 à 13 km/s ; les plus lentes, les
**ondes de surface**, à environ 2,8 km/s. La secousse doit donc commencer
entre l'arrivée des ondes P et celle des ondes de surface, avec une marge.

| Distance du séisme | Arrivée des ondes P | Fenêtre de détection après le séisme |
| --- | --- | --- |
| 100 km | 20 s | 0 à 3,6 min |
| 1 000 km | 2,2 min | 1 à 9 min |
| 5 000 km | 8,3 min | 6,5 à 33 min |
| 10 000 km | 12,8 min | 10,5 à 62 min |
| 20 000 km (antipodes) | 20 min | 17 à 122 min |

Les temps des ondes P viennent du modèle de Terre de référence IASP91.

### 2. Il est assez fort pour être vu à cette distance

Plus un séisme est loin, plus ses ondes sont affaiblies en arrivant. Le
détecteur ne retient que les séismes au-dessus d'une **magnitude minimale**,
qui augmente avec la distance :

![Magnitude minimale retenue selon la distance](../images/seuil_detection_clair.png#only-light)
![Magnitude minimale retenue selon la distance](../images/seuil_detection_sombre.png#only-dark)

<p class="formule">magnitude minimale = 1 + 1,6 × log₁₀(distance / 10 km)</p>

C'est une estimation prudente pour un capteur pédagogique : un séisme de
magnitude 5 à 10 000 km n'a aucune chance d'être vu, mais un séisme de
magnitude 7 au Japon, oui. À ajuster selon la sensibilité réelle du capteur
(voir [`min_detectable_magnitude()`](../reference/detecteur.md#sismo_detecteur.min_detectable_magnitude)).

S'il reste plusieurs candidats, le détecteur garde celui qui dépasse le plus
sa magnitude minimale.

!!! example "Exemple réel du 26/11/2026"
    Dans les deux heures précédant les secousses de 10:10 à 10:20, le séisme
    le plus fort recensé dans le monde était un séisme de **magnitude 5,5 en
    Indonésie**, à 10:08 (heure française), à environ 12 700 km de Paris. Il
    n'a **pas** été retenu :

    - ses ondes P n'arrivent en France qu'à partir de 10:21 environ ;
    - à 12 700 km, il faudrait une magnitude de 6,0 au moins pour le voir.

    Conclusion : ces secousses étaient des vibrations locales.

## Quand la recherche a-t-elle lieu ?

```mermaid
sequenceDiagram
    participant C as Capteur
    participant D as Détecteur
    participant K as Catalogues EMSC / USGS
    C->>D: secousse (STA/LTA ≥ 4)
    D-->>D: alerte « SECOUSSE DÉTECTÉE »
    C->>D: fin (STA/LTA < 1,5)
    D-->>D: alerte de fin + magnitude relative
    loop 1, 3, 7, 15 puis 30 min après la fin
        D->>K: séismes de la plage horaire ?
        K-->>D: liste des séismes
    end
    D-->>D: « SÉISME IDENTIFIÉ » dès qu'un séisme correspond,<br/>sinon « vibration locale probable » après 30 min
```

Les catalogues mettent quelques minutes à publier un séisme : en direct, la
recherche est donc **répétée** 1, 3, 7, 15 et 30 min après la fin de la
secousse. Elle s'arrête dès qu'un séisme correspond. En relecture d'un
fichier, elle est faite une seule fois, immédiatement.

## Ce que le capteur seul ne peut pas savoir

Une station unique ne peut ni localiser un séisme lointain ni mesurer sa
magnitude de Richter. C'est pourquoi la magnitude officielle vient des
catalogues. Le capteur peut quand même donner une
[magnitude relative](magnitude.md), et estimer la vraie magnitude une fois
[étalonné](etalonnage.md).
