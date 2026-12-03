---
hide:
  - navigation
  - toc
---

<div class="pres" markdown>

<p class="pres-surtitre">Projet FabLab / IREM · Nice</p>

# Un sismographe qui reconnaît les séismes

<p class="pres-sous-titre">Détecter · Mesurer · Vérifier</p>

--8<-- "includes/sismogramme.html"

<p class="pres-legende">Le vrai signal de notre capteur pendant une secousse, le 26/11/2026</p>

??? tip "Avant de commencer (pour moi)"
    - [ ] Carte branchée en USB.
    - [ ] `.\lancer 7` testé : la courbe bouge et un coup sur la table déclenche
      le bandeau rouge.
    - [ ] Démo de secours prête : `.\lancer 5` (marche sans carte et sans Internet).
    - [ ] Cette page ouverte en plein écran (++f11++) sur le vidéoprojecteur,
      en mode clair.
    - [ ] Vue présentateur ouverte sur mon écran (++v++).

    **Touches :** ++arrow-right++ ou ++space++ partie suivante,
    ++arrow-left++ partie précédente, ++v++ vue présentateur (notes, chrono,
    partie suivante), ++c++ chronomètre sur cette page.
    Le chronomètre démarre au premier passage à la partie 1.

## 1. Un capteur sent tout… même la table

<div class="pres-chiffres" markdown>
<div markdown>**1887**<br>séisme ligure, ressenti à Nice<br>environ 600 morts</div>
<div markdown>**Zone 4**<br>la plus forte sismicité<br>de France métropolitaine</div>
</div>

<p class="pres-question">Le capteur bouge.<br>Séisme… ou quelqu'un qui tape sur la table ?</p>

<div class="pres-etapes" markdown>
<div markdown>**Détecter**<br>la secousse en direct</div>
<div markdown>**Mesurer**<br>sa force</div>
<div markdown>**Vérifier**<br>dans les catalogues officiels</div>
</div>

??? note "À dire · 0:00 → 1:30"
    Nice est dans la zone la plus sismique de France métropolitaine. Le 23
    février 1887, un séisme en mer Ligure a fait environ 600 morts et des
    dégâts jusqu'à Nice et Menton. Mesurer les séismes ici a donc du sens.

    Mais un capteur très sensible réagit à tout : un vrai séisme, une porte qui
    claque, quelqu'un qui marche. Notre programme fait le tri tout seul, en
    trois étapes : détecter la secousse, mesurer sa force, puis vérifier dans
    les catalogues des sismologues si un vrai séisme peut l'expliquer.

## 2. Du capteur à l'alerte

--8<-- "includes/chaine.html"

<!-- Photo du montage : déposer docs/images/montage.jpg puis retirer les marques de commentaire.
![Le capteur et la carte Arduino](images/montage.jpg){ .pres-photo }
-->

<div class="pres-etapes" markdown>
<div markdown>**19**<br>mesures par seconde</div>
<div markdown>**2**<br>programmes Python</div>
<div markdown>**∞**<br>ordinateurs peuvent écouter</div>
</div>

??? note "À dire · 1:30 → 3:00"
    La carte Arduino lit le capteur et envoie 19 mesures par seconde par câble
    USB. Au repos, elle ne donne pas 0 mais une valeur autour de 32 900, qui
    dérive lentement avec la température : le programme retire cette « ligne
    de base » pour ne garder que les mouvements.

    On a séparé le travail en deux programmes. La passerelle lit la carte,
    enregistre les mesures dans un fichier et les publie sur Internet avec
    MQTT, le protocole des objets connectés. Le détecteur s'y abonne : il peut
    tourner sur n'importe quel ordinateur, et plusieurs ordinateurs peuvent
    écouter le même capteur en même temps.

## 3. Démonstration en direct

<p class="pres-question">Je tape sur la table…</p>

