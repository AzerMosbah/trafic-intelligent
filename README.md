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

---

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
| Évaluation sur vidéo réelle | ✅ voir `docs/EVALUATION.md` |
| Interface web / e-mail | ❌ hors périmètre (alerte en base uniquement) |

---

## Installation complète (étape par étape, n'importe quel PC)

### 1. Prérequis système

| OS | Commande |
|---|---|
| **Ubuntu / Debian / WSL2** | `sudo apt update && sudo apt install -y python3 python3-venv python3-pip git ffmpeg libgl1 libglib2.0-0 postgresql postgresql-contrib` |
| **macOS (Homebrew)** | `brew install python git ffmpeg postgresql libglib` |
| **Windows** | Utilisez **WSL2 + Ubuntu** (recommandé). Alternative : installez Python 3.11+, Git, ffmpeg, PostgreSQL via les installeurs officiels. |

> **Note importante** : Les vidéos font 50–100 Mo. Travaillez dans le système de fichiers Linux
> (`~/trafic-intelligent`), **pas** dans `/mnt/c/...` (très lent avec les vidéos).

### 2. Cloner et préparer l'environnement

```bash
# Remplacez <URL_DU_REPO> par l'URL du dépôt GitHub d'AzerMosbah
git clone <URL_DU_REPO> trafic-intelligent
cd trafic-intelligent

# Environnement virtuel Python
python3 -m venv .venv
source .venv/bin/activate

# Dépendances Python (PyTorch CPU + YOLO + tout le nécessaire)
pip install --upgrade pip
pip install -r requirements.txt
```

`requirements.txt` contient tout : PyTorch CPU, Ultralytics (YOLO), OpenCV, SQLAlchemy,
psycopg2, pandas, PyYAML, pytest, etc. **Pas de GPU requis** (le code tourne en ~76 ms/frame
sur CPU).

### 3. Base de données PostgreSQL (cible)

Le projet vise PostgreSQL. SQLite marche aussi (par défaut, sans config) mais PostgreSQL
applique les contraintes (`VARCHAR(n)`, clés étrangères) qui ont révélé 2 bugs.

```bash
# Démarrer PostgreSQL (WSL : à faire après chaque redémarrage)
sudo service postgresql start

# Créer l'utilisateur et la base (mot de passe : trafictest2026)
sudo -u postgres psql -c "CREATE ROLE trafic LOGIN PASSWORD 'trafictest2026';"
sudo -u postgres psql -c "CREATE DATABASE trafic OWNER trafic;"

# Copier le modèle de configuration et l'adapter
cp .env.example .env
# Éditer .env :
# DATABASE_URL=postgresql+psycopg2://trafic:trafictest2026@localhost/trafic
```

**`.env` ne sera jamais committé** (dans `.gitignore`). Chaque utilisateur met son propre
mot de passe.

### 4. Initialiser le schéma

```bash
python -m src.cli init-db
```

Cela crée les 8 tables depuis `src/db/models.py` (source unique) : `cameras`,
`video_runs`, `passages`, `profil_reference`, `calibrations`, `flux_fenetre`,
`alertes`, `detector_state`. La commande est **idempotente** (relançable sans casser).

Si vous repartez de zéro sur PostgreSQL :

```bash
psql -h localhost -U trafic -d trafic -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
python -m src.cli init-db
```

### 5. Vidéo de test (téléchargement)

La vidéo n'est **pas** dans Git. Téléchargez-la (flux public Caltrans, usage non commercial) :

```bash
mkdir -p data/videos

# Vidéo principale : SR-22 WB @ City Dr, Orange, CA (15 min 50 s, 768×432, ~98 Mo)
ffmpeg -i "https://wzmedia.dot.ca.gov/D12/WB22CITYDR.stream/playlist.m3u8" \
       -t 950 -c copy data/videos/test_15min.mp4

# Vidéo de secours (autre caméra Caltrans D12, 720×480, ~65 Mo)
# ffmpeg -i "https://wzmedia.dot.ca.gov/D12/...autre.../playlist.m3u8" \
#        -t 950 -c copy data/videos/backup_15min.mp4
```

