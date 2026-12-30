#!/usr/bin/env python3
"""
Génère des clips vidéo via une API externe à partir d'une liste de prompts,
télécharge les fichiers, puis les assemble en une seule vidéo 1080p avec ffmpeg.

Configuration (variables d'environnement) :
    API_KEY            Clé d'API (obligatoire)
    VIDEO_API_BASE_URL URL de base de l'API vidéo (obligatoire)
    VIDEO_API_SUBMIT_PATH  Chemin de soumission (défaut : /generations)
    VIDEO_API_STATUS_PATH  Chemin de statut, "{id}" remplacé (défaut : /generations/{id})
    CLIP_DURATION      Durée demandée par clip, en secondes (défaut : 5)
    POLL_INTERVAL      Intervalle entre deux vérifications de statut (défaut : 5)
    POLL_TIMEOUT       Attente maximale par clip, en secondes (défaut : 600)
    FFMPEG_BIN         Chemin vers ffmpeg (défaut : ffmpeg)

Usage :
    python main.py --prompts prompts.txt --output output/final_1080p.mp4
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

LOG = logging.getLogger("video-assembler")

WIDTH, HEIGHT = 1920, 1080
FPS = 30
HTTP_TIMEOUT = 60
TERMINAL_OK = {"succeeded", "completed", "done", "success"}
TERMINAL_KO = {"failed", "error", "cancelled", "canceled"}


class ConfigError(RuntimeError):
    """Configuration manquante ou invalide."""


class GenerationError(RuntimeError):
    """Échec d'une génération côté API."""


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
def load_config(provider: str = "api") -> dict:
    api_key = os.getenv("API_KEY", "").strip()
    base_url = os.getenv("VIDEO_API_BASE_URL", "").strip().rstrip("/")

    if provider == "api":
        if not api_key:
            raise ConfigError("La variable d'environnement API_KEY n'est pas définie.")
        if not base_url:
            raise ConfigError("La variable VIDEO_API_BASE_URL n'est pas définie.")

    return {
        "provider": provider,
        "api_key": api_key,
        "base_url": base_url,
        "submit_path": os.getenv("VIDEO_API_SUBMIT_PATH", "/generations"),
        "status_path": os.getenv("VIDEO_API_STATUS_PATH", "/generations/{id}"),
        "clip_duration": int(os.getenv("CLIP_DURATION", "5")),
        "poll_interval": float(os.getenv("POLL_INTERVAL", "5")),
        "poll_timeout": float(os.getenv("POLL_TIMEOUT", "600")),
        "ffmpeg_bin": os.getenv("FFMPEG_BIN", "ffmpeg"),
    }


def read_prompts(path: Path) -> list[str]:
    """Lit un prompt par ligne, ignore les lignes vides et les commentaires (#)."""
    if not path.is_file():
        raise ConfigError(f"Fichier de prompts introuvable : {path}")
    prompts = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            prompts.append(line)
    if not prompts:
        raise ConfigError(f"Aucun prompt valide dans {path}")
    return prompts


# --------------------------------------------------------------------------- #
# Client API vidéo
# --------------------------------------------------------------------------- #
class VideoApiClient:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.session = requests.Session()
        self.session.headers.update(
            {"Authorization": f"Bearer {cfg['api_key']}", "Accept": "application/json"}
        )

    def submit(self, prompt: str) -> str:
        """Demande la génération d'un clip et renvoie son identifiant."""
        url = f"{self.cfg['base_url']}{self.cfg['submit_path']}"
        payload = {
            "prompt": prompt,
            "duration": self.cfg["clip_duration"],
            "resolution": f"{WIDTH}x{HEIGHT}",
        }
        resp = self._request("POST", url, json=payload)
        job_id = resp.get("id")
        if not job_id:
            raise GenerationError(f"Réponse de soumission sans 'id' : {resp}")
        return str(job_id)

    def wait_for_video(self, job_id: str) -> str:
        """Interroge le statut jusqu'à obtenir une URL de vidéo. Renvoie l'URL."""
        url = f"{self.cfg['base_url']}{self.cfg['status_path'].format(id=job_id)}"
        deadline = time.monotonic() + self.cfg["poll_timeout"]
        while True:
            data = self._request("GET", url)
            status = str(data.get("status", "")).lower()
            if status in TERMINAL_OK:
                video_url = data.get("video_url") or (data.get("output") or {}).get("url")
                if not video_url:
                    raise GenerationError(f"Job {job_id} terminé sans URL de vidéo.")
                return video_url
            if status in TERMINAL_KO:
                raise GenerationError(f"Job {job_id} en échec : {data.get('error', status)}")
            if time.monotonic() > deadline:
                raise GenerationError(f"Délai dépassé pour le job {job_id}.")
            LOG.info("Job %s en cours (%s)…", job_id, status or "inconnu")
            time.sleep(self.cfg["poll_interval"])

    def _request(self, method: str, url: str, **kwargs) -> dict:
        last_exc: Exception | None = None
        for attempt in range(1, 4):
            try:
                resp = self.session.request(method, url, timeout=HTTP_TIMEOUT, **kwargs)
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
                resp.raise_for_status()
                return resp.json()
            except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as exc:
                last_exc = exc
                if attempt < 3:
                    LOG.warning("Tentative %d échouée (%s), nouvelle tentative…", attempt, exc)
                    time.sleep(2 ** attempt)
        raise GenerationError(f"Requête {method} {url} échouée : {last_exc}")


