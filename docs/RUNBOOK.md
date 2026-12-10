# Runbook — exploitation et dépannage

Toutes les commandes se lancent depuis la racine du dépôt, venv activé.

```bash
source .venv/bin/activate
export DATABASE_URL=postgresql+psycopg2://trafic:MOTDEPASSE@localhost/trafic
```

## Séquence complète (une caméra, une vidéo)

```bash
# 0. tables
python -m src.cli init-db

# 1. profil de référence synthétique (6 semaines, créneaux de 5 min)
python -m src.cli profile

# 2. vision : vidéo -> passages (5 fps minimum, ~76 ms/frame CPU)
python -m src.cli ingest --video data/videos/test_15min.mp4

# 3. débit par fenêtre + référence (sans calibration, k = 1)
python -m src.cli flow

# 4. calibration sur une fenêtre de trafic NORMAL
python -m src.cli calibrate --window 0

# 5. détection sur le trafic normal : aucune alerte attendue
python -m src.cli detect --camera 1
python -m src.cli alerts
```

`calibrate` recalcule ensuite `build_flow` avec le facteur `k`, donc l'étape 3 est facultative
si l'on enchaîne directement sur `calibrate`.

## Injecter un incident de démonstration

`inject` supprime une fraction des passages d'une fenêtre : c'est une baisse de débit réelle
dans la base, pas une valeur fabriquée dans le détecteur.

```bash
# 85 % de véhicules en moins entre 14:05 et 14:10
python -m src.cli inject --start "2026-12-10 14:05" --duration 300 --keep 0.15

# l'alerte sort à 14:10 (fin de la fenêtre), latence 300 s
python -m src.cli detect --camera 1
python -m src.cli alerts --camera 1
```

Pour revenir à l'état d'origine : relancer `ingest` sur le même fichier ne duplique rien
(unicité `(run_id, track_id)`), mais un `run` est créé à chaque passage. Le plus simple est de
repartir d'une base propre :

```bash
rm -f outputs/trafic.db          # SQLite
# ou, PostgreSQL (l'utilisateur trafic est propriétaire du schéma) :
# psql -h localhost -U trafic -d trafic -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
# python -m src.cli init-db && python -m src.cli ingest --video ...
```

## Replay sans vision

Rejoue une journée synthétique avec un incident, sans YOLO : utile pour tester la règle
d'alerte et la latence en quelques secondes.

```bash
python -m src.cli replay --incident "2026-12-10 14:00" --drop 0.85
python -m src.cli replay --incident "2026-12-10 14:00" --drop 0.40 --n 2

# incident de 60 s : alerte à 14:05, clôture à 14:15 (m = 2 fenêtres calmes)
python -m src.cli replay --incident "2026-11-18 14:00" --drop 0.85 --duration 60
```

`--duration` est en **secondes** dans `inject` comme dans `replay` (défauts : 300 s et 1 800 s).

## Réglages du détecteur

```bash
python -m src.cli detect --camera 1 --threshold 0.30 --n 1
python -m src.cli detect --camera 1 --threshold 0.25 --n 2
```

| Option | Défaut | Effet |
|---|---|---|
| `--threshold` | 0.30 | écart au-dessus duquel une fenêtre est suspecte |
| `--n` | 1 | fenêtres suspectes consécutives avant alerte (latence = 5·n min) |
| `--resolve-threshold` | 0.15 | seuil de retour à la normale (hystérésis) |
| `--m` | 2 | fenêtres calmes pour clore une alerte |
| `--min-reference` | 50 | sous ce débit de référence, la route est trop calme pour juger |

## Diagnostic des statuts de fenêtre

| Statut dans `flux_fenetre` | Cause | Que faire |
|---|---|---|
| `ok` | vidéo couvre ≥ 98 % de la fenêtre | rien |
| `partielle` | vidéo couvre une partie de la fenêtre (démarrage, arrêt) | normal en début/fin de run |
| `donnees_manquantes` | aucun `video_runs` ne couvre la fenêtre | vérifier que la caméra tourne |
| `profil_indisponible` | pas de référence pour ce créneau | relancer `profile` |
| `panne` | run marqué `failed` | relancer `ingest` |

Une fenêtre non `ok` ne déclenche **jamais** d'alerte et n'en résout **jamais** une.

## Erreurs courantes

**`cannot open video`** — chemin faux, ou fichier déplacé. Les vidéos sont gitignorées :
`data/videos/` n'est jamais dans le dépôt.

**`profil absent: lance d'abord trafic profile`** — `profile` avant `calibrate`/`flow`.

**`aucune fenetre agregee`** — `ingest` n'a rien écrit : vérifier que la vidéo est lisible
(`ffprobe`), et que la base cible est bien celle où `ingest` a écrit (`DATABASE_URL`).

**`ImportError: libGL.so.1`** — `sudo apt install -y libgl1 libglib2.0-0`.

**Trop peu de passages comptés** — `--sample-fps` inférieur à 5. Mesuré sur la vidéo de test :
97 franchissements/min à 5 fps contre 45 à 2,5 fps (ByteTrack perd les identités).

**Toutes les fenêtres sont fortement négatives** (écart négatif) — calibration absente ou
faite sur une fenêtre anormale : relancer `calibrate` sur `--window 0` (trafic normal).

**`value too long for type character varying(n)`** — la base a été créée avec un ancien schéma
(SQLite ne contrôle pas la longueur, PostgreSQL si). Recréer le schéma :

```bash
psql -h localhost -U trafic -d trafic -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
python -m src.cli init-db
```

Puis relancer `profile` et `ingest`. `tests/test_schema.py` empêche la récidive.

## Vérifications rapides

```bash
# ce que la base contient vraiment
python - <<'EOF'
from src.db.database import get_engine
from src.db.store import load_flux, list_alerts, count_passages
e = get_engine()
print(f"passages: {count_passages(e, 1)}")
print(load_flux(e, 1)[["fenetre_debut", "debit", "reference", "ecart", "statut"]])
print(list_alerts(e))
EOF

# tests
pytest -q
```
