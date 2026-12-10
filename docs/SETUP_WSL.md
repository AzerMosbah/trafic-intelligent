# Installation sous WSL2 (Windows)

À faire **une fois par personne**, sur son propre PC.

## 1. Installer WSL2 avec Ubuntu

Dans **PowerShell en administrateur** :

```powershell
wsl --install -d Ubuntu-24.04
```

Redémarrer si demandé, puis ouvrir « Ubuntu » depuis le menu Démarrer et créer un utilisateur
Linux (nom + mot de passe). Vérifier la version :

```powershell
wsl -l -v
```

Si `VERSION` vaut 1 : `wsl --set-version Ubuntu-24.04 2`.

## 2. (Facultatif) GPU

Avec un GPU NVIDIA, mettre à jour le pilote **Windows** (pas de pilote Linux dans WSL). Tester
dans Ubuntu avec `nvidia-smi`. Sans GPU, tout fonctionne sur CPU (~76 ms/frame en 640 sur la
vidéo de test).

## 3. Travailler dans le système de fichiers Linux

Cloner dans le home Linux (`~`), **pas** dans `/mnt/c/...` : les accès disque à travers la
frontière Windows sont très lents, et les vidéos amplifient le problème.

```bash
cd ~
git clone <URL_DU_DEPOT> trafic-intelligent
cd trafic-intelligent
```

## 4. Installer les outils

```bash
bash setup_wsl.sh
source .venv/bin/activate
```

Le script installe les paquets système (dont PostgreSQL et ffmpeg), crée `.venv`, installe les
bibliothèques Python et affiche les versions.

## 5. VS Code avec WSL

Installer VS Code sous Windows et l'extension « WSL ». Depuis Ubuntu : `code .` ouvre le projet
avec les outils Linux. Choisir l'interpréteur `.venv/bin/python`.

## 6. PostgreSQL (à partir de l'étape base de données)

```bash
sudo service postgresql start

sudo -u postgres psql -c "CREATE USER trafic WITH PASSWORD 'choisir_un_mot_de_passe';"
sudo -u postgres psql -c "CREATE DATABASE trafic OWNER trafic;"

cp .env.example .env
# éditer .env :
# DATABASE_URL=postgresql+psycopg2://trafic:choisir_un_mot_de_passe@localhost/trafic

python -m src.cli init-db
```

`schema.sql` n'existe plus : les tables sont créées depuis `src/db/models.py` par `init-db`,
donc le schéma ne peut plus diverger de la documentation. La commande est idempotente.

Ne jamais committer le mot de passe : `.env` est ignoré par Git.

WSL ne démarre pas toujours les services automatiquement : relancer
`sudo service postgresql start` après un redémarrage.

Sans PostgreSQL, tout fonctionne en SQLite (`outputs/trafic.db`) : ne pas créer de `.env`, ou
mettre `DATABASE_URL=sqlite:///outputs/trafic.db`.

## 7. Vérifier

```bash
pytest -q                            # 41 tests
python -m src.cli init-db
python -m src.cli profile
```

## Dépannage

- `ImportError: libGL.so.1` : `sudo apt install -y libgl1 libglib2.0-0`.
- `cv2.imshow` n'affiche rien : nécessite Windows 11 (WSLg). Sous Windows 10, écrire les vidéos
  dans un fichier (`--annotated outputs/annotated.mp4`) au lieu d'afficher.
- Disque très lent : le projet est probablement sous `/mnt/c`. Le déplacer dans `~`.
- `psql: command not found` : PostgreSQL n'est pas installé, relancer `bash setup_wsl.sh`.
