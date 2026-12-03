# Alertes et journal

Chaque événement est signalé de trois façons : dans la **console**, sur
**MQTT** (pour un tableau de bord ou une autre application) et dans le
**journal** `evenements.csv`.

## Les quatre types d'événements

| Type | Quand | Console | MQTT | Journal |
| --- | --- | --- | --- | --- |
| `debut` | une secousse commence | `SECOUSSE DÉTECTÉE` | oui | non |
| `detection` | la secousse est terminée | `Fin de la secousse` | oui | oui |
| `seisme` | un séisme catalogué correspond | `SÉISME IDENTIFIÉ` | oui | oui |
| `locale` | aucun séisme ne correspond (après 30 min) | `vibration locale probable` | oui | oui |

## Console

```text
[WARNING] === SECOUSSE DÉTECTÉE (26/11/2026 10:14:03) - rapport STA/LTA 4.2 ===
[WARNING] Fin de la secousse du 26/11/2026 10:14:03 : durée 15.1 s, amplitude max 2851,
          rapport STA/LTA max 14.9, magnitude relative 0.7 (...)
[INFO] Aucun séisme catalogué ne correspond à la secousse du 26/11/2026 10:14:03 :
       vibration locale probable (porte, passage, travaux, véhicule...).
```

Pour un séisme identifié (exemple) :

```text
[WARNING] *** SÉISME IDENTIFIÉ pour la secousse du 06/12/2026 10:00:00 : magnitude 6.3 mw -
          NEAR EAST COAST OF HONSHU - à 9600 km - profondeur 30 km - heure d'origine 09:50:00
          (source EMSC) ***
```

S'y ajoutent un **message d'état chaque minute** (mesures reçues, débit,
rapport STA/LTA actuel) et un **avertissement** si aucune mesure n'arrive
pendant 30 s (passerelle arrêtée ?).

## Alertes MQTT

Les alertes sont publiées en JSON sur le topic `<topic>/alerte`, par défaut
`FABLAB_21_22/irem/sismo/alerte`.

=== "debut"

    ```json
    {"type": "debut", "debut": "2026-11-26T10:14:03+01:00", "rapport_sta_lta": 4.2}
    ```

=== "detection"

    ```json
    {"type": "detection", "debut": "2026-11-26T10:14:03+01:00", "duree_s": 15.1,
     "amplitude_max": 2851, "rapport_sta_lta_max": 14.9, "magnitude_relative": 0.7}
    ```

=== "seisme"

    ```json
    {"type": "seisme", "debut": "2026-12-06T10:00:00+01:00", "amplitude_max": 500,
     "magnitude": 6.3, "type_magnitude": "mw", "region": "NEAR EAST COAST OF HONSHU",
     "distance_km": 9600, "profondeur_km": 30,
     "heure_origine_utc": "2026-12-06T08:50:00+00:00", "source": "EMSC"}
    ```

    Si le capteur est [étalonné](etalonnage.md), un champ
    `"magnitude_capteur"` s'ajoute avec la magnitude qu'il estime.

=== "locale"

    ```json
    {"type": "locale", "debut": "2026-11-26T10:14:03+01:00"}
    ```

Le champ `debut` relie entre elles les alertes d'une même secousse.

## Journal `evenements.csv`

Une ligne par événement `detection`, `seisme` ou `locale`, avec le séparateur
`;`. Les colonnes qui ne concernent pas le type de ligne restent vides.

| Colonne | Contenu |
| --- | --- |
| `type` | `detection`, `seisme` ou `locale` |
| `debut` | heure de début de la secousse (ISO 8601) |
| `duree_s` | durée (s) |
| `amplitude_max` | amplitude maximale, en unités du capteur, par rapport à la ligne de base |
| `rapport_sta_lta_max` | rapport STA/LTA maximal |
| `magnitude`, `type_magnitude` | magnitude officielle et son type (`mb`, `ml`, `mw`...) |
| `region` | région du séisme |
| `distance_km`, `profondeur_km` | distance au capteur et profondeur du foyer |
| `heure_origine_utc` | heure d'origine du séisme (UTC) |
| `source` | catalogue : `EMSC` ou `USGS` |
| `magnitude_relative` | [magnitude relative](magnitude.md#la-magnitude-relative) de la secousse |

Le journal s'ouvre directement dans un tableur (choisir le séparateur `;`).
Un journal créé par une version précédente du détecteur reçoit
automatiquement les nouvelles colonnes, vides pour les anciennes lignes.
Les lignes `seisme` servent aussi à l'[étalonnage](etalonnage.md).