def download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=HTTP_TIMEOUT) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                fh.write(chunk)
    tmp.replace(dest)
    return dest


# --------------------------------------------------------------------------- #
# Assemblage ffmpeg
# --------------------------------------------------------------------------- #
def _stable_videos(folder: Path) -> list[Path]:
    """Fichiers .mp4 du dossier, triés par date de création, dont la taille ne change plus."""
    files = [p for p in folder.glob("*.mp4") if p.is_file()]
    files.sort(key=lambda p: (p.stat().st_mtime, p.name))
    return files


def wait_for_wangp_clips(folder: Path, expected: int, poll: float, timeout: float) -> list[Path]:
    """
    Attend que WanGP ait écrit `expected` clips .mp4 dans `folder`.
    Un fichier n'est retenu que si sa taille est identique à deux relevés
    successifs (évite de lire un fichier encore en cours d'écriture).
    Renvoie les clips dans l'ordre de création.
    """
    if not folder.is_dir():
        raise ConfigError(f"Dossier de sortie WanGP introuvable : {folder}")

    deadline = time.monotonic() + timeout
    last_sizes: dict[Path, int] = {}
    while True:
        ready: list[Path] = []
        sizes: dict[Path, int] = {}
        for path in _stable_videos(folder):
            size = path.stat().st_size
            sizes[path] = size
            if size > 0 and last_sizes.get(path) == size:
                ready.append(path)
        last_sizes = sizes

        if len(ready) >= expected:
            return ready[:expected]
        if time.monotonic() > deadline:
            raise GenerationError(
                f"Délai dépassé : {len(ready)}/{expected} clip(s) trouvés dans {folder}."
            )
        LOG.info("En attente des clips WanGP : %d/%d", len(ready), expected)
        time.sleep(poll)


def check_ffmpeg(ffmpeg_bin: str) -> str:
    path = shutil.which(ffmpeg_bin) or (ffmpeg_bin if Path(ffmpeg_bin).is_file() else None)
    if not path:
        raise ConfigError(
            f"ffmpeg introuvable ({ffmpeg_bin}). Installez-le ou définissez FFMPEG_BIN."
        )
    return path


def assemble_1080p(ffmpeg: str, clips: list[Path], output: Path) -> Path:
    """
    Concatène les clips en 1920x1080 / 30 fps.
    Chaque clip est mis à l'échelle en conservant le ratio, puis centré
    dans un cadre 1080p avec des bandes noires si nécessaire.
    """
    if not clips:
        raise ValueError("Aucun clip à assembler.")
    output.parent.mkdir(parents=True, exist_ok=True)

    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    for clip in clips:
        cmd += ["-i", str(clip)]

    filters = []
    for i in range(len(clips)):
        filters.append(
            f"[{i}:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"setsar=1,fps={FPS},format=yuv420p[v{i}];"
            f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}]"
        )
    concat_inputs = "".join(f"[v{i}][a{i}]" for i in range(len(clips)))
    filters.append(f"{concat_inputs}concat=n={len(clips)}:v=1:a=1[outv][outa]")

    cmd += [
        "-filter_complex", ";".join(filters),
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        str(output),
    ]
    LOG.info("Assemblage de %d clip(s) en 1080p…", len(clips))
    subprocess.run(cmd, check=True)
    return output


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def finalize(pairs: list[tuple[Path, str]], output: Path, cfg: dict, assembler: str) -> Path:
    """Assemble les clips (chemin, sous-titre) avec ffmpeg ou HyperFrames."""
    if assembler == "hyperframes":
        from hyperframes_assembler import HyperFramesError, assemble as hf_assemble

        try:
            return hf_assemble(pairs, output, output.parent / "hf_project")
        except HyperFramesError as exc:
            raise ConfigError(str(exc)) from exc
    ffmpeg = check_ffmpeg(cfg["ffmpeg_bin"])
    return assemble_1080p(ffmpeg, [clip for clip, _ in pairs], output)


