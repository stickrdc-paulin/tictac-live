# -*- coding: utf-8 -*-
"""Hors-ligne radio : store + moteur + routes HTTP sans cookies / sans réseau WP."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock as mock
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
                ENGINE._play_now_id = None
                ENGINE._error = ""
                ENGINE._current = None
                ENGINE._next = None
                ENGINE._paused = False
                ENGINE._streaming = False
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

    def _wait_current_id(self, engine, timeout: float = 3.0) -> str | None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            cur = (engine.status().get("current") or {}).get("id")
            if cur:
                return cur
            time.sleep(0.05)
        return None

    def test_skip_advances_after_local_failure_signal(self) -> None:
        """Contrat UI : error / play() rejeté → POST /radio/skip → piste suivante."""
        from radio_engine import ENGINE
        from radio_store import get_active_playlist, import_media_file, update_playlist

        a = import_media_file(str(self.tone), kind="song", title="A")
        b_path = self.tmp / "tone-b.wav"
        _write_tone(b_path)
        b = import_media_file(str(b_path), kind="song", title="B")
        pl = get_active_playlist()
        update_playlist(
            pl["id"],
            {
                "items": [
                    {"media_id": a["id"], "order": 0},
                    {"media_id": b["id"], "order": 1},
                ],
                "loop": False,
                "play_mode": "sequential",
            },
        )

        st = ENGINE.play(stream=False)
        self.assertTrue(st.get("playing"), st)
        first = self._wait_current_id(ENGINE)
        self.assertEqual(first, a["id"], ENGINE.status())

        # Simule notifyLocalAdvance() après error HTML5 / play() rejeté
        ENGINE.skip()
        second = None
        deadline = time.time() + 3.0
        while time.time() < deadline:
            cur = (ENGINE.status().get("current") or {}).get("id")
            if cur and cur != a["id"]:
                second = cur
                break
            time.sleep(0.05)
        self.assertEqual(second, b["id"], ENGINE.status())
        ENGINE.stop()

    def test_media_file_missing_returns_404(self) -> None:
        """Si /media/file échoue, l’UI doit skip — on vérifie le 404 côté serveur."""
        import local_server
        import radio_store
        from radio_store import import_media_file

        item = import_media_file(str(self.tone), kind="song", title="Ghost")
        # Supprimer le fichier disque tout en gardant l’entrée bibliothèque
        path = radio_store.resolve_media_path(item)
        self.assertIsNotNone(path)
        assert path is not None
        path.unlink()

        httpd, port = local_server.start_server(0)
        try:
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", f"/media/file/{item['id']}")
            resp = conn.getresponse()
            body = resp.read().decode("utf-8", errors="replace").lower()
            self.assertEqual(resp.status, 404)
            self.assertTrue("manqu" in body or "introuv" in body, body)
            conn.close()
        finally:
            httpd.shutdown()
            threading.Thread(target=httpd.server_close, daemon=True).start()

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

    def test_pause_local_works_and_resume(self) -> None:
        from radio_engine import ENGINE
        from radio_store import get_active_playlist, import_media_file, update_playlist

        item = import_media_file(str(self.tone), kind="song", title="Pause-Local")
        pl = get_active_playlist()
        update_playlist(pl["id"], {"items": [{"media_id": item["id"], "order": 0}], "loop": True})
        st = ENGINE.play(stream=False)
        self.assertTrue(st.get("playing"), st)
        self.assertEqual(self._wait_current_id(ENGINE), item["id"], ENGINE.status())
        paused = ENGINE.pause()
        self.assertTrue(paused.get("paused"), paused)
        self.assertNotEqual(paused.get("ok"), False)
        resumed = ENGINE.play(stream=False)
        self.assertTrue(resumed.get("playing"), resumed)
        self.assertFalse(resumed.get("paused"), resumed)
        ENGINE.stop()

    def test_pause_refused_while_streaming(self) -> None:
        """Pause live tuerait ffmpeg : le moteur refuse (UI désactive aussi le bouton)."""
        from radio_engine import ENGINE
        from radio_store import get_active_playlist, import_media_file, update_playlist

        item = import_media_file(str(self.tone), kind="song", title="Pause-Live")
        pl = get_active_playlist()
        update_playlist(pl["id"], {"items": [{"media_id": item["id"], "order": 0}], "loop": True})
        st = ENGINE.play(stream=False)
        self.assertTrue(st.get("playing"), st)
        with ENGINE._lock:
            ENGINE._streaming = True
        refused = ENGINE.pause()
        self.assertFalse(refused.get("ok"), refused)
        self.assertIn("live", (refused.get("error") or "").lower())
        self.assertFalse(refused.get("paused"), refused)
        self.assertTrue(refused.get("streaming"), refused)
        with ENGINE._lock:
            ENGINE._streaming = False
        ENGINE.stop()

    def test_import_batch_and_folder(self) -> None:
        from radio_store import (
            import_media_batch,
            list_audio_files_in_folder,
            list_media,
        )

        b = self.tmp / "tone-batch-b.wav"
        c = self.tmp / "sub" / "tone-batch-c.wav"
        c.parent.mkdir(parents=True, exist_ok=True)
        _write_tone(b)
        _write_tone(c)
        # fichier non audio ignoré / erreur
        junk = self.tmp / "readme.txt"
        junk.write_text("nope", encoding="utf-8")

        result = import_media_batch(
            [str(self.tone), str(b), str(junk)],
            kind="song",
        )
        self.assertEqual(result["count"], 2, result)
        self.assertEqual(len(result["errors"]), 1, result)
        self.assertEqual(len(list_media(kind="song")), 2)

        found = list_audio_files_in_folder(self.tmp, recursive=True)
        self.assertGreaterEqual(len(found), 3)
        folder_result = import_media_batch(found, kind="song")
        # déjà importés → copies supplémentaires OK (nouveaux ids)
        self.assertGreaterEqual(folder_result["count"], 3, folder_result)

    def test_http_import_batch_and_upload(self) -> None:
        import base64
        import local_server

        b = self.tmp / "tone-http-b.wav"
        _write_tone(b)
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
            code, batch = _json("POST", "/media/import-batch", {
                "kind": "song",
                "paths": [str(self.tone), str(b)],
            })
            self.assertEqual(code, 200, batch)
            self.assertEqual(batch.get("count"), 2, batch)

            code, folder = _json("POST", "/media/import-folder", {
                "kind": "jingle",
                "folder": str(self.tmp),
                "recursive": False,
            })
            self.assertEqual(code, 200, folder)
            self.assertGreaterEqual(folder.get("count") or 0, 1, folder)

            code, listed = _json("POST", "/media/import-folder", {
                "kind": "song",
                "folder": str(self.tmp),
                "recursive": False,
                "list_only": True,
            })
            self.assertEqual(code, 200, listed)
            self.assertTrue(listed.get("list_only"), listed)
            self.assertGreaterEqual(len(listed.get("paths") or []), 1, listed)
            self.assertEqual(listed.get("imported"), [])

            payload = base64.b64encode(self.tone.read_bytes()).decode("ascii")
            code, up = _json("POST", "/media/upload", {
                "kind": "song",
                "files": [{"filename": "upload-tone.wav", "data_base64": payload}],
            })
            self.assertEqual(code, 200, up)
            self.assertEqual(up.get("count"), 1, up)
        finally:
            httpd.shutdown()
            threading.Thread(target=httpd.server_close, daemon=True).start()

    def test_dialog_path_normalization_and_multi_coerce(self) -> None:
        """Régression : une str ne doit jamais être itérée caractère par caractère."""
        from studio_bridge import _coerce_multiple, _normalize_dialog_paths

        self.assertEqual(
            _normalize_dialog_paths(r"C:\Music\ZOOM0067.WAV"),
            [r"C:\Music\ZOOM0067.WAV"],
        )
        self.assertEqual(
            _normalize_dialog_paths((r"C:\a.mp3", r"C:\b.mp3")),
            [r"C:\a.mp3", r"C:\b.mp3"],
        )
        self.assertEqual(_normalize_dialog_paths(None), [])
        self.assertTrue(_coerce_multiple(True))
        self.assertTrue(_coerce_multiple("many"))
        self.assertTrue(_coerce_multiple({"multiple": 1}))
        self.assertFalse(_coerce_multiple(False))
        self.assertFalse(_coerce_multiple("one"))

    def test_pick_prefers_pywebview_over_win32(self) -> None:
        """Régression 1.2.7 : jamais GetOpenFileName depuis js_api (freeze dialogue)."""
        from studio_bridge import StudioBridge, _win32_parse_ofn_buffer

        # Parse multi OFN : dir\\0f1\\0f2\\0\\0
        raw = "C:\\Music\0ZOOM0067.WAV\0ZOOM0061.WAV\0\0"
        buf = list(raw) + ["\0"] * 8
        parsed = _win32_parse_ofn_buffer(buf, len(buf))
        self.assertEqual(
            parsed,
            [
                os.path.join("C:\\Music", "ZOOM0067.WAV"),
                os.path.join("C:\\Music", "ZOOM0061.WAV"),
            ],
        )

        fake_window = types.SimpleNamespace(
            create_file_dialog=mock.Mock(
                return_value=(r"C:\Music\ZOOM0067.WAV", r"C:\Music\ZOOM0061.WAV")
            )
        )
        fake_webview = types.SimpleNamespace(
            windows=[fake_window],
            OPEN_DIALOG=10,
            FileDialog=types.SimpleNamespace(OPEN=10, FOLDER=20),
        )
        with mock.patch.dict(sys.modules, {"webview": fake_webview}):
            with mock.patch("studio_bridge._win32_pick_files") as win32:
                out = StudioBridge().pick_many_audio_files()
                win32.assert_not_called()
        self.assertTrue(out.get("ok"), out)
        self.assertEqual(out.get("via"), "pywebview")
        self.assertEqual(
            out.get("paths"),
            [r"C:\Music\ZOOM0067.WAV", r"C:\Music\ZOOM0061.WAV"],
        )
        fake_window.create_file_dialog.assert_called_once()
        kwargs = fake_window.create_file_dialog.call_args
        self.assertTrue(kwargs.kwargs.get("allow_multiple") or kwargs[1].get("allow_multiple"))

    def test_playlist_append_keeps_progressive_order(self) -> None:
        """La file s’allonge en ordre d’import — pas de remplacement volatile."""
        from radio_store import get_active_playlist, import_media_batch, update_playlist

        b = self.tmp / "tone-prog-b.wav"
        _write_tone(b)
        batch = import_media_batch([str(self.tone), str(b)], kind="song")
        self.assertEqual(batch["count"], 2, batch)
        ids = [it["id"] for it in batch["imported"]]
        pl = get_active_playlist()
        update_playlist(
            pl["id"],
            {"items": [{"media_id": ids[0], "order": 0}, {"media_id": ids[1], "order": 1}]},
        )
        again = get_active_playlist()
        got = [x["media_id"] for x in (again.get("items") or [])]
        self.assertEqual(got, ids)
        self.assertEqual(len(got), 2)

    def test_play_now_jumps_to_chosen_track(self) -> None:
        """Double-clic file : play-now lit le titre choisi immédiatement."""
        from radio_engine import ENGINE
        from radio_store import get_active_playlist, import_media_file, update_playlist

        a = import_media_file(str(self.tone), kind="song", title="Now-A")
        b_path = self.tmp / "tone-now-b.wav"
        _write_tone(b_path)
        b = import_media_file(str(b_path), kind="song", title="Now-B")
        pl = get_active_playlist()
        update_playlist(
            pl["id"],
            {
                "items": [
                    {"media_id": a["id"], "order": 0},
                    {"media_id": b["id"], "order": 1},
                ],
                "loop": False,
                "play_mode": "sequential",
            },
        )
        st = ENGINE.play(stream=False)
        self.assertTrue(st.get("playing"), st)
        self.assertEqual(self._wait_current_id(ENGINE), a["id"], ENGINE.status())
        jumped = ENGINE.play_now(b["id"])
        self.assertTrue(jumped.get("ok"), jumped)
        landed = None
        deadline = time.time() + 3.0
        while time.time() < deadline:
            cur = (ENGINE.status().get("current") or {}).get("id")
            if cur == b["id"]:
                landed = cur
                break
            time.sleep(0.05)
        self.assertEqual(landed, b["id"], ENGINE.status())
        ENGINE.stop()


if __name__ == "__main__":
    unittest.main()
