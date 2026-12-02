# -*- coding: utf-8 -*-
"""Pont JS ↔ pywebview : dialogues fichiers natifs Windows."""
from __future__ import annotations

from typing import Any


AUDIO_FILE_TYPES = (
    "Fichiers audio (*.mp3;*.wav;*.flac;*.ogg;*.m4a;*.aac)",
    "Tous les fichiers (*.*)",
)


class StudioBridge:
    """Exposé via webview.create_window(..., js_api=StudioBridge())."""

    def pick_audio_files(self, multiple: bool = False) -> dict[str, Any]:
        """Ouvre le sélecteur Windows (1 fichier ou multi)."""
        try:
            import webview
        except ImportError:
            return {"ok": False, "error": "pywebview indisponible", "paths": []}
        if not webview.windows:
            return {"ok": False, "error": "Fenêtre Studio indisponible", "paths": []}
        window = webview.windows[0]
        result = window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=bool(multiple),
            file_types=AUDIO_FILE_TYPES,
        )
        paths = [str(p) for p in (result or []) if p]
        return {"ok": True, "paths": paths}

    def pick_audio_folder(self) -> dict[str, Any]:
        """Ouvre le sélecteur de dossier Windows."""
        try:
            import webview
        except ImportError:
            return {"ok": False, "error": "pywebview indisponible", "paths": [], "folder": ""}
        if not webview.windows:
            return {"ok": False, "error": "Fenêtre Studio indisponible", "paths": [], "folder": ""}
        window = webview.windows[0]
        result = window.create_file_dialog(webview.FOLDER_DIALOG)
        folder = ""
        if result:
            folder = str(result[0] if isinstance(result, (list, tuple)) else result)
        return {"ok": True, "folder": folder, "paths": [folder] if folder else []}
