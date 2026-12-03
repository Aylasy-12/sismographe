# Sismographe pédagogique

Un capteur sur carte Arduino envoie environ 19 mesures par seconde. Des
programmes Python les publient sur MQTT, **détectent les secousses** (méthode
STA/LTA), **mesurent leur force** (magnitude relative) et **vérifient** dans les
catalogues officiels EMSC / USGS si un vrai séisme peut les expliquer.

Projet FabLab / IREM, capteur installé à Nice.

## Démarrage rapide (Windows)

Double-cliquer sur `lancer.bat`, ou dans un terminal :

```powershell
.\lancer 1    # passerelle + détecteur
.\lancer 7    # démo en direct : passerelle + graphique d'alerte
.\lancer 5    # démo sans carte : rejoue l'enregistrement du 26/11
.\lancer 6    # site de documentation et présentation (http://localhost:8000)
.\lancer 8    # compare le dernier enregistrement aux séismes du monde
```

Le lanceur utilise Python d'Anaconda (`%USERPROFILE%\anaconda3`). Dépendances :
`pyserial`, `paho-mqtt`, `certifi`, `matplotlib`, et `zensical` pour le site.

## Contenu

| Fichier | Rôle |
| --- | --- |
| `sismo_serial_mqtt_plot_csv_19_11_26.py` | Passerelle : port série → MQTT, courbe en direct, enregistrement CSV |
| `sismo_serial_mqtt_19_11_26.py` | Passerelle légère (sans courbe ni CSV), pour Raspberry Pi |
| `py_mqtt_usb.py` | Passerelle configurée par JSON (`arduino_mqtt_data.json.example`) |
| `sismo_detecteur.py` | Détection STA/LTA, magnitude relative, identification dans les catalogues |
| `sismo_alerte_graphique.py` | Graphique d'alerte (bandeau rouge, bip) en direct ou en relecture |
| `sismo_correlation.py` | Compare un enregistrement à tous les séismes du monde de la période |
| `sismo_etalonnage.py` | Étalonne le capteur à partir de séismes identifiés |
| `figures_presentation.py` | Régénère les figures de la présentation |
| `donnees_*.csv`, `evenements.csv` | Enregistrements du capteur et journal des secousses |
| `docs/`, `zensical.toml` | Site de documentation et page de présentation |

Le détail est dans [lisez-moi.md](lisez-moi.md) et sur le site :
`zensical serve`, puis http://localhost:8000.
