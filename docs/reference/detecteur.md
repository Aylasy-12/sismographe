# Détecteur de séismes

Script : `sismo_detecteur.py`. Seules les fonctions importantes sont
présentées ici, regroupées par étape ; les autres sont documentées dans le
code.

::: sismo_detecteur
    options:
      show_root_heading: false
      show_root_toc_entry: false
      members: false

## Détecter une secousse

Expliqué dans [Détecter une secousse](../detecteur/sta-lta.md).

::: sismo_detecteur.StaLtaDetector
    options:
      heading_level: 3
      members:
        - process

## Mesurer la secousse

Expliqué dans [Magnitude](../detecteur/magnitude.md).

::: sismo_detecteur.relative_magnitude
    options:
      heading_level: 3

::: sismo_detecteur.sensor_magnitude
    options:
      heading_level: 3

## Identifier le séisme

Expliqué dans [Identifier le séisme](../detecteur/identification.md).

::: sismo_detecteur.arrival_window_s
    options:
      heading_level: 3

::: sismo_detecteur.min_detectable_magnitude
    options:
      heading_level: 3

::: sismo_detecteur.find_matching_quake
    options:
      heading_level: 3

::: sismo_detecteur.fetch_quakes
    options:
      heading_level: 3

::: sismo_detecteur.CatalogMatcher
    options:
      heading_level: 3
      members:
        - search_later

## Relire un enregistrement

::: sismo_detecteur.replay_file
    options:
      heading_level: 3