Si le flux ne marche pas, toute vidéo de caméra fixe de route (≥ 5 min) convient. Placez-la
dans `data/videos/` et adaptez le nom dans les commandes ci-dessous.

### 6. Configurer la caméra (une config par caméra)

Chaque caméra a son fichier YAML dans `config/cameras/` :

```yaml
# config/cameras/cam1.yaml  (déjà fourni)
camera_id: 1
nom: "SR-22 WB @ City Dr"
troncon: "SR-22 Westbound - Orange, CA"
latitude: 33.7866
longitude: -117.8506
start_time: "2026-12-10 14:00:00"
line: [[0.0, 0.45], [1.0, 0.45]]
direction: both
nb_lignes: 1
```

| Champ | Rôle |
|---|---|
| `camera_id` | **Unique par caméra** (entier). Si vous ajoutez une 2e caméra, créez `cam2.yaml` avec `camera_id: 2`. |
| `line` | Deux points normalisés `[x, y]` (0–1). `[0.0, 0.45]` à `[1.0, 0.45]` = ligne horizontale à 45 % de la hauteur. |
| `start_time` | Heure virtuelle du début de la vidéo (pour aligner les fenêtres tumbling). |

**Valider la ligne** sur une vraie frame :

```bash
python -m src.cli preview \
    --video data/videos/test_15min.mp4 \
    --camera-config config/cameras/cam1.yaml \
    --out outputs/line_preview.jpg
```

Ouvrez `outputs/line_preview.jpg` : la ligne **verte** est votre config, les lignes
orange/rouge/magenta sont des candidates (0.35, 0.45, 0.50). Ajustez `line:` dans le YAML
jusqu'à ce que la ligne suive bien la chaussée sur toute la largeur.

---

## Démarrage rapide (chaîne complète)

```bash
# 1. Profil de référence synthétique (6 semaines, 7 jours × 288 créneaux)
python -m src.cli profile --camera-config config/cameras/cam1.yaml

# 2. Vision : vidéo -> passages (5 fps min, ~76 ms/frame CPU)
python -m src.cli ingest \
    --video data/videos/test_15min.mp4 \
    --camera-config config/cameras/cam1.yaml \
    --sample-fps 5 --imgsz 640

# 3. Débit par fenêtre + calibration réel/synthétique sur la 1re fenêtre normale
python -m src.cli calibrate \
    --camera-config config/cameras/cam1.yaml \
    --window 0

# 4. Détection sur le trafic normal : aucune alerte attendue
python -m src.cli detect --camera 1
python -m src.cli alerts --camera 1
# → "aucune alerte en base"

# 5. Injection d'un incident de démonstration (85 % de véhicules en moins, 14:05–14:10)
python -m src.cli inject \
    --camera-config config/cameras/cam1.yaml \
    --start "2026-12-10 14:05" --duration 300 --keep 0.15

# 6. Détection : alerte à 14:10, latence 5 min, avec le lieu
python -m src.cli detect --camera 1
python -m src.cli alerts --camera 1
```

**Sortie attendue de `alerts`** :

```
 id | debut               | detectee_le         | fin  | ecart_max | latence_s | niveau   | statut | nom              | troncon                        | latitude | longitude
  1 | 2026-12-10 14:05:00 | 2026-12-10 14:10:00 | NaT  | 0.862427  | 300.0     | suspect  | active | SR-22 WB @ City Dr | SR-22 Westbound - Orange, CA | 33.7866  | -117.8506
```

---

## Rejouer sans vidéo (replay synthétique)

Utile pour tester la règle d'alerte et la clôture en quelques secondes :

