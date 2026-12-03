# -*- coding: utf-8 -*-
"""Pont JS ↔ pywebview : dialogues fichiers natifs Windows."""
from __future__ import annotations

import os
import sys
from typing import Any


AUDIO_FILE_TYPES = (
    "Fichiers audio (*.mp3;*.wav;*.flac;*.ogg;*.m4a;*.aac)",
    "Tous les fichiers (*.*)",
)

# CommDlgExtendedError : buffer trop petit pour la sélection multi.
_FNERR_BUFFERTOOSMALL = 0x3003


def _coerce_multiple(value: Any) -> bool:
    """JS / JSON peuvent envoyer bool, 0/1, ou chaînes — ne jamais perdre le multi."""
    if value is True or value is False:
        return bool(value)
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "many", "multi", "multiple")
    if isinstance(value, (list, tuple)) and value:
        return _coerce_multiple(value[0])
    if isinstance(value, dict):
        if "multiple" in value:
            return _coerce_multiple(value.get("multiple"))
        if "mode" in value:
            return str(value.get("mode") or "").strip().lower() in ("many", "multi", "multiple")
    return False


def _normalize_dialog_paths(result: Any) -> list[str]:
    """Normalise le retour pywebview / Win32 en liste de chemins.

    Critique : si ``result`` est une str (chemin unique), NE PAS itérer caractère
    par caractère — sinon multi/mono cassés et chemins fantômes.
    """
    if result is None:
        return []
    if isinstance(result, str):
        path = result.strip()
        return [path] if path else []
    if isinstance(result, (list, tuple)):
        out: list[str] = []
        for item in result:
            if item is None:
                continue
            if isinstance(item, str):
                path = item.strip()
                if path:
                    out.append(path)
            elif isinstance(item, (list, tuple)) and item:
                out.extend(_normalize_dialog_paths(item))
            else:
                path = str(item).strip()
                if path and path.lower() not in ("none", "null"):
                    out.append(path)
        seen: set[str] = set()
        unique: list[str] = []
        for path in out:
            key = (
                os.path.normcase(os.path.abspath(path))
                if os.path.isabs(path)
                else os.path.normcase(path)
            )
            if key in seen:
                continue
            seen.add(key)
            unique.append(path)
        return unique
    path = str(result).strip()
    return [path] if path else []


def _win32_parse_ofn_buffer(buf: Any, buffer_chars: int) -> list[str]:
    """Lit le buffer OPENFILENAME (multi = dir\\0f1\\0f2\\0\\0)."""
    parts: list[str] = []
    current: list[str] = []
    for i in range(buffer_chars):
        ch = buf[i]
        if ch == "\0":
            if current:
                parts.append("".join(current))
                current = []
            else:
                break
        else:
            current.append(ch)
    if not parts:
        return []
    if len(parts) == 1:
        return [parts[0]]
    directory = parts[0]
    return [os.path.join(directory, name) for name in parts[1:]]


def _win32_owner_hwnd() -> int:
    """HWND propriétaire si on trouve la fenêtre Studio (évite dialogue orphelin)."""
    try:
        import ctypes

        get_fg = getattr(ctypes.windll.user32, "GetForegroundWindow", None)
        if get_fg is None:
            return 0
        hwnd = int(get_fg() or 0)
        return hwnd if hwnd > 0 else 0
    except Exception:
        return 0


def _win32_pick_files(*, multiple: bool, buffer_chars: int | None = None) -> list[str] | None:
    """GetOpenFileNameW — None = API indisponible ; [] = annulation.

    Ne jamais appeler depuis le thread js_api pywebview : le dialogue modal
    gèle (Ouvrir / Annuler ne répondent pas). Réserver ce chemin au fallback
    hors fenêtre pywebview (tests, CLI).
    """
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return None

    OFN_EXPLORER = 0x00080000
    OFN_FILEMUSTEXIST = 0x00001000
    OFN_PATHMUSTEXIST = 0x00000800
    OFN_ALLOWMULTISELECT = 0x00000200
    OFN_HIDEREADONLY = 0x00000004
    OFN_NOCHANGEDIR = 0x00000008

    class OPENFILENAMEW(ctypes.Structure):
        _fields_ = [
            ("lStructSize", wintypes.DWORD),
            ("hwndOwner", wintypes.HWND),
            ("hInstance", wintypes.HINSTANCE),
            ("lpstrFilter", wintypes.LPCWSTR),
            ("lpstrCustomFilter", wintypes.LPWSTR),
            ("nMaxCustFilter", wintypes.DWORD),
            ("nFilterIndex", wintypes.DWORD),
            ("lpstrFile", wintypes.LPWSTR),
            ("nMaxFile", wintypes.DWORD),
            ("lpstrFileTitle", wintypes.LPWSTR),
            ("nMaxFileTitle", wintypes.DWORD),
            ("lpstrInitialDir", wintypes.LPCWSTR),
            ("lpstrTitle", wintypes.LPCWSTR),
            ("Flags", wintypes.DWORD),
            ("nFileOffset", wintypes.WORD),
            ("nFileExtension", wintypes.WORD),
            ("lpstrDefExt", wintypes.LPCWSTR),
            ("lCustData", wintypes.LPARAM),
            ("lpfnHook", ctypes.c_void_p),
            ("lpTemplateName", wintypes.LPCWSTR),
            ("pvReserved", ctypes.c_void_p),
            ("dwReserved", wintypes.DWORD),
            ("FlagsEx", wintypes.DWORD),
        ]

    # Multi : buffer large (FNERR_BUFFERTOOSMALL sinon si beaucoup de ZOOM*.WAV).
    if buffer_chars is None:
        buffer_chars = 262144 if multiple else 8192
    buf = ctypes.create_unicode_buffer(buffer_chars)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = _win32_owner_hwnd()
    ofn.lpstrFilter = (
        "Fichiers audio\0*.mp3;*.wav;*.flac;*.ogg;*.m4a;*.aac\0"
        "Tous les fichiers\0*.*\0\0"
    )
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = buffer_chars
    ofn.lpstrTitle = (
        "Sélectionner des fichiers audio"
        if multiple
        else "Sélectionner un fichier audio"
    )
    flags = (
        OFN_EXPLORER
        | OFN_FILEMUSTEXIST
        | OFN_PATHMUSTEXIST
        | OFN_HIDEREADONLY
        | OFN_NOCHANGEDIR
    )
    if multiple:
        flags |= OFN_ALLOWMULTISELECT
    ofn.Flags = flags

    try:
        ok = ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn))
    except Exception:
        return None
    if not ok:
        try:
            err = int(ctypes.windll.comdlg32.CommDlgExtendedError())
        except Exception:
            err = 0
        # Buffer trop petit → un retry plus large (multi uniquement).
        if err == _FNERR_BUFFERTOOSMALL and multiple and buffer_chars < 1_048_576:
            return _win32_pick_files(multiple=True, buffer_chars=1_048_576)
        return [] if err == 0 else None

    return _win32_parse_ofn_buffer(buf, buffer_chars)


