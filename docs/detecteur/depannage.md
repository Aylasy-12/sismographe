# Dépannage

## « 0 mesures reçues » ou « Aucune mesure reçue depuis 30 s »

```text
[WARNING] Aucune mesure reçue depuis 30 s : la passerelle est-elle lancée ?
[INFO] En écoute (préchauffage) : 0 mesures reçues, 0.0 mesures/s, ...
```

Le détecteur est connecté, mais personne ne publie de mesures.

1. **La passerelle tourne-t-elle ?** Il faut deux programmes en même temps :
   la passerelle dans un terminal, le détecteur dans un autre.
2. **La passerelle a-t-elle ouvert le port série ?** Son terminal doit
   afficher `Port série 'COM5' ouvert`. Sinon, vérifiez le câble USB et la
   liste des ports :

    ```bash
    python sismo_serial_mqtt_plot_csv_19_11_26.py --list-ports
    ```

3. **Même topic des deux côtés ?** Si `--topic` a été changé pour l'un, il
   faut le changer pour l'autre.

## « certificate has expired » à la connexion MQTT

Le magasin de certificats de Windows peut contenir un vieux certificat
Let's Encrypt expiré, qui fait refuser le serveur. Les scripts utilisent les
certificats à jour du paquet `certifi` : vérifiez qu'il est installé.

```bash
pip install certifi
```

## Trop de fausses alertes

Le capteur est sensible : pas, portes, table touchée...

- Posez-le **au sol**, loin des portes et des passages.
- Rendez le détecteur moins sensible : `--trigger 6` ou `--trigger 8`.
- Regardez la [magnitude relative](magnitude.md#la-magnitude-relative) : les
  petites vibrations restent sous 1.

Les fausses alertes ne sont pas graves : sans séisme correspondant, elles
finissent en « vibration locale probable ».

## Pas de magnitude officielle

| Message | Cause | Solution |
| --- | --- | --- |
| `Position du capteur inconnue` | `--lat` / `--lon` absents | les ajouter |
| `Recherche de magnitude désactivée` | `--no-catalog` | le retirer |
| `trop récente : les catalogues ne l'ont peut-être pas encore publiée` | relecture d'une secousse de moins de 30 min | relire plus tard |
| `Fichier sans heures réelles` | ancien CSV sans colonne `date_heure` | impossible pour ce fichier |
| `Catalogues injoignables` | pas d'Internet | le détecteur réessaie tout seul |

## Rien n'est détecté pendant 30 s au démarrage

C'est le **préchauffage** : le détecteur apprend le bruit de fond. Le message
d'état indique `préchauffage`, puis `prêt`.

## Chaque secousse apparaît deux fois

Deux détecteurs tournent en même temps. Fermez-en un (`Ctrl+C`).

## « --detrigger doit être inférieur à --trigger »

Le seuil de fin doit être plus bas que le seuil de début, sinon une secousse
se terminerait aussitôt commencée.
