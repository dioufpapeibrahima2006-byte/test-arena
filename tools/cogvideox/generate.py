#!/usr/bin/env python3
"""
Génération vidéo locale avec CogVideoX (diffusers). Demande un GPU NVIDIA.

Deux modes :
  t2v : texte -> vidéo, modèle THUDM/CogVideoX-2b (le plus léger, sans image d'entrée)
  i2v : image + texte -> vidéo, modèle THUDM/CogVideoX-5b-I2V (anime une photo existante)

Exemples :
  python tools/cogvideox/generate.py t2v --prompt "A fisherman mending a net at sunrise, cinematic" -o out/t2v.mp4
  python tools/cogvideox/generate.py i2v --image showcase/story-test/assets/scene2_aminata.png \
         --prompt "A young woman looks at the ocean, gentle breeze, slow camera push-in" -o out/i2v.mp4

Prérequis (machine avec GPU NVIDIA et accès à Hugging Face) :
  pip install torch --index-url https://download.pytorch.org/whl/cu121   # ou la version CUDA de votre pilote
  pip install diffusers transformers accelerate imageio-ffmpeg pillow

Les prompts doivent être en anglais (le modèle est entraîné sur de l'anglais).
Sortie : 49 images à 8 fps (environ 6 s), comme la configuration de référence de diffusers.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

MODELS = {
    "t2v": "THUDM/CogVideoX-2b",
    "i2v": "THUDM/CogVideoX-5b-I2V",
}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="mode", required=True)
    for mode in ("t2v", "i2v"):
        sp = sub.add_parser(mode)
        sp.add_argument("--prompt", required=True, help="Prompt en anglais")
        sp.add_argument("--negative-prompt", default="", help="Éléments à éviter")
        sp.add_argument("-o", "--output", type=Path, required=True, help="Fichier MP4 de sortie")
        sp.add_argument("--steps", type=int, default=50)
        sp.add_argument("--guidance", type=float, default=6.0)
        sp.add_argument("--seed", type=int, default=42)
        sp.add_argument("--fps", type=int, default=8)
        if mode == "i2v":
            sp.add_argument("--image", type=Path, required=True, help="Image de départ (PNG ou JPG)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        import torch
        from diffusers.utils import export_to_video
    except ImportError as exc:
        print(f"Dépendance manquante : {exc}. Voir les prérequis en tête du fichier.", file=sys.stderr)
        return 1

    if not torch.cuda.is_available():
        print("Aucun GPU CUDA détecté : CogVideoX ne peut pas tourner ici.", file=sys.stderr)
        return 1

    generator = torch.Generator(device="cuda").manual_seed(args.seed)
    common = dict(
        prompt=args.prompt,
        negative_prompt=args.negative_prompt or None,
        num_inference_steps=args.steps,
        num_frames=49,
        guidance_scale=args.guidance,
        generator=generator,
    )

    if args.mode == "t2v":
        from diffusers import CogVideoXPipeline
        pipe = CogVideoXPipeline.from_pretrained(MODELS["t2v"], torch_dtype=torch.float16)
        frames = None
    else:
        from diffusers import CogVideoXImageToVideoPipeline
        from diffusers.utils import load_image
        pipe = CogVideoXImageToVideoPipeline.from_pretrained(MODELS["i2v"], torch_dtype=torch.bfloat16)
        common["image"] = load_image(str(args.image))

    # Réduction de mémoire : décharge sur CPU et découpage du VAE
    pipe.enable_model_cpu_offload()
    pipe.vae.enable_tiling()
    pipe.vae.enable_slicing()

    video = pipe(**common).frames[0]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    export_to_video(video, str(args.output), fps=args.fps)
    print(f"Vidéo écrite : {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