```bash
# Incident de 60 s → alerte à 14:05, clôture à 14:15 (m = 2 fenêtres calmes)
python -m src.cli replay \
    --camera-config config/cameras/cam1.yaml \
    --incident "2026-11-18 14:00" --drop 0.85 --duration 60

# Incident de 30 min → alerte à 16:05, clôture à 16:40
python -m src.cli replay \
    --camera-config config/cameras/cam1.yaml \
    --incident "2026-11-18 16:00" --drop 0.85 --duration 1800
```

`--duration` est en **secondes** (défaut 1800 = 30 min pour `replay`, 300 = 5 min pour `inject`).

---

## Tests

```bash
pytest -q          # 46 tests (SQLite en mémoire)
```

Tous les tests passent sur SQLite **et** PostgreSQL. Le test `test_schema.py` vérifie que
chaque colonne texte est assez large pour toutes les valeurs que le code écrit (évite les
`StringDataRightTruncation` PostgreSQL).

---

## Documentation complète

| Fichier | Contenu |
|---|---|
| `docs/ARCHITECTURE.md` | Architecture, décisions, schéma de base, limites |
| `docs/EVALUATION.md` | Mesures sur la vidéo réelle, calibration, seuils, latence, comparaison SQLite/PostgreSQL |
| `docs/RUNBOOK.md` | Commandes d'exploitation, diagnostic des statuts, erreurs courantes |
| `docs/SETUP_WSL.md` | Installation WSL2/Ubuntu/PostgreSQL pas à pas |
| `docs/DATA.md` | Sources de vidéos, problème de l'historique synthétique |
| `docs/GIT_WORKFLOW.md` | Méthode de travail Git/GitHub |
| `notebooks/README.md` | État des notebooks (01_pipeline_local.ipynb = à jour, les autres = historiques) |

---

## Arborescence

```
trafic-intelligent/
├── config/
│   └── cameras/
│       └── cam1.yaml           # Config caméra (à dupliquer pour cam2, cam3…)
├── data/
│   └── videos/                 # Gitignored : mettez vos .mp4 ici
├── docs/                       # Toute la documentation
├── notebooks/                  # 01_pipeline_local.ipynb (à jour, utilise src/)
├── outputs/                    # Gitignored : trafic.db, line_preview.jpg, vidéos annotées
├── src/
│   ├── acquisition/video.py    # Lecture vidéo + horodatage index/fps
│   ├── aggregation/flow.py     # Fenêtres tumbling 5 min, statuts, calibration
│   ├── anomaly/
│   │   ├── detector.py         # Règle n fenêtres + hystérésis + latence
│   │   └── gap.py              # Écart relatif, calibration, références manquantes
│   ├── cli.py                  # Point d'entrée unique : init-db, ingest, profile, calibrate, detect, alerts, inject, replay, preview
│   ├── config.py               # Chargement YAML caméra
│   ├── db/
│   │   ├── database.py         # Connexion + .env minimal
│   │   ├── models.py           # **Source unique du schéma** (SQLAlchemy)
│   │   └── store.py            # CRUD passages, profils, flux, alertes, état détecteur
│   ├── detection/
│   │   ├── line_counter.py     # Franchissement par intersection de segments
│   │   ├── pipeline.py         # Ingestion vidéo -> passages + heartbeat
│   │   └── tracker.py          # YOLOv8n + ByteTrack (classes 2, 7)
│   ├── profile/build_profile.py# Profil de référence (moyenne, écart-type, échantillons)
│   └── synthetic/generate_history.py # Génération d'historique synthétique
├── tests/                      # 46 tests (pytest)
├── .env.example                # Modèle de configuration (à copier en .env)
├── requirements.txt            # Dépendances Python complètes
├── setup_wsl.sh                # Installation système + venv + deps (WSL/Ubuntu)
└── README.md                   # Ce fichier
```

---

## Paramètres clés (et pourquoi)

