"""
Assemblage des clips en vidéo 1080p avec HyperFrames (HTML -> MP4).

Le module génère une composition HTML (un <video> par clip, enchaînés dans le
temps, fondus au noir et sous-titres « lower third ») puis appelle le CLI
`hyperframes render` pour produire le MP4.

Prérequis :
    - Node.js 22.19+ et `npm install` à la racine du dépôt (HyperFrames + GSAP)
    - ffprobe dans le PATH (ou FFPROBE_BIN)
    - Chrome/Chromium : HYPERFRAMES_BROWSER_PATH si HyperFrames ne peut pas
      télécharger chrome-headless-shell (voir README)
"""

from __future__ import annotations

import html
import json
import logging
import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

LOG = logging.getLogger("hyperframes")

ROOT = Path(__file__).resolve().parent
HF_VERSION = "0.10.81"  # version publiée sur npm (le dépôt HyperFrames est en 0.10.82)
WIDTH, HEIGHT = 1920, 1080
FPS = 30
FADE = 0.5            # fondu au noir entre deux clips, en secondes
CAPTION_MAX = 4.0     # durée maximale d'un sous-titre à l'écran
CAPTION_FADE = 0.4


class HyperFramesError(RuntimeError):
    """Erreur de configuration ou de rendu HyperFrames."""


@dataclass(frozen=True)
class Clip:
    path: Path
    caption: str
    duration: float
    has_audio: bool


# --------------------------------------------------------------------------- #
# Outils externes
# --------------------------------------------------------------------------- #
def hyperframes_cmd() -> list[str]:
    """Commande du CLI : HYPERFRAMES_BIN, puis l'install locale, puis npx."""
    override = os.getenv("HYPERFRAMES_BIN", "").strip()
    if override:
        return shlex.split(override)
    local = ROOT / "node_modules" / ".bin" / "hyperframes"
    if local.exists():
        return [str(local)]
    if shutil.which("npx"):
        return ["npx", "--yes", f"hyperframes@{HF_VERSION}"]
    raise HyperFramesError(
        "CLI HyperFrames introuvable. Lancez `npm install` à la racine du dépôt "
        "(ou définissez HYPERFRAMES_BIN)."
    )


def gsap_source() -> Path:
    path = ROOT / "node_modules" / "gsap" / "dist" / "gsap.min.js"
    if not path.is_file():
        raise HyperFramesError(
            "GSAP introuvable. Lancez `npm install` à la racine du dépôt."
        )
    return path


def ffprobe_bin() -> str:
    override = os.getenv("FFPROBE_BIN", "").strip()
    found = override or shutil.which("ffprobe")
    if not found:
        raise HyperFramesError("ffprobe introuvable (il est fourni avec ffmpeg).")
    return found


