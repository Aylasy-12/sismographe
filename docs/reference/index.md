# Référence du code

Ces pages sont générées automatiquement à partir des docstrings des scripts
(style Google : `Args`, `Returns`, `Raises`). Pour les mettre à jour, il
suffit de modifier les docstrings puis de reconstruire le site.

| Page | Script |
| --- | --- |
| [**Détecteur de séismes**](detecteur.md) | `sismo_detecteur.py` |
| [Graphique d'alerte](alerte_graphique.md) | `sismo_alerte_graphique.py` |
| [Étalonnage](etalonnage.md) | `sismo_etalonnage.py` |
| [Corrélation avec les catalogues](correlation.md) | `sismo_correlation.py` |
| [Passerelle avec courbe et CSV](passerelle_courbe_csv.md) | `sismo_serial_mqtt_plot_csv_19_11_26.py` |
| [Passerelle légère](passerelle.md) | `sismo_serial_mqtt_19_11_26.py` |
| [Passerelle configurée par JSON](py_mqtt_usb.md) | `py_mqtt_usb.py` |

Seules les fonctions importantes de chaque script sont présentées. Les autres
(lecture des options, fermeture du port, callbacks secondaires...) sont
documentées directement dans le code.

Les méthodes dont le nom commence par `_` (comme `_serial_loop`) sont
internes : on ne les appelle pas soi-même, mais elles montrent le
fonctionnement. Cliquez sur « Code source » sous chaque fonction pour voir son
code.
