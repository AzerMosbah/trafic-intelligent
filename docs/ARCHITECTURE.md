# Architecture

## Vue d'ensemble

```
                ┌──────────────────────────────────────────────────────────────┐
 caméra         │  src/acquisition/video.py                                    │
 fichier/RTSP ──►  frames + horodatage = start_time + index / fps              │
                └───────────────┬──────────────────────────────────────────────┘
                                │
                ┌───────────────▼──────────────────────────────────────────────┐
                │  src/detection/                                              │
                │   tracker.py      YOLOv8n + ByteTrack (classes 2 et 7)        │
                │   line_counter.py franchissement de ligne (intersection)      │
                │   pipeline.py     écrit les passages + heartbeat video_runs   │
                └───────────────┬──────────────────────────────────────────────┘
                                │
        ┌───────────────────────▼──────────────────────────────────────┐
        │ PostgreSQL / SQLite                                          │
        │   cameras, video_runs, passages, profil_reference,           │
        │   calibrations, flux_fenetre, alertes, detector_state        │
        └───────────────────────┬──────────────────────────────────────┘
                                │
                ┌───────────────▼──────────────────────────────────────────────┐
                │  src/aggregation/flow.py                                     │
                │   débit par fenêtre tumbling de 5 min, statut des données     │
                │   référence calibrée, écart, stockage dans flux_fenetre       │
                └───────────────┬──────────────────────────────────────────────┘
                                │
                ┌───────────────▼──────────────────────────────────────────────┐
                │  src/anomaly/                                                │
                │   gap.py       écart relatif, gestion des références absentes │
                │   detector.py  règle n fenêtres + hystérésis + latence        │
                └──────────────────────────────────────────────────────────────┘
```

## Décisions structurantes

### 1. `models.py` est la seule source de vérité du schéma

L'ancien `schema.sql` avait des colonnes différentes de `models.py` : suivre la documentation
produisait une base sur laquelle `save_profile` et `save_alert` plantaient. `schema.sql` a été
supprimé ; `trafic init-db` crée les tables depuis les modèles, sur PostgreSQL comme sur SQLite.

### 2. Les passages sont écrits en base, pas dans un notebook

Le notebook Colab comptait les véhicules puis supprimait la table `passages` à chaque exécution
(`DELETE FROM PASSAGES`). Ici, chaque passage est une ligne horodatée, liée à un `video_runs`
(heartbeat) et dédupliquée par `(run_id, track_id)`.

### 3. Une fenêtre incomplète n'est pas un incident

Trois statuts de fenêtre :

| Statut | Signification | Effet |
|---|---|---|
| `ok` | la vidéo couvre au moins 98 % de la fenêtre | exploitable |
| `partielle` | la vidéo couvre une partie de la fenêtre | écart non calculé, ignorée |
| `donnees_manquantes` | aucune vidéo/aucun heartbeat | ignorée, jamais d'alerte |

Sans cela, une caméra en panne (débit 0) produit un écart de 1,0, identique à un blocage total :
fausse alerte garantie.

### 4. La latence est mesurée à la fin de la fenêtre

`detectee_le` = **fin** de la fenêtre qui déclenche. Avec `n=1` : 5 minutes exactement.
L'ancienne version stockait le début de la fenêtre et affichait 5 minutes même avec `n=2`.

### 5. Calibration réel / synthétique

Le profil est synthétique (120-150 véh./5 min). La caméra réelle mesure ~350 véh./5 min.
Sans calibration, toutes les fenêtres normales paraîtraient anormales.

```
facteur k = débit réel moyen / débit synthétique moyen
référence = k x debit_moyen du créneau
```

`k` est calculé sur une fenêtre de trafic normal (`trafic calibrate`) et stocké dans
`calibrations`.

### 6. `n=1` par défaut, `n=2` disponible

La spécification demandait `n=3`, soit 15 minutes de latence : incompatible avec l'objectif de
5 minutes. La fenêtre de 5 minutes est conservée, la confirmation devient :

- `n=1` : alerte **suspect** à la fin de la première fenêtre anormale (5 min), puis
  **confirmée** si la fenêtre suivante l'est aussi ;
- `n=2` : alerte directement confirmée à 10 min.

### 7. PostgreSQL est la cible, SQLite le raccourci

Les tests tournent sur SQLite en mémoire (rapide, aucun service). Mais SQLite **n'applique pas**
`VARCHAR(n)` : une valeur trop longue passe sans bruit, alors que PostgreSQL lève
`StringDataRightTruncation`. Le premier ingest réel sur PostgreSQL a échoué exactement là
(`direction VARCHAR(10)` contre `descendante`, 11 caractères). `tests/test_schema.py` vérifie
désormais que chaque colonne texte est assez large pour toutes les valeurs que le code écrit,
et la chaîne complète est rejouée sur PostgreSQL avant livraison.

## Schéma de base

| Table | Clé | Rôle |
|---|---|---|
| `cameras` | `id` | nom, tronçon, latitude, longitude |
| `video_runs` | `id` | début/fin virtuelle, frames, statut (heartbeat) |
| `passages` | `id`, unicité `(run_id, track_id)` | un véhicule compté, horodaté |
| `profil_reference` | `(camera_id, jour_semaine, tranche_horaire)` | moyenne, écart-type, échantillons |
| `calibrations` | `id` | facteur réel/synthétique et sa période |
| `flux_fenetre` | `id`, unicité `(camera_id, fenetre_debut)` | débit, référence, écart, statut |
| `alertes` | `id` | début, détectée_le, fin, écart, latence, niveau, statut |
| `detector_state` | `camera_id` | mémoire du détecteur (redémarrage) |

## Limites connues

- Profil synthétique : la forme de la journée est quasi plate (pas de nuit). Acceptable pour une
  vidéo de 15 minutes, insuffisant pour une exploitation 24 h/24.
- Une seule caméra par tronçon, pas de fusion multi-caméras.
- Pas d'interface web : les alertes sont en base et lisibles en CLI.
- Le comptage mélange les deux sens de circulation (`direction: both`).
