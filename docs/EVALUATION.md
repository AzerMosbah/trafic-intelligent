# Évaluation

Deux choses différentes sont mesurées ici, et il ne faut pas les confondre :

1. **la vision** (détection, tracking, comptage) sur une **vraie vidéo** de 15 min 50 s ;
2. **la règle d'alerte** (profil, écart, confirmation temporelle) sur un historique
   **synthétique** de 42 jours, faute de données réelles d'entraînement.

## 1. Matériel et vidéo

| | |
|---|---|
| Vidéo | `data/videos/test_15min.mp4` |
| Source | Caltrans, SR-22 WB @ City Dr (`wzmedia.dot.ca.gov/D12/WB22CITYDR.stream`) |
| Format | 768×432, 24,5 fps, 23 272 frames, **950 s** |
| Qualité | 2 trous de 9,6 s dans le flux source (5:30 et 15:16), conservés comme cas « données manquantes » |
| Machine | CPU seulement, 8 threads, pas de GPU |

## 2. Choix du réglage vision

Sensibilité de la fréquence d'échantillonnage et de la résolution d'inférence
(60 s de vidéo, ligne à 0,45 H, classes `car` + `truck`, ByteTrack) :

| Réglage | Franchissements/min | Coût |
|---|---|---|
| **5 fps, `imgsz=640`** | **97** | 94 ms/frame |
| 5 fps, `imgsz=480` | 82 | 59 ms/frame |
| 2,5 fps, `imgsz=640` | 45 | 94 ms/frame ÷ 2 frames |
| 2,5 fps, `imgsz=480` | 36 | 59 ms/frame |

À 2,5 fps, ByteTrack perd les identités entre deux frames et le débit mesuré est divisé par
deux. **5 fps est le minimum**, `imgsz=640` est retenu.

Sur la vidéo complète : 4 655 frames traitées, soit **76 ms/frame** sur une machine au repos →
**6 min** de calcul pour 15 min de vidéo (le run de démonstration, lancé avec un navigateur
ouvert en parallèle, a pris ~13 min : le CPU est le facteur limitant). 11,8 détections/frame,
3 060 identités suivies, 1 113 passages comptés.

Choix de la caméra : 18 caméras Caltrans testées sur 60 s. La caméra retenue donne le plus de
véhicules (11,7 dét./frame, 218 identités, boîte médiane 40 px) tout en restant lisible.

Choix de la ligne : trois hauteurs candidates mesurées sur 60 s — 0,35 H : 97 franchissements/min,
0,45 H : 70, 0,50 H : 62. La ligne à **0,45 H** est retenue : assez loin du bord haut (pas de
véhicules coupés) et dans une zone où les trajectoires sont nettes. `docs/line_preview.jpg`
montre les trois candidats sur une frame réelle.

## 3. Débit réel mesuré

Comptage des franchissements par fenêtre tumbling de 5 min, ligne à 0,45 H, tel qu'écrit en base
par `trafic ingest` puis `trafic flow` (4 655 frames, 1 113 passages dont 1 101 voitures et
12 camions) :

| Fenêtre | Débit mesuré | Écart à la fenêtre 0 | Statut |
|---|---|---|---|
| 14:00 – 14:05 | **348** | référence | `ok` |
| 14:05 – 14:10 | **332** | −4,6 % | `ok` |
| 14:10 – 14:15 | **358** | +2,9 % | `ok` |
| 14:15 – 14:20 | 57 (31 s seulement) | non calculé | `partielle` |

Le trafic est très stable : **±5 %** d'une fenêtre à l'autre. C'est cette valeur qui fixe le
seuil : avec un seuil de 0,30, une baisse doit être **6 fois plus forte que le bruit observé**
pour déclencher, et une baisse partielle réaliste (40 %) reste largement détectée.

## 4. Calibration réel / synthétique