![Le graphique d'alerte pendant une secousse](images/alerte_graphique.png)

??? note "À faire · 3:00 → 5:00"
    1. Lancer `.\lancer 7` (ou `.\lancer 5` si la carte ne répond pas).
    2. Montrer la courbe au calme : « le capteur ne bouge presque pas ».
    3. Attendre 30 s, le temps de mesurer le bruit de fond. En attendant,
       expliquer les deux courbes : en haut le signal, en bas le rapport STA/LTA.
    4. Taper sur la table : le bandeau rouge « SECOUSSE DÉTECTÉE » apparaît
       avec un bip.
    5. Montrer en bas le verdict : « aucun séisme catalogué : vibration locale
       probable ».
    6. Taper plus fort : la magnitude relative augmente.

    Si rien ne marche : rester sur l'image, prise pendant une vraie démo le 26/11.

## 4. Une secousse, c'est 4 fois plus d'énergie que d'habitude

<p class="formule">STA/LTA = énergie sur 1 s ÷ énergie sur 30 s</p>

<div class="pres-etapes" markdown>
<div markdown>**≈ 1**<br>tout est calme</div>
<div markdown>**≥ 4**<br>la secousse commence</div>
<div markdown>**< 1,5**<br>la secousse est finie</div>
</div>

![Signal et rapport STA/LTA pendant une vraie secousse](images/secousse_sta_lta_clair.png#only-light)
![Signal et rapport STA/LTA pendant une vraie secousse](images/secousse_sta_lta_sombre.png#only-dark)

??? note "À dire · 5:00 → 7:00"
    Un seuil fixe ne marche pas, car le bruit change tout le temps. C'est comme
    entendre quelqu'un parler : dans une pièce calme, un murmure se remarque ;
    dans une cantine, il faut crier. Un seuil fixe donnerait trop de fausses
    alertes le jour, ou raterait tout la nuit.

    La méthode STA/LTA, celle des vrais réseaux sismologiques, compare la
    dernière seconde (STA, moyenne courte) aux 30 dernières (LTA, moyenne
    longue, le bruit de fond). Au calme, le rapport vaut environ 1.

    Sur la figure, une vraie secousse du 26/11 : le rapport dépasse 4, l'alerte
    part ; il redescend sous 1,5 au bout de 15 s, la secousse est finie. Juste
    avant, il frôle 4 sans l'atteindre : pas d'alerte. Le seuil de fin est plus
    bas pour qu'une même secousse ne soit pas coupée en morceaux.

## 5. +1 de magnitude = 10 fois plus fort

<p class="formule">magnitude relative = log₁₀(amplitude max ÷ bruit de fond)</p>

<div class="pres-etapes" markdown>
<div markdown>**0**<br>le bruit de fond</div>
<div markdown>**1**<br>10 fois le bruit</div>
<div markdown>**2**<br>100 fois le bruit</div>
</div>

![Les secousses détectées le 26/11 et leur magnitude relative](images/secousses_26-11_clair.png#only-light)
![Les secousses détectées le 26/11 et leur magnitude relative](images/secousses_26-11_sombre.png#only-dark)

??? note "À dire · 7:00 → 8:30"
    Pour la force, on fait comme Richter : on prend le logarithme de
    l'amplitude, comparée ici au bruit de fond. Chaque point de plus veut dire
    une secousse 10 fois plus forte.

    Exemple, la secousse de la partie 4 : 2 851 divisé par un bruit de 513, ça
    fait 5,6. Le logarithme de 5,6 vaut 0,7.

    Le graphique montre une vraie séance d'essai : 28 secousses en 19 minutes,
    en tapant plus ou moins fort. La plus forte atteint 1,6, soit environ 40
    fois le bruit de fond.

    Attention : ce n'est pas une vraie magnitude de Richter. Elle ne tient pas
    compte de la distance : une porte qui claque à côté du capteur peut avoir
    une magnitude relative plus grande qu'un vrai séisme lointain. Elle sert à
    comparer les secousses entre elles.

## 6. Un vrai séisme doit arriver au bon moment, et assez fort

<div class="pres-etapes" markdown>
<div markdown>**Au bon moment**<br>les ondes voyagent :<br>20 s pour 100 km,<br>13 min pour 10 000 km</div>
<div markdown>**Assez fort**<br>plus il est loin,<br>plus il doit être puissant :<br>magnitude 5,8 à 10 000 km</div>
</div>

![18 minutes d'enregistrement le 3/12 comparées aux séismes du monde entier](images/correlation_2026-12-03_clair.png#only-light)
![18 minutes d'enregistrement le 3/12 comparées aux séismes du monde entier](images/correlation_2026-12-03_sombre.png#only-dark)

!!! example "Le 3/12 à 11 h 17 : une coïncidence troublante"
    Les ondes d'un séisme au **Chili** (magnitude 2,7) arrivent à 11 h 17 min 47 s,
    et le capteur détecte une secousse **7 secondes plus tard**. Mais à
    10&nbsp;600 km, il aurait fallu une magnitude 5,8. **Verdict : coïncidence,
    vibration locale.**

??? note "À dire · 8:30 → 10:30"
    Le capteur seul ne sait pas d'où vient la secousse : il faut au moins trois
    stations pour localiser un séisme. On interroge donc les catalogues
    officiels sur Internet, l'EMSC (européen) et l'USGS (américain).

    Un séisme lointain ne compte que si ses ondes ont eu le temps d'arriver :
    les premières, les ondes P, mettent 20 s pour 100 km, et 13 min pour
    10 000 km. Il faut aussi qu'il soit assez fort : plus il est loin, plus la
    magnitude minimale est élevée.

    La figure : on a enregistré 18 minutes ce matin (le 3/12). En haut, le
    signal et les 17 secousses détectées, en gris. En bas, les séismes du
    monde entier dont les ondes sont arrivées à Nice pendant ce temps, avec
    les lignes orange au moment de leur arrivée. Aucun n'était assez fort : il
    leur manquait au moins 2,4 points de magnitude, soit des ondes plus de
    200 fois trop faibles.

    Le piège : à 11 h 17, une secousse tombe 7 secondes après l'arrivée des
    ondes d'un séisme au Chili. Le bon moment ne suffit pas : ce séisme était
    beaucoup trop faible pour être ressenti à 10 600 km. C'est pour ça que le
    programme vérifie les deux conditions.

    Les catalogues mettent quelques minutes à publier un séisme : en direct,
    le programme réessaie 1, 3, 7, 15 et 30 min après la secousse.

## 7. Cinq vrais séismes suffiront pour étalonner le capteur

<p class="formule">M = log₁₀(A) + 1,66 × log₁₀(Δ) + C</p>

<div class="pres-etapes pres-etapes-4" markdown>
<div markdown>**M**<br>magnitude officielle<br>(catalogue)</div>
<div markdown>**A**<br>amplitude mesurée<br>par le capteur</div>
<div markdown>**Δ**<br>distance<br>du séisme</div>
<div markdown>**C**<br>la seule inconnue,<br>propre à ce capteur</div>
</div>

!!! example "Exemple"
    **On apprend :** magnitude 6,0 à 5 000 km, amplitude 800 → **C = 0,35**<br>
    **On estime :** séisme à 9 000 km, amplitude 300 → **M ≈ 6,0**

??? note "À dire · 10:30 → 11:45"
    Le capteur donne des unités brutes : il ne sait pas à quel mouvement du sol
    elles correspondent. Pour qu'il donne une vraie magnitude, on le compare à
    de vrais séismes.

    C'est la formule de la magnitude des ondes de surface, utilisée par les
    sismologues. Pour chaque séisme identifié, on connaît M (catalogue), A
    (capteur) et Δ (distance) : on en déduit C, et on fait la moyenne. Ensuite,
    pour un nouveau séisme, on connaît A et Δ, et la formule donne M.

    Le programme d'étalonnage est prêt. Il y a 10 à 15 séismes de magnitude 6
    ou plus par mois dans le monde : quelques semaines d'enregistrement
    devraient suffire, si le capteur est assez sensible pour les voir.

## 8. Ce qui nous a résisté

| Problème | Cause | Solution |
|---|---|---|
| La carte n'était pas détectée | câble USB défectueux | changer le câble |
| Le port changeait (COM7, puis COM5) | Windows renumérote les ports | détection automatique du port |
| « certificate has expired » | vieux certificat dans Windows | certificats à jour (certifi) |
| Un coup sur la table donnait « magnitude 4 » | log₁₀ de l'amplitude brute | comparer au bruit de fond |

??? note "À dire · 11:45 → 13:00"
    Le projet n'a pas marché du premier coup. La carte n'apparaissait pas :
    c'était le câble. Ensuite, Windows a changé le numéro du port, donc le
    programme le cherche maintenant tout seul. La connexion au serveur a été
    refusée à cause d'un certificat de sécurité périmé sur le PC.

    Le plus intéressant : notre première magnitude donnait environ 4 pour un
    simple coup sur la table, comme un vrai séisme ! On a compris qu'il fallait
    comparer l'amplitude au bruit de fond. D'où la magnitude relative.

## 9. Ça marche, et ce n'est qu'un début

<div class="pres-chiffres pres-chiffres-3" markdown>
<div markdown>**71**<br>secousses détectées<br>en 3 séances d'essai</div>
<div markdown>**19**<br>mesures par seconde<br>analysées en direct</div>
<div markdown>**2**<br>catalogues officiels<br>consultés (EMSC, USGS)</div>
</div>

<div class="pres-etapes" markdown>
<div markdown>**Limites**<br>un seul capteur,<br>pas encore de vrai séisme</div>
<div markdown>**Suite**<br>Raspberry Pi jour et nuit,<br>plusieurs capteurs</div>
</div>

<p class="pres-question">Merci ! Des questions ?</p>

??? note "À dire · 13:00 → 14:00, puis questions"
    Pour résumer : notre système détecte les secousses en direct, mesure leur
    force et vérifie s'il s'agit d'un vrai séisme. En tout, 71 secousses
    détectées en 3 séances d'essai, toutes vérifiées dans les catalogues :
    aucune ne correspondait à un séisme.

    Ses limites : un seul capteur ne peut pas localiser un séisme, et aucun
    vrai séisme n'a encore été capté, donc l'étalonnage attend. La suite :
    laisser tourner le capteur en continu sur un Raspberry Pi, et en installer
    d'autres pour pouvoir localiser.

??? question "Questions possibles (pour moi)"
    **Peut-on prévoir un séisme ?** Non. On détecte les ondes une fois le
    séisme produit. Personne ne sait prévoir les séismes.

    **Pourquoi un seuil de 4 ?** C'est un compromis : plus bas, trop de fausses
    alertes ; plus haut, on rate les petites secousses. Les réseaux
    sismologiques utilisent des valeurs proches.

    **Pourquoi 30 s pour le bruit de fond ?** Assez long pour qu'une secousse ne
    le fasse pas monter tout de suite, assez court pour suivre les changements
    de bruit dans la journée.

    **Le capteur peut-il voir un séisme au Japon ?** Seulement s'il est très
    fort : il faut environ magnitude 6 à 10 000 km (partie 6).

    **Pourquoi MQTT ?** C'est un protocole léger, fait pour les objets
    connectés. Plusieurs ordinateurs peuvent écouter le même capteur.

    **Quelle différence avec un vrai sismomètre ?** Un vrai sismomètre est
    étalonné : on sait à quel mouvement du sol correspond chaque valeur. Il
    fait aussi partie d'un réseau de stations.

</div>