def run(prompts: list[str], output: Path, downloads_dir: Path, cfg: dict,
        assembler: str = "ffmpeg") -> Path:
    client = VideoApiClient(cfg)

    pairs: list[tuple[Path, str]] = []
    for idx, prompt in enumerate(prompts, start=1):
        LOG.info("[%d/%d] Soumission : %s", idx, len(prompts), prompt)
        try:
            job_id = client.submit(prompt)
            video_url = client.wait_for_video(job_id)
            clip_path = download(video_url, downloads_dir / f"clip_{idx:03d}.mp4")
            LOG.info("Clip téléchargé : %s", clip_path)
            pairs.append((clip_path, prompt))
        except GenerationError as exc:
            LOG.error("Prompt %d ignoré : %s", idx, exc)

    if not pairs:
        raise GenerationError("Aucun clip généré : rien à assembler.")

    return finalize(pairs, output, cfg, assembler)


def run_wangp(prompts: list[str], output: Path, wangp_dir: Path, cfg: dict,
              assembler: str = "ffmpeg") -> Path:
    """
    Mode WanGP : WanGP écrit ses clips .mp4 dans `wangp_dir` (un par prompt,
    dans l'ordre de la liste). Le script attend ces fichiers, puis les assemble.
    Les fichiers source ne sont ni déplacés ni modifiés.
    """
    LOG.info("Mode WanGP : attente de %d clip(s) dans %s", len(prompts), wangp_dir)
    clips = wait_for_wangp_clips(
        wangp_dir, len(prompts), cfg["poll_interval"], cfg["poll_timeout"]
    )
    return finalize(list(zip(clips, prompts)), output, cfg, assembler)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Génère et assemble des clips vidéo en 1080p.")
    p.add_argument("--provider", choices=["api", "wangp"], default="api",
                   help="api : génération via l'API externe (défaut). "
                        "wangp : lit les clips déjà produits par WanGP.")
    p.add_argument("--prompts", type=Path, default=Path("prompts.txt"),
                   help="Fichier texte, un prompt par ligne (défaut : prompts.txt)")
    p.add_argument("--output", type=Path, default=Path("output/final_1080p.mp4"),
                   help="Fichier vidéo final (défaut : output/final_1080p.mp4)")
    p.add_argument("--downloads", type=Path, default=Path("downloads"),
                   help="Dossier des clips téléchargés, mode api (défaut : downloads)")
    p.add_argument("--assembler", choices=["ffmpeg", "hyperframes"], default="ffmpeg",
                   help="ffmpeg : concaténation simple (défaut). hyperframes : composition "
                        "HTML avec sous-titres et fondus, rendue par HyperFrames.")
    p.add_argument("--wangp-dir", type=Path, default=None,
                   help="Dossier de sortie WanGP, mode wangp "
                        "(défaut : variable WANGP_OUTPUT_DIR)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args(argv)
    try:
        cfg = load_config(args.provider)
        prompts = read_prompts(args.prompts)
        if args.provider == "wangp":
            wangp_dir = args.wangp_dir or Path(os.getenv("WANGP_OUTPUT_DIR", "").strip() or "")
            if not str(wangp_dir) or str(wangp_dir) == ".":
                raise ConfigError(
                    "Mode wangp : indiquez --wangp-dir ou définissez WANGP_OUTPUT_DIR."
                )
            final = run_wangp(prompts, args.output, wangp_dir, cfg, args.assembler)
        else:
            final = run(prompts, args.output, args.downloads, cfg, args.assembler)
    except (ConfigError, GenerationError) as exc:
        LOG.error("%s", exc)
        return 1
    except subprocess.CalledProcessError as exc:
        LOG.error("ffmpeg a échoué (code %d).", exc.returncode)
        return 1
    LOG.info("Vidéo finale : %s", final)
    return 0


if __name__ == "__main__":
    sys.exit(main())
