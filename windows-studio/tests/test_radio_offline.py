# -*- coding: utf-8 -*-
"""Hors-ligne radio : store + moteur + routes HTTP sans cookies / sans réseau WP."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
import wave
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _write_tone(path: Path, seconds: float = 0.25) -> None:
    import math
    import struct

    fr = 8000
    n = max(1, int(fr * seconds))
    with wave.open(str(path), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(fr)
        frames = b"".join(
            struct.pack("<h", int(9000 * math.sin(2 * math.pi * 440 * i / fr))) for i in range(n)
        )
        w.writeframes(frames)


def _patch_radio_paths(tmp: Path) -> None:
    import auth_session
    import radio_engine
    import radio_store

    app = tmp / "TICTAC-Studio"
    app.mkdir(parents=True, exist_ok=True)
    auth_session.APP_DIR = app
    radio_store.APP_DIR = app
    radio_store.STREAM_CONFIG_FILE = app / "stream_config.json"
    radio_store.MEDIA_LIBRARY_FILE = app / "media_library.json"
    radio_store.PLAYLISTS_FILE = app / "playlists.json"
    radio_store.JINGLE_SCHEDULE_FILE = app / "jingle_schedule.json"
    radio_store.MEDIA_MUSIC_DIR = app / "media" / "music"
    radio_store.MEDIA_JINGLES_DIR = app / "media" / "jingles"
    radio_engine.APP_DIR = app


class RadioOfflineTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        _patch_radio_paths(self.tmp)
        self.tone = self.tmp / "tone.wav"
        _write_tone(self.tone)
        try:
            from radio_engine import ENGINE

            ENGINE.stop()
            # Reset compteurs internes pour isoler les cas.
            with ENGINE._lock:
                ENGINE._seq_index = 0
                ENGINE._songs_since_jingle = 0
                ENGINE._fire_jingle_id = None
                ENGINE._error = ""
                ENGINE._current = None
                ENGINE._next = None
        except Exception:
            pass

    def tearDown(self) -> None:
        try:
            from radio_engine import ENGINE

            ENGINE.stop()
        except Exception:
            pass
        self._tmp.cleanup()

    def test_import_playlist_play_without_login(self) -> None:
        from radio_engine import ENGINE
        from radio_store import get_active_playlist, import_media_file, update_playlist

        item = import_media_file(str(self.tone), kind="song", title="Offline Tone")
        self.assertEqual(item["kind"], "song")
        pl = get_active_playlist()
        update_playlist(pl["id"], {"items": [{"media_id": item["id"], "order": 0}], "loop": False})

        st = ENGINE.play(stream=False)
        self.assertTrue(st.get("playing"), st)
        self.assertFalse(st.get("streaming"))
        self.assertNotEqual(st.get("ok"), False)
        # Pas d’appel réseau : current doit apparaître sans ffmpeg
        cur_id = None
        deadline = time.time() + 3.0
        while time.time() < deadline:
            st2 = ENGINE.status()
            cur_id = (st2.get("current") or {}).get("id")
            if cur_id:
                break
            if not st2.get("playing") and st2.get("error"):
                self.fail(f"lecture arrêtée trop tôt : {st2}")
            time.sleep(0.05)
        self.assertEqual(cur_id, item["id"], ENGINE.status())
        ENGINE.stop()
        self.assertFalse(ENGINE.status().get("playing"))

    def test_play_does_not_require_ffmpeg_locally(self) -> None:
        from radio_engine import ENGINE
        from radio_store import get_active_playlist, import_media_file, update_playlist

        item = import_media_file(str(self.tone), kind="song")
        pl = get_active_playlist()
        update_playlist(pl["id"], {"items": [{"media_id": item["id"], "order": 0}]})

        # Forcer un chemin ffmpeg inexistant dans la config (ne doit pas bloquer le local).
        from radio_store import save_stream_config

        save_stream_config({"ffmpeg_path": str(self.tmp / "no-such-ffmpeg.exe")})
        st = ENGINE.play(stream=False)
        self.assertTrue(st.get("playing"), st)
        self.assertNotIn("ffmpeg introuvable", (st.get("error") or "").lower())
        ENGINE.stop()

    def test_http_radio_routes_without_cookies(self) -> None:
        import local_server
        from radio_store import get_active_playlist, import_media_file, update_playlist

        item = import_media_file(str(self.tone), kind="jingle", title="Jingle offline")
        # Playlist chanson pour play
        song = import_media_file(str(self.tone), kind="song", title="Song offline")
        pl = get_active_playlist()
        update_playlist(pl["id"], {"items": [{"media_id": song["id"], "order": 0}]})

        httpd, port = local_server.start_server(0)

        def _json(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            raw = json.dumps(body or {}).encode("utf-8") if body is not None or method == "POST" else None
            headers = {"Content-Type": "application/json"} if raw is not None else {}
            conn.request(method, path, body=raw, headers=headers)
            resp = conn.getresponse()
            data = json.loads(resp.read().decode("utf-8") or "{}")
            conn.close()
            return resp.status, data

        try:
            code, media = _json("GET", "/media")
            self.assertEqual(code, 200)
            self.assertTrue(media.get("ok"))
            self.assertGreaterEqual(len(media.get("items") or []), 2)

            code, playlists = _json("GET", "/playlists")
            self.assertEqual(code, 200)
            self.assertTrue(playlists.get("ok"))

            code, play = _json("POST", "/radio/play", {"stream": False})
            self.assertEqual(code, 200)
            self.assertTrue(play.get("playing"), play)

            # Fichier média servi sans auth
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", f"/media/file/{song['id']}")
            resp = conn.getresponse()
            blob = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertGreater(len(blob), 100)
            conn.close()

            code, fire = _json("POST", "/jingles/fire", {"id": item["id"]})
            self.assertEqual(code, 200)
            self.assertTrue(fire.get("ok"), fire)

            code, stop = _json("POST", "/radio/stop", {})
            self.assertEqual(code, 200)
            self.assertFalse(stop.get("playing"))
        finally:
            httpd.shutdown()
            threading.Thread(target=httpd.server_close, daemon=True).start()


if __name__ == "__main__":
    unittest.main()
