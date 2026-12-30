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

### Mode WanGP (`--provider wangp`)

Ce mode ne fait aucun appel réseau et n'utilise pas `API_KEY`. WanGP génère ses clips localement ; le script attend les fichiers `.mp4` dans un dossier, puis les assemble en 1080p.

- Configurez WanGP pour écrire ses sorties dans un dossier dédié, puis indiquez-le avec `--wangp-dir` ou la variable `WANGP_OUTPUT_DIR`.
- Produisez **un clip par prompt**, dans l'ordre de la liste. Les clips sont ordonnés par date de création.
- Le script attend que `N` clips (`N` = nombre de prompts) soient présents et que leur taille soit stable sur deux relevés, ce qui évite de lire un fichier en cours d'écriture.
- `POLL_INTERVAL` règle la fréquence de scrutation. `POLL_TIMEOUT` est ici une **durée totale** d'attente, et non par clip.
- Les fichiers source ne sont ni déplacés ni modifiés.

```bash
export WANGP_OUTPUT_DIR="$HOME/wangp/outputs"
python main.py --provider wangp --prompts prompts.txt
```

## Utilisation

```bash
python main.py                                  # API, lit prompts.txt
python main.py --prompts mes_prompts.txt \
               --output output/video.mp4 \
               --downloads downloads
python main.py --provider wangp --wangp-dir ~/wangp/outputs   # clips WanGP locaux
```

Options :

- `--provider` : `api` (défaut) ou `wangp`
- `--prompts` : fichier de prompts (défaut `prompts.txt`)
- `--output` : vidéo finale (défaut `output/final_1080p.mp4`)
- `--downloads` : dossier des clips bruts, mode `api` (défaut `downloads/`)
- `--wangp-dir` : dossier de sortie WanGP, mode `wangp` (défaut : `WANGP_OUTPUT_DIR`)

Format du fichier de prompts : un prompt par ligne. Les lignes vides et celles commençant par `#` sont ignorées.

Code de sortie : `0` en cas de succès, `1` en cas d'erreur de configuration, de génération ou de ffmpeg.

## Vidéos longues avec HyperFrames (`--assembler hyperframes`)

Par défaut, les clips sont concaténés avec ffmpeg. Avec `--assembler hyperframes`, le script génère une **composition HTML** (un `<video>` par clip, enchaînés dans le temps, fondus au noir, sous-titre reprenant le prompt) puis la rend en MP4 1920×1080 à 30 fps avec [HyperFrames](https://github.com/heygen-com/hyperframes) (Apache-2.0).

HyperFrames n'invente pas de séquences réalistes : il **compose** des clips. Le réalisme vient du générateur (API ou WanGP) ou de vos propres rushes. Pour une vidéo longue, fournissez plus de prompts ou de clips ; le temps de rendu est d'environ 1 à 1,5 fois la durée de la vidéo sur une machine à 2 cœurs, sans GPU.

### Installation

```bash
npm install                         # HyperFrames 0.10.81 et GSAP 3.15.0 (Node.js 22.19+)
npx hyperframes doctor              # vérifie FFmpeg, FFprobe et Chrome
```

- **FFmpeg et FFprobe** doivent être dans le `PATH` (`sudo apt install ffmpeg`, `brew install ffmpeg`).
- **Chrome** : HyperFrames télécharge `chrome-headless-shell` au premier rendu. Si le téléchargement est bloqué, installez Chrome et indiquez-le avec `HYPERFRAMES_BROWSER_PATH=/chemin/vers/chrome`.
- Version HyperFrames : `package.json` épingle `0.10.81`, la dernière version publiée sur npm. Le dépôt HyperFrames est en `0.10.82`, non publiée sur npm au moment de ce choix.

### Utilisation

```bash
python main.py --provider wangp --wangp-dir ~/wangp/outputs --assembler hyperframes
python main.py --assembler hyperframes          # mode api
```

La composition est écrite dans `output/hf_project/` (ignorée par Git) et peut être ouverte avec `npx hyperframes preview output/hf_project` pour vérifier les sous-titres avant le rendu.

### Limites observées

- Les clips doivent avoir une durée lisible (ffprobe). Un clip sans piste audio est rendu muet.
- HyperFrames avertit si les images clés sont espacées (« sparse keyframes ») ; cela ralentit seulement l'aperçu, pas le rendu. Pour les clips de l'API, re-encodez-les si l'aperçu est lent : `ffmpeg -i in.mp4 -c:v libx264 -r 30 -g 30 -keyint_min 30 -movflags +faststart -c:a copy out.mp4`.
- Le rendu capture les images une à une : le temps augmente avec la durée et la résolution du contenu.

## Wan2GP (générateur local)

Le mode `--provider wangp` s'utilise avec [WanGP](https://github.com/deepbeepmeep/WanGP) (anciennement Wan2GP), un générateur vidéo qui tourne sur votre GPU.

- Dépôt officiel : https://github.com/deepbeepmeep/WanGP
- Installation et modèles : suivez le README de WanGP. Les poids des modèles sont téléchargés par WanGP et ne sont **pas** versionnés ici.
- Ce dépôt ne contient aucun code de WanGP et n'utilise pas de sous-module Git : il suffit de pointer `--wangp-dir` vers le dossier de sortie de WanGP.
- Licence : vérifiez la licence du dépôt WanGP avant toute utilisation ou redistribution (GitHub ne la détecte pas automatiquement).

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
- Le sous-titrage n'utilise que le prompt ; pour une narration ou des titres personnalisés, il faudra un fichier de scénario (non implémenté).
- En mode `api`, le script suppose que l'API renvoie une vidéo directement téléchargeable (URL HTTP(S) sans authentification supplémentaire).
