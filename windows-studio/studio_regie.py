# -*- coding: utf-8 -*-
"""
Tictac Studio Radio — application Windows dédiée à la radio / régie audio.

- UI locale (pas le site web) : radio locale (playlists / jingles) sans login
- Internet seulement pour login / sync / présence reporteurs et diffusion Icecast
- Réutilise une session régie en cache ou une session WordPress admin navigateur
- Liste des reporteurs mise en cache à la connexion ou à la sync
- Statut « en ligne » seulement si le PC a internet ou LAN (+ app téléphone)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from app_update import get_update_status, is_newer
from auth_session import APP_DIR, APP_VERSION
from local_server import start_server

TITLE = f"Tictac Studio Radio {APP_VERSION}"
EXE_NAME = "Tictac-Studio-Radio.exe"
EXE_GLOB = "Tictac-Studio-Radio*.exe"
SETUP_GLOB = "Tictac-Studio-Radio-Setup*.exe"
# Ancien nom produit (nettoyage MAJ)
LEGACY_EXE_GLOB = "TICTAC-Studio-Regie*.exe"
LEGACY_SETUP_GLOB = "TICTAC-Studio-Regie-Setup*.exe"


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _self_path() -> Path:
    if _is_frozen():
        return Path(sys.executable).resolve()
    return Path(__file__).resolve()


def _read_installed_version(version_file: Path) -> str:
    try:
        if version_file.is_file():
            return version_file.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except OSError:
        pass
    return ""


def _kill_other_instances() -> None:
    """Ferme les anciennes instances Tictac Studio Radio (sauf le processus courant)."""
    if os.name != "nt":
        return
    me = os.getpid()
    self_name = _self_path().name.lower()
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", f"IMAGENAME eq {EXE_NAME}", "/FO", "CSV", "/NH"],
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        return
    for line in out.splitlines():
        parts = [p.strip().strip('"') for p in line.split(",")]
        if len(parts) < 2:
            continue
        name = parts[0].lower()
        if name != self_name and name != EXE_NAME.lower():
            # Aussi tuer les copies versionnées / renommées Tictac-Studio-Radio*.exe (et ancien Regie)
            if not (name.startswith("tictac-studio-radio") or name.startswith("tictac-studio-regie")) or not name.endswith(".exe"):
                continue
        try:
            pid = int(parts[1])
        except ValueError:
            continue
        if pid == me:
            continue
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/F"],
                check=False,
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass


def _safe_unlink(path: Path) -> None:
    try:
        if not path.is_file():
            return
        path.unlink(missing_ok=True)
    except Exception:
        try:
            bak = path.with_suffix(path.suffix + ".old")
            path.replace(bak)
            bak.unlink(missing_ok=True)
        except Exception:
            pass


def _candidate_dirs() -> list[Path]:
    home = Path.home()
    local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
    prog = Path(os.environ.get("ProgramFiles") or r"C:\Program Files")
    prog86 = Path(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)")
    return [
        home / "Desktop",
        home / "OneDrive" / "Desktop",
        home / "Downloads",
        home / "Téléchargements",
        local / "TICTAC-Studio",
        local / "Programs" / "TICTAC-Studio",
        prog / "TICTAC-Studio",
        prog / "Tictac Studio Radio",
        prog / "TICTAC Studio Regie",  # ancien nom produit
        prog86 / "TICTAC-Studio",
        prog86 / "Tictac Studio Radio",
        prog86 / "TICTAC Studio Regie",
        Path(r"E:\STICKHOSTING\tictac-live\windows-studio"),
        Path(r"E:\STICKHOSTING\tictac-live\downloads"),
    ]


def _retire_old_copies(canonical: Path, also_self: bool = False) -> None:
    """Supprime toutes les EXE/Setup TICTAC Studio hors copie canonique."""
    protected: set[Path] = set()
    try:
        protected.add(canonical.resolve())
    except Exception:
        protected.add(canonical)
    self_path = _self_path()
    if _is_frozen() and not also_self:
        try:
            protected.add(self_path.resolve())
        except Exception:
            protected.add(self_path)

    for folder in _candidate_dirs():
        if not folder.is_dir():
            continue
        try:
            matches = (
                list(folder.glob(EXE_GLOB))
                + list(folder.glob(SETUP_GLOB))
                + list(folder.glob(LEGACY_EXE_GLOB))
                + list(folder.glob(LEGACY_SETUP_GLOB))
            )
        except OSError:
            continue
        for path in matches:
            try:
                resolved = path.resolve()
            except Exception:
                resolved = path
            if resolved in protected:
                continue
            # Ne pas toucher le dossier de build/release (dist/) ni le Setup en cours
            try:
                if "windows-studio\\dist" in str(resolved).lower() or "windows-studio/dist" in str(resolved).lower():
                    continue
            except Exception:
                pass
            if canonical.exists():
                try:
                    if resolved == canonical.resolve():
                        continue
                except Exception:
                    pass
            _safe_unlink(path)


def _relaunch_canonical(canonical: Path) -> bool:
    """Relance la copie installée et demande la sortie du processus courant."""
    if not canonical.is_file():
        return False
    try:
        if canonical.resolve() == _self_path().resolve():
            return False
    except Exception:
        return False
    try:
        subprocess.Popen(
            [str(canonical)],
            cwd=str(canonical.parent),
            close_fds=True,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        return True
    except Exception:
        return False


def ensure_installed() -> Path | None:
    """
    Installe / met à jour la copie canonique dans %LOCALAPPDATA%\\TICTAC-Studio
    et retire les anciennes EXE dispersées (Downloads versionnés inclus).

    Règle d’or : un vieux portable ne doit JAMAIS écraser une install plus récente.
    Si l’EXE lancé est plus ancien que la copie installée → relancer la copie installée.
    """
    APP_DIR.mkdir(parents=True, exist_ok=True)
    canonical = APP_DIR / EXE_NAME
    version_file = APP_DIR / "version.txt"
    self_path = _self_path()
    relaunch = False

    if _is_frozen():
        installed_ver = _read_installed_version(version_file)
        try:
            same = canonical.is_file() and canonical.resolve() == self_path.resolve()
        except Exception:
            same = False

        if same:
            try:
                version_file.write_text(APP_VERSION, encoding="utf-8")
            except OSError:
                pass
        elif canonical.is_file() and installed_ver and is_newer(installed_ver, APP_VERSION):
            # Self plus vieux que l’install → ne pas downgrader ; basculer sur la bonne copie
            relaunch = True
        elif canonical.is_file() and installed_ver and not is_newer(APP_VERSION, installed_ver) and installed_ver == APP_VERSION:
            # Même version déjà installée : si on lance un double hors dossier, basculer
            try:
                size_diff = canonical.stat().st_size != self_path.stat().st_size
            except OSError:
                size_diff = True
            if size_diff:
                # Remplacer uniquement si self a FileVersion = installée et taille différente
                # (rebuild même numéro) — sinon garder canonical et relaunch
                try:
                    shutil.copy2(self_path, canonical)
                    version_file.write_text(APP_VERSION, encoding="utf-8")
                except Exception:
                    relaunch = True
                else:
                    relaunch = True
            else:
                relaunch = True
        else:
            # Self plus récent, ou pas d’install : propager
            try:
                shutil.copy2(self_path, canonical)
                version_file.write_text(APP_VERSION, encoding="utf-8")
            except Exception:
                pass
            # Après copie depuis un portable, basculer sur le dossier installé
            try:
                if canonical.is_file() and canonical.resolve() != self_path.resolve():
                    relaunch = True
            except Exception:
                pass

    target = canonical if canonical.is_file() else self_path
    _retire_old_copies(target, also_self=False)

    if relaunch and _relaunch_canonical(canonical):
        # Après relance, le nouveau process nettoiera aussi self
        time.sleep(0.4)
        _retire_old_copies(canonical, also_self=True)
        raise SystemExit(0)

    return canonical if canonical.is_file() else None


def _bg_prefetch_update() -> None:
    """Précharge le statut GitHub Releases pour l’UI (/update). Hors ligne = silencieux."""
    try:
        get_update_status(force=True)
    except Exception:
        pass


def main() -> int:
    _kill_other_instances()
    ensure_installed()
    threading.Thread(target=_bg_prefetch_update, daemon=True).start()

    try:
        import webview
    except ImportError:
        print("Installez pywebview : python -m pip install pywebview")
        return 1

    from studio_bridge import StudioBridge

    httpd, port = start_server(0)
    url = f"http://127.0.0.1:{port}/"

    window = webview.create_window(
        TITLE,
        url,
        width=980,
        height=820,
        min_size=(720, 560),
        confirm_close=True,
        background_color="#14110E",
        js_api=StudioBridge(),
    )

    def _shutdown() -> None:
        try:
            httpd.shutdown()
        except Exception:
            pass

    def _on_closed() -> None:
        threading.Thread(target=_shutdown, daemon=True).start()

    try:
        window.events.closed += _on_closed
    except Exception:
        pass

    time.sleep(0.15)
    webview.start()
    _shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
