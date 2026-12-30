#!/usr/bin/env python3
"""
Pont vers Blender : envoie du code Python à l'addon « MCP for Blender ».

Ce module ne contient aucun code de l'addon (GPL-3.0). Il parle seulement au
protocole TCP local que l'addon ouvre quand Blender est lancé avec l'addon
activé : un message JSON {"type": ..., "params": {...}} et une réponse JSON
{"status": "success" | "error", "result": ...} ou {"status": "error", "message": ...}.

Prérequis :
    1. Blender 3.0+ installé.
    2. L'addon installé et activé : `uvx mcp-for-blender install-addon`, puis
       Edit > Preferences > Add-ons > « MCP for Blender ».
    3. Blender ouvert, serveur démarré (touche N dans la vue 3D, onglet
       « MCP for Blender », bouton « Start MCP Server »).

Usage :
    python blender/blender_bridge.py --ping
    python blender/blender_bridge.py --scene-info
    python blender/blender_bridge.py --run blender/build_scene.py

Variables : BLENDER_HOST (défaut 127.0.0.1), BLENDER_PORT (défaut 9876).
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from pathlib import Path
from typing import Any

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9876
TIMEOUT = 600.0  # un rendu peut durer longtemps


class BlenderError(RuntimeError):
    """Erreur renvoyée par Blender ou transport impossible."""


class BlenderBridge:
    def __init__(self, host: str | None = None, port: int | None = None, timeout: float = TIMEOUT):
        self.host = host or os.getenv("BLENDER_HOST", DEFAULT_HOST)
        self.port = int(port or os.getenv("BLENDER_PORT", DEFAULT_PORT))
        self.timeout = timeout

    def send(self, command_type: str, params: dict[str, Any] | None = None) -> Any:
        """Envoie une commande et renvoie `result` (ou lève BlenderError)."""
        payload = json.dumps({"type": command_type, "params": params or {}}).encode("utf-8")
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
                sock.sendall(payload)
                raw = _receive_json(sock)
        except (OSError, ConnectionError) as exc:
            raise BlenderError(
                f"Impossible de joindre Blender sur {self.host}:{self.port} ({exc}). "
                "Vérifiez que Blender est ouvert et que le serveur MCP est démarré."
            ) from exc

        response = json.loads(raw.decode("utf-8"))
        if response.get("status") == "error":
            raise BlenderError(_format_error(response.get("message", "Erreur inconnue de Blender")))
        return response.get("result", {})

    def ping(self) -> bool:
        return bool(self.send("ping").get("pong"))

    def scene_info(self) -> Any:
        return self.send("get_scene_info")

    def run_code(self, code: str) -> str:
        """Exécute du code Python dans Blender. Renvoie ce que le code a affiché (print)."""
        result = self.send("execute_code", {"code": code})
        return result.get("result", "") if isinstance(result, dict) else str(result)

    def run_file(self, path: Path) -> str:
        return self.run_code(path.read_text(encoding="utf-8"))


def _format_error(message: str) -> str:
    """Les erreurs de code arrivent en JSON (type, message, traceback) : on les rend lisibles."""
    try:
        detail = json.loads(message)
    except (TypeError, json.JSONDecodeError):
        return message
    if not isinstance(detail, dict) or "exception_type" not in detail:
        return message
    text = f"{detail['exception_type']}: {detail.get('message', '')}"
    traceback = detail.get("traceback", "").strip()
    return f"{text}\n{traceback}" if traceback else text


def _receive_json(sock: socket.socket, buffer_size: int = 8192) -> bytes:
    """Lit jusqu'à obtenir un JSON complet (la réponse n'a pas de délimiteur)."""
    chunks: list[bytes] = []
    while True:
        chunk = sock.recv(buffer_size)
        if not chunk:
            break
        chunks.append(chunk)
        data = b"".join(chunks)
        try:
            json.loads(data.decode("utf-8"))
            return data
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
    if not chunks:
        raise BlenderError("Blender a fermé la connexion sans répondre.")
    raise BlenderError("Réponse JSON incomplète reçue de Blender.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pilote Blender via l'addon MCP for Blender.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ping", action="store_true", help="Vérifie la connexion.")
    group.add_argument("--scene-info", action="store_true", help="Affiche le résumé de la scène.")
    group.add_argument("--run", type=Path, metavar="SCRIPT.py", help="Exécute un script Python dans Blender.")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args(argv)

    bridge = BlenderBridge(args.host, args.port)
    try:
        if args.ping:
            print("Blender répond." if bridge.ping() else "Réponse inattendue.")
        elif args.scene_info:
            print(json.dumps(bridge.scene_info(), indent=2, ensure_ascii=False))
        else:
            if not args.run.is_file():
                raise BlenderError(f"Script introuvable : {args.run}")
            output = bridge.run_file(args.run)
            if output:
                print(output, end="" if output.endswith("\n") else "\n")
            print("Script exécuté dans Blender.")
    except BlenderError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