def _pywebview_open_dialog():
    """Constante OPEN_DIALOG selon version pywebview."""
    import webview

    open_dialog = getattr(webview, "OPEN_DIALOG", None)
    if open_dialog is None:
        file_dialog = getattr(webview, "FileDialog", None)
        open_dialog = getattr(file_dialog, "OPEN", 10) if file_dialog else 10
    return open_dialog


def _pick_via_pywebview(*, multiple: bool) -> dict[str, Any] | None:
    """Sélecteur via pywebview (thread UI correct) — None si indisponible."""
    try:
        import webview
    except ImportError:
        return None
    if not webview.windows:
        return None
    window = webview.windows[0]
    result = window.create_file_dialog(
        _pywebview_open_dialog(),
        allow_multiple=multiple,
        file_types=AUDIO_FILE_TYPES,
    )
    paths = _normalize_dialog_paths(result)
    return {
        "ok": True,
        "paths": paths,
        "multiple": multiple,
        "via": "pywebview",
    }


class StudioBridge:
    """Exposé via webview.create_window(..., js_api=StudioBridge())."""

    def pick_audio_files(self, multiple: Any = False) -> dict[str, Any]:
        """Ouvre le sélecteur Windows (1 fichier ou multi).

        ``multiple`` accepté depuis JS : true / 1 / \"many\" / {multiple:true}.

        Ordre critique (1.2.7) :
        1. **pywebview** ``create_file_dialog`` — marshalé sur le thread UI.
        2. Win32 ``GetOpenFileNameW`` — seulement hors fenêtre pywebview.

        Appeler ``GetOpenFileNameW`` depuis le callback js_api (thread worker)
        gèle le dialogue Explorer : Ouvrir / Annuler ne répondent plus (Stick
        RDC, 3 déc 2026, build 1.2.6).
        """
        want_multi = _coerce_multiple(multiple)

        # Toujours pywebview en premier quand une fenêtre existe (thread UI).
        via_wv = _pick_via_pywebview(multiple=want_multi)
        if via_wv is not None:
            return via_wv

        # Fallback hors pywebview (tests / CLI) — jamais depuis js_api actif.
        if sys.platform == "win32":
            win_paths = _win32_pick_files(multiple=want_multi)
            if win_paths is not None:
                return {
                    "ok": True,
                    "paths": win_paths,
                    "multiple": want_multi,
                    "via": "win32",
                }

        return {
            "ok": False,
            "error": "Sélectionnaire de fichiers indisponible",
            "paths": [],
            "multiple": want_multi,
        }

    def pick_many_audio_files(self) -> dict[str, Any]:
        """Toujours multi-sélection — évite tout souci d’argument bool JS→Python."""
        return self.pick_audio_files(True)

    def pick_audio_folder(self) -> dict[str, Any]:
        """Ouvre le sélecteur de dossier Windows (via pywebview, thread UI)."""
        try:
            import webview
        except ImportError:
            return {"ok": False, "error": "pywebview indisponible", "paths": [], "folder": ""}
        if not webview.windows:
            return {"ok": False, "error": "Fenêtre Studio indisponible", "paths": [], "folder": ""}
        window = webview.windows[0]
        folder_dialog = getattr(webview, "FOLDER_DIALOG", None)
        if folder_dialog is None:
            file_dialog = getattr(webview, "FileDialog", None)
            folder_dialog = getattr(file_dialog, "FOLDER", 20) if file_dialog else 20
        result = window.create_file_dialog(folder_dialog)
        paths = _normalize_dialog_paths(result)
        folder = paths[0] if paths else ""
        return {"ok": True, "folder": folder, "paths": [folder] if folder else []}
