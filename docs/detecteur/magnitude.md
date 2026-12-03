# Magnitude

Le détecteur peut donner **trois magnitudes différentes**. Il est important
de ne pas les confondre :

| Magnitude | Quand | D'où elle vient |
| --- | --- | --- |
| **Relative** | pour chaque secousse | calculée par le détecteur : log₁₀(amplitude / bruit de fond) |
| **Officielle** | si un séisme est identifié | catalogue EMSC ou USGS |
| **Estimée par le capteur** | si un séisme est identifié et le capteur [étalonné](etalonnage.md) | formule étalonnée à partir de séismes passés |

## La magnitude relative

<p class="formule">magnitude relative = log₁₀(amplitude max / bruit de fond)</p>

L'échelle de Richter est le logarithme d'une amplitude comparée à une
amplitude de référence. La magnitude relative fait la même chose, en prenant
comme référence le **bruit de fond du capteur** juste avant la secousse :

| Magnitude relative | Amplitude de la secousse |
| --- | --- |
| 0 | au niveau du bruit de fond |
| 0,5 | environ 3 fois le bruit |
| 1 | **10 fois** le bruit |
| 2 | **100 fois** le bruit |

Comme pour Richter, **+1 = une amplitude 10 fois plus grande**.

!!! example "Les secousses du 26/11/2026 au matin"
    Le bruit de fond valait environ 460 unités.

    | Secousses | Amplitude max | Magnitude relative |
    | --- | --- | --- |
    | petites vibrations (10:10 à 10:14) | 1 300 à 2 900 | 0,4 à 0,7 |
    | 10:15:15 | 10 816 | 1,3 |
    | 10:16:59, la plus forte | 24 597 | 1,6 |

!!! warning "Ce n'est pas une magnitude de Richter"
    La magnitude relative ne tient compte ni de la distance de la source, ni du
    mouvement réel du sol. Elle sert à **comparer les secousses entre elles**,
    sur ce capteur. Une porte qui claque à côté du capteur peut avoir une
    magnitude relative plus élevée qu'un vrai séisme lointain.

### Pourquoi pas simplement log₁₀(amplitude) ?

L'amplitude brute de la secousse de 10:16:59 vaut 24 597 : son logarithme
donne **4,4**. Présenté comme une magnitude, ce chiffre ferait croire à un
séisme de magnitude 4,4, ressenti par toute une ville, alors qu'il s'agissait
sans doute de quelqu'un qui touchait la table. Diviser par le bruit de fond
donne une échelle honnête : 0 veut dire « rien de plus que d'habitude ».

## La magnitude officielle

Quand un séisme est identifié, le détecteur affiche la magnitude publiée par
le catalogue, avec son **type** :

| Type | Nom | Utilisation |
| --- | --- | --- |
| `ml` | magnitude locale (Richter) | séismes proches, mesurés par des stations à moins de 600 km |
| `mb` | magnitude des ondes de volume | séismes lointains, à partir des ondes P |
| `ms` | magnitude des ondes de surface | séismes lointains peu profonds |
| `mw` | magnitude de moment | la référence pour les forts séismes, liée à l'énergie réellement libérée |

## Ordres de grandeur

Chaque point de magnitude correspond à une amplitude **10 fois** plus grande
et à une énergie environ **32 fois** plus grande (formule de Gutenberg-Richter :
log₁₀ E = 1,5 M + 4,8, avec E en joules).

| Magnitude | Énergie libérée | Pour comparer |
| --- | --- | --- |
| −2 à −1,5 | 60 à 400 J | quelqu'un qui saute ou cogne la table |
| 0 | 63 kJ | |
| 2 | 63 MJ | à peine ressenti à proximité |
| 4 | 63 GJ | ressenti par tous près de l'épicentre |
| 6 | 63 TJ | séisme destructeur près de l'épicentre |
| 7 | 2 PJ | vu par des sismographes du monde entier |

Un choc sur la table libère donc **100 000 à plusieurs millions de fois**
moins d'énergie qu'un petit séisme à peine ressenti (magnitude 2 à 3).

## La magnitude estimée par le capteur

Une fois [étalonné](etalonnage.md) avec quelques vrais séismes, le capteur
peut estimer lui-même la magnitude d'un séisme identifié, à partir de
l'amplitude mesurée et de la distance. Le détecteur l'affiche alors à côté de
la magnitude officielle, ce qui permet de vérifier l'estimation :

```text
*** SÉISME IDENTIFIÉ ... : magnitude 6.3 mw - NEAR EAST COAST OF HONSHU - à 9600 km ...
Magnitude estimée par le capteur : 6.4 (officielle 6.3, écart +0.1)
```
