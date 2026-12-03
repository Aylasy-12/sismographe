# Étalonnage

Le capteur mesure des amplitudes en **unités brutes**, sans lien connu avec
le mouvement réel du sol : il ne peut donc pas calculer seul une magnitude.
L'étalonnage consiste à comparer ses mesures aux magnitudes officielles de
séismes déjà identifiés, pour qu'il puisse ensuite estimer lui-même la
magnitude des suivants.

## Le principe

On part de la formule de la magnitude des ondes de surface (Ms), où une
constante **C** remplace l'étalonnage inconnu du capteur :

<p class="formule">M = log₁₀(A) + 1,66 × log₁₀(Δ) + C</p>

- **A** : amplitude mesurée par le capteur (unités brutes) ;
- **Δ** : distance du séisme, en degrés (1° ≈ 111 km) ;
- **C** : la seule inconnue, propre à *ce* capteur.

Pour chaque séisme identifié, on connaît M (catalogue), A (capteur) et Δ, d'où
une valeur de C. L'étalonnage retenu est la **moyenne** de ces valeurs.

!!! example "Exemple"
    Un séisme de magnitude 6,0 à 5 000 km (45°) donne une amplitude de 800 :
    C = 6,0 − log₁₀(800) − 1,66 × log₁₀(45) = 6,0 − 2,90 − 2,74 = **0,35**.

    Plus tard, un séisme à 9 000 km (81°) donne une amplitude de 300. Le
    capteur estime : M = 2,48 + 3,17 + 0,35 = **6,0**.

## En pratique

1. Laisser tourner la passerelle et le détecteur **avec la vraie position du
   capteur** (`--lat`, `--lon`). À chaque séisme identifié, le détecteur écrit
   dans `evenements.csv` l'amplitude mesurée, la magnitude officielle et la
   distance.
2. Quand quelques séismes ont été identifiés, lancer l'étalonnage :

    ```bash
    python sismo_etalonnage.py
    ```

    Le script affiche chaque séisme avec la magnitude que le capteur aurait
    estimée, la précision obtenue, et enregistre le résultat dans
    `etalonnage.json`.

3. Relancer le détecteur : il charge `etalonnage.json` et affiche, pour chaque
   nouveau séisme, la magnitude estimée par le capteur à côté de la magnitude
   officielle.

    ```text
    *** SÉISME IDENTIFIÉ ... : magnitude 6.3 mw - NEAR EAST COAST OF HONSHU - à 9600 km ...
    Magnitude estimée par le capteur : 6.4 (officielle 6.3, écart +0.1)
    ```

Il faut compter environ **5 séismes** pour un étalonnage fiable. Il y a 10 à 15
séismes de magnitude 6 ou plus par mois dans le monde : quelques semaines
d'enregistrement suffisent, si le capteur est assez sensible pour les voir.

## Démonstration

Tant qu'aucun séisme réel n'a été enregistré, le mode `--demo` montre la
méthode sur 8 séismes **simulés**, générés avec une constante cachée C = 0,35
et un bruit de mesure :

```bash
python sismo_etalonnage.py --demo
```

```text
Étalonnage : M = log10(A) + 1.66 × log10(Δ en degrés) + 0.35
Précision attendue sur un nouveau séisme : ±0.3 en magnitude (validation croisée)
La constante retrouvée (0.35) est proche de la constante cachée (0.35).
```

## Mesurer la précision : la validation croisée

Pour savoir si l'étalonnage est bon, on ne peut pas le tester sur les séismes
qui ont servi à le calculer : le résultat serait trop optimiste. Le script
estime donc chaque séisme avec un étalonnage calculé **sans lui** (« leave-one-out »).
La moyenne de ces écarts donne la précision à attendre sur un nouveau séisme,
sans doute de l'ordre de ±0,5 en magnitude pour un capteur pédagogique.

## Options

| Option | Défaut | Description |
| --- | --- | --- |
| `--events-csv` | `evenements.csv` | Journal du détecteur à lire |
| `--sortie` | `etalonnage.json` | Fichier d'étalonnage à écrire |
| `--ajuster-distance` | désactivé | Ajuste aussi le coefficient 1,66 (au moins 6 séismes), utile si beaucoup de séismes sont à moins de 2 000 km |
| `--demo` | désactivé | Démonstration sur des séismes simulés (n'écrit aucun fichier) |

Côté détecteur, l'option `--etalonnage` choisit un autre fichier que
`etalonnage.json`.

## Limites

- La formule officielle vaut pour des séismes entre **2 000 et 18 000 km**
  environ. Pour des séismes plus proches, `--ajuster-distance` corrige le
  coefficient de distance à partir des données.
- Même étalonné, le capteur a besoin de la **distance** du séisme, qui vient
  toujours du catalogue : une station seule ne peut pas localiser précisément
  un séisme lointain.
- Les secousses locales (table, porte, pas) n'ont pas de magnitude au sens de
  Richter : l'étalonnage ne s'applique qu'aux vrais séismes.

Le code correspondant est dans la [référence de l'étalonnage](../reference/etalonnage.md).
