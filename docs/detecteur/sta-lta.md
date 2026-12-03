# Détecter une secousse : la méthode STA/LTA

## L'idée

Un capteur n'est jamais parfaitement immobile : il y a toujours un **bruit de
fond** (vibrations du bâtiment, électronique). Une secousse, c'est un moment
où le signal devient nettement plus fort que ce bruit habituel.

La méthode STA/LTA, utilisée par les réseaux sismologiques, compare deux
moyennes de l'énergie du signal :

- **STA** (*short term average*) sur **1 s** : ce qui se passe maintenant ;
- **LTA** (*long term average*) sur **30 s** : le bruit de fond habituel.

<p class="formule">rapport STA/LTA = énergie de la dernière seconde / énergie habituelle</p>

Quand tout est calme, le rapport reste autour de 1. Une secousse le fait
monter brusquement.

## Une vraie secousse

![Signal et rapport STA/LTA pendant la secousse du 26/11/2026 à 10:14:03](../images/secousse_sta_lta_clair.png#only-light)
![Signal et rapport STA/LTA pendant la secousse du 26/11/2026 à 10:14:03](../images/secousse_sta_lta_sombre.png#only-dark)

- **En haut**, le signal du capteur, ligne de base retirée. Hors secousse, il
  varie déjà d'environ ±1 000 unités : c'est le bruit de fond. À 0 s, un choc
  plus fort atteint 2 851.
- **En bas**, le rapport STA/LTA. Il dépasse **4** à 0 s : la secousse
  commence. Il retombe sous **1,5** après 15 s : la secousse est terminée.
- Vers 37 s et 42 s, le rapport repasse au-dessus de 4 : ce sont **deux autres
  secousses**, très courtes (2 à 3 s), détectées à 10:14:40 et 10:14:45.
- Avant 0 s, le rapport frôle 4 sans l'atteindre : rien n'est signalé. Le
  seuil de 4 est un compromis entre sensibilité et fausses alertes.

## Le calcul, mesure par mesure

Pour chaque mesure reçue (environ 19 par seconde), le détecteur :

1. **Retire la ligne de base.** Le capteur ne donne pas 0 au repos, mais une
   valeur autour de 32 400 qui dérive lentement (température...). La ligne de
   base est la moyenne des mesures sur environ 60 s. On garde
   x = mesure − ligne de base.
2. **Calcule l'énergie** x², toujours positive : une oscillation vers le haut
   ou vers le bas compte de la même façon.
3. **Met à jour les deux moyennes** de cette énergie : STA sur 1 s, LTA sur
   30 s.
4. **Compare** : rapport = STA / LTA.
    - La secousse **commence** quand le rapport atteint **4** (`--trigger`).
    - Elle **se termine** quand il redescend sous **1,5** (`--detrigger`), ou
      au bout de 10 min au maximum.

!!! info "Pourquoi 4 ? Énergie et amplitude"
    Le rapport compare des **énergies**, c'est-à-dire des amplitudes au carré.
    Un rapport de 4 correspond à une amplitude **2 fois** plus grande que le
    bruit de fond (√4 = 2), et le seuil de fin de 1,5 à 1,22 fois.

### Des moyennes « glissantes exponentielles »

Plutôt que de garder en mémoire les 30 dernières secondes de mesures, chaque
moyenne est mise à jour avec une petite fraction de la nouvelle valeur :

<p class="formule">nouvelle moyenne = ancienne moyenne + α × (nouvelle énergie − ancienne moyenne)</p>

avec α = 1 − e<sup>−Δt/τ</sup>, où Δt est l'intervalle entre deux mesures
(environ 0,053 s) et τ la durée de la moyenne. Pour le STA (τ = 1 s), chaque
mesure compte pour **5 %** ; pour le LTA (τ = 30 s), pour **0,18 %**. Les
mesures anciennes s'effacent progressivement, sans calcul lourd.

### Trois précautions

- **Préchauffage** : pendant les 30 premières secondes, le bruit de fond n'est
  pas encore connu. Aucune secousse n'est détectée.
- **Bruit de fond gelé pendant une secousse** : sinon, la secousse ferait
  monter le LTA, le rapport baisserait, et une longue secousse finirait par
  « disparaître » d'elle-même.
- **Bruit minimal** : le LTA ne descend jamais sous 1, pour éviter une division
  par presque zéro (et une fausse alerte) sur un signal parfaitement plat.

## Régler la sensibilité

| Option | Défaut | Effet si on l'augmente |
| --- | --- | --- |
| `--trigger` | `4` | Moins sensible : moins de fausses alertes, mais les petites secousses sont manquées |
| `--detrigger` | `1.5` | Les secousses se terminent plus tôt (doit rester inférieur à `--trigger`) |
| `--sta` | `1` s | Réagit moins aux chocs très brefs |
| `--lta` | `30` s | Bruit de fond plus stable, préchauffage plus long |

Si le capteur est posé sur une table souvent touchée, essayez `--trigger 6`
ou `--trigger 8`. Le mieux reste de le poser au sol, loin des portes et des
passages.

Le code correspondant est
[`StaLtaDetector.process()`](../reference/detecteur.md#sismo_detecteur.StaLtaDetector.process).