Le profil est synthétique (aucune donnée réelle d'entraînement) : ~128 véhicules par fenêtre à
14 h, contre 348 mesurés. Sans calibration, l'écart vaudrait −170 % en permanence.

```
k = débit réel moyen / débit synthétique moyen
  = 348 / 128,2            (fenêtre 14:00, trafic normal, commande `calibrate --window 0`)
  = 2,715
```

Référence calibrée : 348 à 354 véhicules/fenêtre. Écarts après calibration : **+4,8 %** et
**−1,0 %** → aucune alerte sur le trafic normal (vérifié : `detect` retourne « aucune alerte »).

## 5. Règle d'alerte et latence

Une fenêtre est *suspecte* si `écart > 0,30` et `référence ≥ 50`. L'alerte est levée après `n`
fenêtres suspectes consécutives ; `detectee_le` est la **fin** de la fenêtre qui déclenche.

```
latence = 5 × n minutes
n = 1 -> 5 min (défaut)      n = 2 -> 10 min (confirmation)
```

Si l'incident commence au milieu d'une fenêtre, la fenêtre entamée peut ne pas franchir le
seuil : la latence devient alors `5 + s` minutes, où `s` est l'avance dans la fenêtre
(ex. incident à 14:02 → première fenêtre mesurée 14:05 → alerte à 14:10, latence 10 min).

Une fenêtre `partielle` ou `donnees_manquantes` ne déclenche **jamais** d'alerte et ne résout
**jamais** une alerte ouverte : une caméra en panne n'est pas un embouteillage.

## 6. Évaluation sur 30 semaines synthétiques

30 semaines simulées indépendamment, incident de 90 min à 14:00. « Faux positifs » = alertes
produites sur une semaine sans incident.

| Réglage | Faux positifs / semaine | Baisse 40 % détectée | Latence | Baisse 85 % détectée | Latence |
|---|---|---|---|---|---|
| **seuil 0,30, n=1** | **0,0** | **30/30** | **5 min** | **30/30** | **5 min** |
| seuil 0,30, n=2 | 0,0 | 30/30 | 10 min | 30/30 | 10 min |
| seuil 0,60, n=3 (ancienne config) | 0,0 | **0/30** | — | 30/30 | 15 min |
| seuil 0,60, n=1 | 0,0 | **0/30** | — | 30/30 | 5 min |

L'ancienne configuration du README (0,60 / n=3) **ne détecte aucune** baisse partielle de 40 %,
et met 15 min sur un blocage total : incompatible avec l'objectif de 5 minutes. C'est
exactement ce que montrait `notebooks/06_evaluation.ipynb`.

## 7. Démonstration bout en bout sur la vidéo réelle

```bash
python -m src.cli ingest --video data/videos/test_15min.mp4
python -m src.cli calibrate --window 0
python -m src.cli detect --camera 1                 # trafic normal : 0 alerte
python -m src.cli inject --start "2026-12-10 14:05" --duration 300 --keep 0.15
python -m src.cli detect --camera 1                 # alerte attendue
python -m src.cli alerts
```

`inject` supprime 85 % des passages de la fenêtre 14:05–14:10 : c'est une vraie baisse dans la
base, pas une valeur forcée dans le détecteur. Résultat obtenu sur la vidéo réelle :

- avant injection (14:00–14:15) : **0 alerte** ;
- après injection (284 passages supprimés sur 332) : alerte `debut = 14:05`,
  `detectee_le = 14:10`, `ecart_max = 0,862`, `latence = 300 s`, `niveau = suspect`,
  `statut = active`, avec caméra (`SR-22 WB @ City Dr`), tronçon et coordonnées
  (33.7866, −117.8506).

La fenêtre suivante (14:10–14:15) est revenue à la normale ; l'alerte reste `active` car il
faut `m = 2` fenêtres calmes pour la clore, et la vidéo s'arrête avant.

Le contrôle qualité de la vidéo source a relevé deux interruptions de 9,6 s (vers 5:30 et
15:16) ; elles sont conservées telles quelles. Le traitement des fenêtres non couvertes
(`partielle`, `donnees_manquantes`) est couvert par les tests
(`test_windows_are_counted_and_missing_windows_are_flagged`) et par
`trafic detect` sur une vidéo qui s'arrête au milieu d'une fenêtre — ici 14:15–14:20 reste
`partielle` et ne produit ni alerte ni résolution.

## 8. Validation sur PostgreSQL (base cible)

La même chaîne a été rejouée de bout en bout sur **PostgreSQL 16.16**, mêmes commandes, même
vidéo. Résultats comparés à SQLite :

| | SQLite | PostgreSQL |
|---|---|---|
| Passages après ingest | 1 113 | 1 113 (1 101 voitures, 12 camions) |
| Passages après injection | 829 | 829 |
| Créneaux de profil | 2 016 | 2 016 |
| Fenêtres (débit) | 348 / 48 / 358 / 57 | identiques |
| Référence / écart | voir §3 | identiques au chiffre près |
| Alerte | 0,862 / 300 s / suspect | identique (`0.862427`, 300 s) |

Cycle complet d'alerte sur PostgreSQL (`trafic replay`) :

- incident de 60 s → ouverture à 14:05, **clôture à 14:15**, `statut = resolue`, latence 300 s ;
- incident de 30 min → ouverture à 16:05, clôture à 16:40 ;
- la relance du détecteur efface bien l'alerte précédente (clé étrangère
  `detector_state.active_alert_id` libérée avant le `DELETE`).

Deux défauts invisibles sur SQLite ont été trouvés par ce passage sur la base cible :

1. `passages.direction` était `VARCHAR(10)` pour la valeur `descendante` (11 caractères) :
   PostgreSQL refuse l'insertion, SQLite non. Corrigé en `VARCHAR(12)` et verrouillé par
   `tests/test_schema.py`.
2. `replay --duration` était en minutes alors que `inject --duration` est en secondes.
   Unifié en secondes (défaut : 300 s pour `inject`, 1 800 s pour `replay`).

## 9. Limites

- 15 minutes = 3 fenêtres : la démo prouve la **détection** et la latence, pas la résolution
  d'une alerte (il faudrait ≥ 3 fenêtres calmes après l'incident). `trafic replay` le montre.
- Le profil synthétique est quasi plat (pas de nuit) : suffisant pour un créneau de 15 min,
  insuffisant pour une exploitation 24 h/24.
- Comptage : une baisse réelle inférieure à 30 % n'est pas distinguée du bruit de comptage.
- Une seule caméra, les deux sens de circulation sont additionnés (`direction: both`).
- Calibration faite sur une fenêtre de trafic normal supposée telle : si la calibration est
  faite un jour d'incident, toutes les fenêtres suivantes sont faussées.
