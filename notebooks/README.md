# Notebooks

| Notebook | Contenu | Statut |
|---|---|---|
| `01_pipeline_local.ipynb` | chaîne complète en local : passages → débit → calibration → détection | **à jour** (utilise `src/`) |
| `02_profile.ipynb` | construction du profil de référence | expérience historique, sorties figées |
| `03_gap.ipynb` | écart relatif au profil | expérience historique |
| `04_alert.ipynb` | règle d'alerte et latence | expérience historique |
| `05_derivative.ipynb` | idée de détection sur la dérivée du débit | expérience historique (abandonnée) |
| `06_evaluation.ipynb` | comparaison de réglages (seuil, `n`) | expérience historique |

Les notebooks 02 à 06 datent de la première version : leurs cellules de code peuvent ne plus
correspondre aux modules actuels, et leurs sorties enregistrées sont figées. Le code qui fait
foi est `src/`, piloté par la CLI (`python -m src.cli`) ; les mêmes calculs sont couverts par
`pytest` et par `docs/EVALUATION.md`.

L'ancien `01_video_counting_colab.ipynb` a été supprimé : il utilisait Colab + Google Drive, sa
propre table `PASSAGES` et un comptage par proximité (`abs(cy - LINE_Y) < 12`), différent du
reste du projet. `01_pipeline_local.ipynb` le remplace.

Pour exécuter un notebook :

```bash
source .venv/bin/activate
jupyter lab        # puis choisir le noyau .venv
```
