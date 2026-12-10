# Données

Les vidéos ne sont **pas** versionnées. Copier les fichiers localement dans `data/videos/`.

## Vidéo de test du projet

| Fichier | Source | Caractéristiques |
|---|---|---|
| `data/videos/test_15min.mp4` | Caltrans, flux public `https://wzmedia.dot.ca.gov/D12/WB22CITYDR.stream/playlist.m3u8` (SR-22 WB @ City Dr, Orange, CA) | 768×432, 24,5 fps, 23 272 frames, **15 min 50 s**, 98 Mo |
| `data/videos/backup_15min.mp4` | Caltrans, autre caméra du district 12 | 720×480, 17,0 fps, 15 min 50 s, 65 Mo |

Téléchargement (les flux Caltrans sont publics, à usage non commercial) :

```bash
ffmpeg -i "https://wzmedia.dot.ca.gov/D12/WB22CITYDR.stream/playlist.m3u8" \
       -t 950 -c copy data/videos/test_15min.mp4
```

Contrôle qualité effectué : 2 trous de 9,6 s dans le flux source (vers 5:30 et 15:16), soit
19,2 s sur 950 s (2 %). Ces trous sont **conservés volontairement** : ils servent de cas de test
« données manquantes » (le système ne doit pas produire d'alerte).

## Choix de la caméra

18 caméras Caltrans ont été testées avec YOLOv8n sur 60 s. La caméra retenue donne en moyenne
11,7 détections par frame et 97 franchissements par minute à `imgsz=640`, 5 fps — assez de
véhicules pour que la mesure soit stable sur une fenêtre de 5 minutes.

## Autres sources possibles

- **Vidéo du professeur** : à demander en premier, c'est le cas d'usage réel.
- **UA-DETRAC** : vidéos de surveillance routière annotées (rechercher « UA-DETRAC dataset »).
- **BIT-Vehicle** : images classées par type de véhicule.
- **COCO** : classes `car` et `truck` (YOLO est déjà pré-entraîné dessus).
- N'importe quelle vidéo de caméra fixe de route (≥ 5 min) convient pour les premiers essais.

## Le problème de l'historique

Le profil de référence demande 4 à 8 semaines d'observations. Aucune donnée réelle
d'entraînement n'étant disponible, l'historique est **synthétique**
(`src/synthetic/generate_history.py` : 42 jours, créneaux de 5 min, forme journalière et bruit).
La vidéo réelle sert à valider la chaîne vision et la calibration.

Conséquence mesurée : le profil synthétique vaut ~130 véhicules par fenêtre là où la caméra
réelle en voit ~350. D'où la calibration `k = débit réel / débit synthétique`
(table `calibrations`), sans laquelle toutes les fenêtres normales paraîtraient anormales.

À dire explicitement dans le rapport : le profil est synthétique, seule la mesure est réelle.

## Fichiers partagés

Lien vers le drive de l'équipe : _à remplir_.
