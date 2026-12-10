# Détection d'incidents de trafic par caméra

> **Objectif** : détecter automatiquement un incident bloquant sur une section de route
> surveillée, **en 5 minutes**, en comparant le débit de véhicules mesuré en temps réel à un
> profil de trafic normal, puis alerter avec **l'heure et le lieu**.
>
> **Ce que le projet ne fait pas** : il ne prédit pas les accidents, il ne lit pas les plaques,
> il ne reconnaît pas les piétons.

Projet de cours de vision par ordinateur. Le système détecte et suit les véhicules (YOLOv8 +
ByteTrack), compte les franchissements d'une ligne virtuelle, agrège le débit par fenêtre de
5 minutes, compare au profil de référence et lève une alerte.

## État réel du projet

| Brique | État |
|---|---|
| Acquisition vidéo (fichier / RTSP) | ✅ `src/acquisition/video.py` |
| Détection + tracking + comptage par ligne | ✅ `src/detection/` |
| Base de données (passages, profils, flux, alertes) | ✅ `src/db/` (source unique : `models.py`) |
| Agrégation 5 minutes (tumbling) | ✅ `src/aggregation/flow.py` |
| Profil de référence | ✅ `src/profile/build_profile.py` (profil synthétique) |
| Calibration réel / synthétique | ✅ table `calibrations` |
| Détection d'anomalie + cycle de vie d'alerte | ✅ `src/anomaly/` |
| Alertes avec lieu | ✅ `trafic alerts` (jointure caméra) |
| Évaluation sur vidéo réelle | ✅ SQLite **et** PostgreSQL 16, voir `docs/EVALUATION.md` |
| Interface web / e-mail | ❌ hors périmètre (alerte en base uniquement) |

## Pipeline

```
vidéo/RTSP -> frames -> YOLO + ByteTrack -> ligne virtuelle -> PASSAGES (PostgreSQL)
          -> débit par fenêtre de 5 min -> profil x calibration -> écart
          -> détecteur (n fenêtres) -> ALERTE (heure, caméra, tronçon, coordonnées)
```

## Installation (WSL2 / Ubuntu)

```bash
git clone <URL_OF_YOUR_REPO>
cd trafic-intelligent
bash setup_wsl.sh             # outils système, .venv, dépendances
source .venv/bin/activate
sudo apt install -y postgresql postgresql-contrib ffmpeg   # si PostgreSQL n'est pas installé

sudo -u postgres psql -c "CREATE USER trafic WITH PASSWORD 'motdepasse';"
sudo -u postgres psql -c "CREATE DATABASE trafic OWNER trafic;"
cp .env.example .env           # DATABASE_URL=postgresql+psycopg2://trafic:motdepasse@localhost/trafic

python -m src.cli init-db
```

Sans PostgreSQL, tout fonctionne aussi en SQLite (par défaut : `outputs/trafic.db`).
Sous WSL, penser à `sudo service postgresql start` après chaque redémarrage.

## Démarrage rapide

```bash
# 1. Profil de référence (6 semaines synthétiques)
python -m src.cli profile

# 2. Traitement de la vidéo de test (15 min 50 s, 768x432, 24,5 fps)
#    Non versionnée : voir docs/DATA.md pour la source et le téléchargement.
#    ~6 min de CPU sur une machine au repos (76 ms/frame, 4 655 frames).
python -m src.cli ingest --video data/videos/test_15min.mp4

# 3. Calibration sur la première fenêtre normale (réel / synthétique)
python -m src.cli calibrate --window 0

# 4. Détection sur le trafic normal : aucune alerte attendue
python -m src.cli detect --camera 1

# 5. Injection d'un incident (85 % de véhicules en moins entre 14:05 et 14:10)
python -m src.cli inject --start "2026-12-10 14:05" --duration 300 --keep 0.15

# 6. Détection : alerte à 14:10, latence 5 minutes, avec le lieu
python -m src.cli detect --camera 1
python -m src.cli alerts
```

Sortie attendue de `alerts` :

```
id | debut               | detectee_le         | ecart_max | latence_s | nom              | troncon                        | latitude | longitude
 1 | 2026-12-10 14:05:00 | 2026-12-10 14:10:00 |     0.862 |     300.0 | SR-22 WB @ City Dr | SR-22 Westbound - Orange, CA |  33.7866 | -117.8506
```

## Arborescence

| Dossier | Rôle |
|---|---|
| `src/acquisition/` | Lecture fichier / RTSP, horodatage des frames |
| `src/detection/` | YOLO, ByteTrack, ligne virtuelle, ingestion |
| `src/aggregation/` | Débit par fenêtre de 5 min, statuts de données |
| `src/profile/` | Profil de référence (moyenne / écart-type par créneau) |
| `src/anomaly/` | Écart relatif, détecteur, calibration |
| `src/db/` | Modèles SQLAlchemy, accès base |
| `config/cameras/` | Configuration des caméras (ligne, coordonnées) |
| `data/videos/` | Vidéos de test (**non versionnées**) |
| `notebooks/` | Expériences et notes de cours |
| `tests/` | Tests automatisés (46 tests) |
| `docs/` | Installation, évaluation, runbook |

## Paramètres

| Paramètre | Valeur | Pourquoi |
|---|---|---|
| Fenêtre | 5 min (tumbling) | imposé par la spécification |
| `threshold` | 0.30 | bruit réel mesuré ±5 %, baisse partielle 40 % |
| `n` | 1 (défaut) / 2 | `n=1` = alerte à 5 min, `n=2` = confirmation |
| `resolve_threshold` | 0.15 | hystérésis |
| `m` | 2 | 2 fenêtres calmes pour résoudre |
| `min_reference` | 50 véh./5 min | une route déserte n'est pas un incident |
| Fenêtre d'apprentissage | 4 à 8 semaines | spécification |

**Latence** : `n=1` → 5 min, `n=2` → 10 min. Voir `docs/EVALUATION.md` pour les mesures.

## Documentation

- `docs/SETUP_WSL.md` — installation WSL2/PostgreSQL, pas à pas
- `docs/ARCHITECTURE.md` — architecture, schéma de base, décisions
- `docs/EVALUATION.md` — mesures sur la vidéo réelle, latence, calibration
- `docs/RUNBOOK.md` — commandes d'exploitation et dépannage
- `docs/GIT_WORKFLOW.md` — méthode de travail
- `docs/DATA.md` — où trouver des vidéos

## Tests

```bash
pytest -q          # 46 tests, SQLite en mémoire
```

## Équipe

| Nom | Rôle |
|---|---|
| _à remplir_ | Vision |
| _à remplir_ | Données / base |
| _à remplir_ | Détection d'anomalies |
| _à remplir_ | Évaluation / rapport |