def probe(path: Path) -> tuple[float, bool]:
    """Renvoie (durée en secondes, présence d'une piste audio)."""
    out = subprocess.run(
        [ffprobe_bin(), "-v", "error", "-show_entries",
         "format=duration:stream=codec_type", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(out.stdout)
    duration = float(data["format"]["duration"])
    has_audio = any(s.get("codec_type") == "audio" for s in data.get("streams", []))
    return duration, has_audio


# --------------------------------------------------------------------------- #
# Génération de la composition
# --------------------------------------------------------------------------- #
def _css() -> str:
    return f"""
      :root {{ --ground: #000; --ink: #fff; --font: Inter, sans-serif; }}
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: {WIDTH}px; height: {HEIGHT}px; overflow: hidden; background: var(--ground); }}
      #root {{ position: relative; width: {WIDTH}px; height: {HEIGHT}px; overflow: hidden; background: var(--ground); }}
      #root video.clip {{ position: absolute; left: 0; top: 0; width: {WIDTH}px; height: {HEIGHT}px; object-fit: contain; background: var(--ground); }}
      .caption {{ position: absolute; left: 0; right: 0; bottom: 96px; display: flex; justify-content: center; }}
      .caption p {{ max-width: 1560px; padding: 16px 28px; border-radius: 12px; background: rgba(0,0,0,0.6);
                    color: var(--ink); font-family: var(--font); font-size: 44px; font-weight: 600; line-height: 1.25;
                    text-align: center; }}
    """


def build_composition(project: Path, clips: list[Clip]) -> float:
    """
    Écrit project/index.html et copie les clips dans project/assets/clips/.
    Renvoie la durée totale de la vidéo.
    """
    if not clips:
        raise HyperFramesError("Aucun clip à assembler.")

    clips_dir = project / "assets" / "clips"
    assets_dir = project / "assets"
    # Seuls les fichiers générés par ce module sont remplacés.
    if clips_dir.exists():
        shutil.rmtree(clips_dir)
    clips_dir.mkdir(parents=True)
    assets_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(gsap_source(), assets_dir / "gsap.min.js")

    videos: list[str] = []
    captions: list[str] = []
    tweens: list[str] = []
    t = 0.0

    for i, clip in enumerate(clips, start=1):
        name = f"clip_{i:03d}.mp4"
        shutil.copy2(clip.path, clips_dir / name)
        vid = f"v{i:03d}"
        dur = clip.duration
        audio_attr = 'data-has-audio="true"' if clip.has_audio else "muted"
        videos.append(
            f'<video id="{vid}" class="clip" src="assets/clips/{name}" '
            f'data-start="{t:.3f}" data-duration="{dur:.3f}" data-track-index="0" '
            f'playsinline {audio_attr}></video>'
        )
        # Fondu au noir d'entrée et de sortie (opacité seulement, jamais display/visibility).
        tweens.append(f'tl.fromTo("#{vid}", {{ opacity: 0 }}, {{ opacity: 1, duration: {FADE}, ease: "none" }}, {t:.3f});')
        tweens.append(f'tl.to("#{vid}", {{ opacity: 0, duration: {FADE}, ease: "none" }}, {t + dur - FADE:.3f});')

        if clip.caption.strip():
            cap = f"c{i:03d}"
            cap_dur = min(CAPTION_MAX, dur)
            captions.append(
                f'<div id="{cap}" class="clip caption" data-start="{t:.3f}" '
                f'data-duration="{cap_dur:.3f}" data-track-index="1">'
                f'<p>{html.escape(clip.caption.strip())}</p></div>'
            )
            tweens.append(f'tl.fromTo("#{cap}", {{ opacity: 0 }}, {{ opacity: 1, duration: {CAPTION_FADE}, ease: "none" }}, {t:.3f});')
            tweens.append(f'tl.to("#{cap}", {{ opacity: 0, duration: {CAPTION_FADE}, ease: "none" }}, {t + cap_dur - CAPTION_FADE:.3f});')

        t += dur

    total = t
    page = f"""<!doctype html>
<html lang="fr">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={WIDTH}, height={HEIGHT}" />
    <script src="assets/gsap.min.js"></script>
    <style>{_css()}    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{total:.3f}" data-width="{WIDTH}" data-height="{HEIGHT}">
      {chr(10).join("      " + v for v in videos).lstrip()}
      {chr(10).join("      " + c for c in captions).lstrip()}
    </div>
    <script>
      const tl = gsap.timeline({{ paused: true }});
      {chr(10).join("      " + tw for tw in tweens).lstrip()}
      window.__timelines["main"] = tl;
      tl.seek(0);
    </script>
  </body>
</html>
"""
    (project / "index.html").write_text(page, encoding="utf-8")
    (project / "hyperframes.json").write_text(
        json.dumps({"paths": {"assets": "assets"}, "media": {"autoProxy": False}}, indent=2),
        encoding="utf-8",
    )
    return total


# --------------------------------------------------------------------------- #
# Rendu
# --------------------------------------------------------------------------- #
def render(project: Path, output: Path, quality: str = "delivery") -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = hyperframes_cmd() + [
        "render", str(project),
        "-o", str(output),
        "--fps", str(FPS),
        "--quality", quality,
        "--strict",            # échoue si le lint trouve des erreurs
        "--no-wait",           # échoue au lieu d'attendre un autre rendu
    ]
    LOG.info("Rendu HyperFrames 1080p (%s)…", quality)
    try:
        subprocess.run(cmd, check=True, cwd=ROOT)
    except subprocess.CalledProcessError as exc:
        raise HyperFramesError(f"Rendu HyperFrames échoué (code {exc.returncode}).") from exc
    return output


def assemble(pairs: list[tuple[Path, str]], output: Path, project: Path,
             quality: str = "delivery") -> Path:
    """
    pairs : liste (chemin du clip, texte du sous-titre), dans l'ordre de lecture.
    Construit la composition dans `project`, puis rend le MP4 final.
    """
    clips = []
    for path, caption in pairs:
        duration, has_audio = probe(path)
        clips.append(Clip(path=path, caption=caption, duration=duration, has_audio=has_audio))
    total = build_composition(project, clips)
    LOG.info("Composition : %d clip(s), %.1f s au total", len(clips), total)
    return render(project, output, quality)
