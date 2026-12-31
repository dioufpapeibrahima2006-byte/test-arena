#!/usr/bin/env python3
"""
Exécute un script Blender sans interface, avec le module `bpy` (pip install bpy).

Usage :
    python blender/run_headless.py blender/build_scene.py

Le module bpy ne lance pas la boucle d'événements de Blender : l'addon MCP,
qui s'appuie sur cette boucle, ne peut donc pas tourner ici. Le lanceur exécute
le script directement, puis quitte sans attendre le nettoyage de bpy (qui peut
bloquer sur certaines installations).

Bibliothèques : bpy a besoin de libGL et des bibliothèques X11 (Linux) ; sans
elles, l'import échoue. Ce lanceur ne les installe pas.
"""

import os
import sys
import time
import traceback
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Usage : python blender/run_headless.py SCRIPT.py", file=sys.stderr)
        return 2
    script = Path(argv[1])
    if not script.is_file():
        print(f"Script introuvable : {script}", file=sys.stderr)
        return 2

    try:
        import bpy  # noqa: F401  (import tardif : échoue proprement si bpy est absent)
    except ImportError as exc:
        print(f"bpy introuvable ou non chargeable : {exc}", file=sys.stderr)
        return 1

    namespace = {"__name__": "__main__", "__file__": str(script)}
    started = time.time()
    code = 0
    try:
        exec(compile(script.read_text(encoding="utf-8"), str(script), "exec"), namespace)
    except SystemExit as exc:
        code = int(exc.code or 0)
    except Exception:
        traceback.print_exc()
        code = 1
    print(f"Durée : {time.time() - started:.1f} s")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
