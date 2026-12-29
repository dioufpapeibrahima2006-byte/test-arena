# test-arena

Script Python qui génère des clips vidéo via une API externe à partir d'une liste de prompts, télécharge les fichiers, puis les assemble en une seule vidéo **1920×1080 (Full HD)** avec `ffmpeg`.

## Fonctionnement

1. Lit `API_KEY` depuis l'environnement (`os.getenv`).
2. Lit les prompts, un par ligne, dans `prompts.txt`.
3. Pour chaque prompt : soumet la génération à l'API, interroge son statut jusqu'à la fin, puis télécharge le clip dans `downloads/`.
4. Normalise chaque clip en 1920×1080, 30 fps, audio stéréo 48 kHz (bandes noires si le ratio diffère).
5. Concatène les clips dans `output/final_1080p.mp4` (H.264 + AAC).

Un prompt en échec est journalisé et ignoré ; le script continue avec les autres.

## Prérequis

- Python 3.9+
- **ffmpeg** installé et accessible dans le `PATH` (ou via `FFMPEG_BIN`)
  - Debian/Ubuntu : `sudo apt install ffmpeg`
  - macOS : `brew install ffmpeg`
  - Windows : `winget install ffmpeg`
- Une clé d'API pour le fournisseur vidéo utilisé

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt
```

## Configuration

Les secrets ne sont jamais écrits dans le code. Définissez-les dans votre shell, ou dans un fichier `.env` (ignoré par Git) chargé par votre outil habituel.

| Variable | Obligatoire | Défaut | Rôle |
|---|---|---|---|
| `API_KEY` | oui | – | Clé d'API, envoyée en `Authorization: Bearer …` |
| `VIDEO_API_BASE_URL` | oui | – | URL de base de l'API vidéo, ex. `https://api.exemple.com/v1` |
| `VIDEO_API_SUBMIT_PATH` | non | `/generations` | Chemin de soumission (POST) |
| `VIDEO_API_STATUS_PATH` | non | `/generations/{id}` | Chemin de statut (GET), `{id}` est remplacé |
| `CLIP_DURATION` | non | `5` | Durée demandée par clip (secondes) |
| `POLL_INTERVAL` | non | `5` | Délai entre deux vérifications de statut (secondes) |
| `POLL_TIMEOUT` | non | `600` | Attente maximale par clip (secondes) |
| `FFMPEG_BIN` | non | `ffmpeg` | Chemin vers l'exécutable ffmpeg |

```bash
export API_KEY="votre_clé"
export VIDEO_API_BASE_URL="https://api.exemple.com/v1"
```

### Contrat attendu de l'API

Le client est générique. Adaptez les chemins et les noms de champs à votre fournisseur si besoin :

- **Soumission** — `POST {BASE}{SUBMIT_PATH}` avec le JSON
  `{"prompt": "...", "duration": 5, "resolution": "1920x1080"}`
  → réponse contenant `id`.
- **Statut** — `GET {BASE}{STATUS_PATH}` → réponse contenant `status`
  (`succeeded`/`completed`/`done` pour réussi, `failed`/`error`/`cancelled` pour échec)
  et l'URL de la vidéo dans `video_url` ou `output.url`.

Si votre fournisseur utilise d'autres noms de champs, modifiez les méthodes `submit` et `wait_for_video` de `VideoApiClient` dans `main.py`.

## Utilisation

```bash
python main.py                                  # lit prompts.txt
python main.py --prompts mes_prompts.txt \
               --output output/video.mp4 \
               --downloads downloads
```

Options :

- `--prompts` : fichier de prompts (défaut `prompts.txt`)
- `--output` : vidéo finale (défaut `output/final_1080p.mp4`)
- `--downloads` : dossier des clips bruts (défaut `downloads/`)

Format du fichier de prompts : un prompt par ligne. Les lignes vides et celles commençant par `#` sont ignorées.

Code de sortie : `0` en cas de succès, `1` en cas d'erreur de configuration, de génération ou de ffmpeg.

## Structure

```
.
├── main.py            # Script principal
├── requirements.txt   # Dépendances Python (requests)
├── prompts.txt        # Exemple de liste de prompts
├── README.md
├── downloads/         # Clips téléchargés (généré, ignoré par Git)
└── output/            # Vidéo finale (généré, ignoré par Git)
```

## Limites connues

- Les appels sont séquentiels : la génération de N clips prend environ N × temps de rendu.
- Les clips sont re-encodés lors de l'assemblage, ce qui peut prendre du temps sur de longues listes.
- Le script suppose que l'API renvoie une vidéo directement téléchargeable (URL HTTP(S) sans authentification supplémentaire).
