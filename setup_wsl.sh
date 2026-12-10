#!/usr/bin/env bash
# =============================================================================
# Installation complète pour Ubuntu / WSL2 / Debian
# Lancez depuis la racine du dépôt :  bash setup_wsl.sh
# =============================================================================
set -euo pipefail

echo "==> 1/5 Mise à jour des paquets et installation système"
sudo apt update
sudo apt install -y \
    python3 python3-venv python3-pip \
    git ffmpeg \
    libgl1 libglib2.0-0 \
    postgresql postgresql-contrib \
    curl ca-certificates

echo "==> 2/5 Création de l'environnement virtuel Python (.venv)"
python3 -m venv .venv

echo "==> 3/5 Installation des dépendances Python"
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "==> 4/5 Démarrage de PostgreSQL et création de l'utilisateur/base"
# WSL ne démarre pas les services automatiquement
sudo service postgresql start

# Créer l'utilisateur et la base (mot de passe par défaut : trafictest2026)
# Si l'utilisateur existe déjà, on met à jour le mot de passe
sudo -u postgres psql -v ON_ERROR_STOP=1 <<'SQL'
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='trafic') THEN
    CREATE ROLE trafic LOGIN PASSWORD 'trafictest2026';
  ELSE
    ALTER ROLE trafic WITH LOGIN PASSWORD 'trafictest2026';
  END IF;
END $$;
SELECT 'role trafic ok' AS status;
SQL

sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='trafic'" | grep -q 1 \
  || sudo -u postgres createdb -O trafic trafic

echo "==> 5/5 Configuration locale (.env) et initialisation de la base"
if [ ! -f .env ]; then
    cp .env.example .env
    echo "Fichier .env créé depuis .env.example (mot de passe : trafictest2026)"
else
    echo ".env existe déjà, inchangé"
fi

.venv/bin/python -m src.cli init-db

echo
echo "============================================================================="
echo "INSTALLATION TERMINÉE"
echo "============================================================================="
echo
echo "Pour activer l'environnement :"
echo "  source .venv/bin/activate"
echo
echo "Pour démarrer PostgreSQL après un redémarrage WSL :"
echo "  sudo service postgresql start"
echo
echo "Chaîne de test rapide (15 min de vidéo) :"
echo "  python -m src.cli profile"
echo "  python -m src.cli ingest --video data/videos/test_15min.mp4"
echo "  python -m src.cli calibrate --window 0"
echo "  python -m src.cli detect --camera 1"
echo "  python -m src.cli alerts --camera 1"
echo
echo "Tests :"
echo "  pytest -q"
echo
echo "Documentation complète : README.md et docs/*.md"
echo "============================================================================="