| Paramètre | Valeur | Justification |
|---|---|---|
| Fenêtre | 5 min (tumbling) | Imposé par la spécification |
| `threshold` | 0.30 | Bruit réel mesuré ±5 % ; baisse 40 % = 8× le bruit |
| `n` | 1 (défaut) / 2 | `n=1` = alerte à 5 min, `n=2` = confirmation à 10 min |
| `resolve_threshold` | 0.15 | Hystérésis |
| `m` | 2 | 2 fenêtres calmes pour clore |
| `min_reference` | 50 véh./5 min | Route trop déserte = pas de jugement possible |
| Fenêtre d'apprentissage | 6 semaines | Spécification : 4–8 semaines |

**Latence** : `n=1` → 5 min exactement, `n=2` → 10 min.

---

## Limites connues (honnêtes)

- Profil **synthétique** : forme journalière quasi plate (pas de nuit). Suffisant pour un
  créneau de 15 min, insuffisant pour exploitation 24 h/24.
- 15 min = 3 fenêtres : la démo prouve la **détection** (latence 5 min), pas la résolution
  complète (il faut ≥ 2 fenêtres calmes après l'incident). `replay` le montre.
- Comptage CPU : ~76 ms/frame, soit ~6 min pour 15 min au repos (le run de démo a pris
  ~13 min avec navigateur ouvert).
- Baisse réelle < 30 % non distinguable du bruit (±5 % mesuré).
- Une seule caméra par tronçon, les deux sens additionnés (`direction: both`).
- Calibration faite sur une fenêtre supposée normale : si elle est faite un jour d'incident,
  toutes les fenêtres suivantes sont faussées.

---

## Pour ajouter une 2e caméra

```bash
cp config/cameras/cam1.yaml config/cameras/cam2.yaml
# Éditer cam2.yaml : camera_id: 2, nom, troncon, latitude, longitude, start_time, line

python -m src.cli preview --video data/videos/cam2.mp4 \
    --camera-config config/cameras/cam2.yaml --out outputs/preview_cam2.jpg
# Valider la ligne dans l'image

python -m src.cli ingest --video data/videos/cam2.mp4 \
    --camera-config config/cameras/cam2.yaml
python -m src.cli profile --camera-config config/cameras/cam2.yaml
python -m src.cli calibrate --camera-config config/cameras/cam2.yaml --window 0
python -m src.cli detect --camera 2
```

---

## Dépannage rapide

| Erreur | Solution |
|---|---|
| `cannot open video` | Chemin faux ou fichier déplacé. Les vidéos sont dans `data/videos/` (gitignored). |
| `profil absent` | Lancez `trafic profile` avant `calibrate`/`flow`. |
| `aucune fenetre agregee` | `ingest` n'a rien écrit : vérifiez que la vidéo est lisible (`ffprobe`) et que `DATABASE_URL` pointe vers la bonne base. |
| `ImportError: libGL.so.1` | `sudo apt install -y libgl1 libglib2.0-0` |
| `cv2.imshow` n'affiche rien | WSLg requis (Windows 11). Sinon, utilisez `--annotated outputs/annotated.mp4`. |
| Disque très lent | Le projet est sous `/mnt/c`. Déplacez-le dans `~`. |
| `psql: command not found` | PostgreSQL non installé. Relancez `bash setup_wsl.sh`. |
| `value too long for type character varying` | Schéma créé avec un ancien modèle. Recréez : `psql -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;" && python -m src.cli init-db` |

---

## Licence et crédits

Projet étudiant — vision par ordinateur. YOLOv8 (Ultralytics) pré-entraîné sur COCO.
Flux vidéo Caltrans (public, usage non commercial). Aucune donnée réelle d'entraînement
n'a été utilisée pour le profil (historique synthétique uniquement).

---

**Prêt à pousser sur le GitHub d'AzerMosbah**. Il suffit de :

```bash
git add .
git commit -m "Projet complet : chaîne vidéo -> base -> alerte, validée SQLite + PostgreSQL"
git push origin main
```

(Aucun contributeur supplémentaire n'apparaîtra si le push est fait depuis le compte d'Azer.)