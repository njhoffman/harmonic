import http.client
import json
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
import wave

import numpy as np

from support import requires
from harmonic_analysis.sam_jobs import presence_record, save_pair
from harmonic_analysis.web import (AudioIndex, access_token, build, lan_address, make_server, second_db, second_means,
                                   server_urls)

SR = 48000


def write_wav(path: Path, samples: np.ndarray, channels: int = 2) -> None:
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(SR)
        handle.writeframes(np.repeat(pcm, channels).tobytes() if channels > 1 else pcm.tobytes())


class HelperTests(unittest.TestCase):
    def test_levels_per_second_and_presence_means(self):
        x = np.concatenate([np.full(SR, 0.1), np.zeros(SR), np.full(SR // 2, 1.0)])
        self.assertEqual(second_db(x, 3), [-20.0, -90.0, 0.0])  # a partial last second is measured over its samples
        self.assertEqual(second_db(x, 4)[3], -90.0)  # beyond the end: silence
        frames = np.concatenate([np.full(25, 0.2), np.full(25, 0.8), np.full(10, 1.0)])
        self.assertEqual(second_means(frames, 4), [0.2, 0.8, 1.0, None])

    def test_cached_input_audio_is_written_once_per_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            index = AudioIndex(Path(tmp) / "cache")
            calls = []
            def make():
                calls.append(1)
                return np.full(SR, 2.0)  # over full scale: normalized, not clipped
            url = index.cached_pcm16("input", "sha-a", make)
            self.assertTrue(url.startswith("audio/") and url.endswith(".wav"))
            again = index.cached_pcm16("input", "sha-a", make)
            self.assertEqual((url, len(calls)), (again, 1))
            index.cached_pcm16("input", "sha-b", make)
            self.assertEqual(len(calls), 2)
            with wave.open(str(Path(tmp) / "cache/input.wav")) as handle:
                peak = np.abs(np.frombuffer(handle.readframes(SR), "<i2")).max()
            self.assertLessEqual(peak, 32767)
            self.assertGreater(peak, 32000)


@requires(shutil.which("ffmpeg"), "FFmpeg is required")
class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        n = 3 * SR
        mono = 0.2 * np.sin(2 * np.pi * 220 * np.arange(n) / SR)
        (self.root / "tracks").mkdir()
        write_wav(self.root / "tracks/song.wav", mono)
        stitched = self.root / "stitched"
        stitched.mkdir()
        target = np.concatenate([np.zeros(SR), mono[SR:]]).astype(np.float32)
        pair = save_pair(stitched, "vocals", target, (mono - target).astype(np.float32), mono, padding_limit=0)
        presence = np.concatenate([np.full(25, 0.05), np.full(50, 0.9)])
        pair.update(description="singing voice", presence=presence_record(presence, n))
        report = {"sample_count": n, "chunking": {"chunk_samples": 2 * SR, "overlap_samples": SR // 2}, "pairs": {"vocals": pair}}
        (stitched / "report.json").write_text(json.dumps(report))
        self.sources = self.root / "sources.json"
        self.sources.write_text(json.dumps({
            "musdb": [{"run": "missing-run"}],
            "songs": [{"id": "s", "name": "Song", "audio": "tracks/song.wav", "versions": [
                {"label": "v1", "stitched": "stitched"}, {"label": "gone", "stitched": "nowhere"}]},
                {"id": "x", "name": "Missing", "audio": "tracks/none.wav", "versions": []}]}))

    def test_build_writes_song_levels_presence_gate_and_audio_index(self):
        log = []
        path = build(self.root, self.sources, self.root / "out", log=log.append)
        data = json.loads(path.read_text())
        self.assertEqual(data["kind"], "harmonic.web-explorer.v1")
        self.assertEqual([t["id"] for t in data["tracks"]], ["s"])
        track = data["tracks"][0]
        self.assertEqual((track["seconds"], [v["label"] for v in track["versions"]]), (3, ["v1"]))
        vocals = track["versions"][0]["prompts"]["vocals_singing"]
        self.assertEqual(vocals["p"], [0.05, 0.9, 0.9])
        self.assertEqual(vocals["gate"], [1, 1, 1])  # the hold opens the gate 0.52 s early, so second 0 is mostly open
        self.assertEqual(vocals["target_db"][0], -90.0)
        self.assertAlmostEqual(vocals["target_db"][2], track["input_db"][2], delta=0.2)
        self.assertEqual((track["versions"][0]["chunk_seconds"], track["versions"][0]["overlap_seconds"]), (2.0, 0.5))
        index = json.loads((self.root / "out/audio-index.json").read_text())
        for url in (track["audio"]["input"], vocals["audio"]["target"], vocals["audio"]["residual"]):
            self.assertTrue(Path(index[url.split("/")[-1]]).is_file())
        self.assertTrue(any("skip version gone" in line for line in log))
        self.assertTrue(any("skip song x" in line for line in log))
        self.assertTrue(any("skip MUSDB run" in line for line in log))
        self.assertEqual(data["thresholds"]["vocals_singing"], 0.36)


class CommandTests(unittest.TestCase):
    def test_serve_defaults_to_localhost_port_8888(self):
        import subprocess
        import sys
        result = subprocess.run([sys.executable, "-m", "harmonic_analysis.web", "serve", "--help"],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("default: 8888", result.stdout)
        from harmonic_analysis.web import make_server
        import inspect
        self.assertEqual(inspect.signature(make_server).parameters["port"].default, 8888)
        self.assertEqual(inspect.signature(make_server).parameters["host"].default, "127.0.0.1")


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.app, self.out = root / "app", root / "out"
        (self.app / "assets").mkdir(parents=True)
        (self.app / "index.html").write_text("<!doctype html><title>Harmonic</title>")
        (self.app / "assets/app.js").write_text("console.log(1)")
        (self.out / "data").mkdir(parents=True)
        (self.out / "data/explorer.json").write_text('{"kind": "x"}')
        self.audio = root / "secret-name.wav"
        self.audio.write_bytes(bytes(range(256)) * 4)
        (root / "private.txt").write_text("not served")
        (self.out / "audio-index.json").write_text(json.dumps({"abc.wav": str(self.audio)}))
        self.server = make_server(self.app, self.out, port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path, method="GET", headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        conn.request(method, path, headers=headers or {})
        response = conn.getresponse()
        body = response.read()
        conn.close()
        return response, body

    def test_app_data_and_spa_fallback(self):
        response, body = self.get("/")
        self.assertEqual((response.status, response.getheader("Content-Type")), (200, "text/html; charset=utf-8"))
        self.assertIn(b"Harmonic", body)
        self.assertEqual(self.get("/assets/app.js")[0].getheader("Content-Type"), "text/javascript")
        self.assertEqual(self.get("/data/explorer.json")[1], b'{"kind": "x"}')
        self.assertIn(b"Harmonic", self.get("/wiki/anything")[1])  # unknown app paths fall back to the app

    def test_audio_ranges(self):
        response, body = self.get("/audio/abc.wav")
        self.assertEqual((response.status, len(body), response.getheader("Accept-Ranges")), (200, 1024, "bytes"))
        response, body = self.get("/audio/abc.wav", headers={"Range": "bytes=10-19"})
        self.assertEqual((response.status, body, response.getheader("Content-Range")), (206, bytes(range(10, 20)), "bytes 10-19/1024"))
        response, body = self.get("/audio/abc.wav", headers={"Range": "bytes=1020-"})
        self.assertEqual((response.status, body), (206, bytes(range(252, 256))))
        response, body = self.get("/audio/abc.wav", headers={"Range": "bytes=-3"})
        self.assertEqual(body, bytes(range(253, 256)))
        self.assertEqual(self.get("/audio/abc.wav", headers={"Range": "bytes=2000-"})[0].status, 416)
        self.assertEqual(self.get("/audio/abc.wav", headers={"Range": "lines=1-2"})[0].status, 416)
        response, body = self.get("/audio/abc.wav", method="HEAD")
        self.assertEqual((response.status, body, response.getheader("Content-Length")), (200, b"", "1024"))

    def test_only_indexed_files_are_served(self):
        self.assertEqual(self.get("/audio/secret-name.wav")[0].status, 404)
        self.assertEqual(self.get("/audio/../private.txt")[0].status, 404)
        for path in ("/../private.txt", "/%2e%2e/private.txt", "/assets/../../private.txt"):
            response, body = self.get(path)
            self.assertNotIn(b"not served", body, path)


class TokenServerTests(ServerTests):
    TOKEN = "s3cret-Token_1"

    def setUp(self):
        super().setUp()
        self.server = make_server(self.app, self.out, port=0, token=self.TOKEN)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.cookie = f"harmonic_token_{self.server.server_address[1]}={self.TOKEN}"

    def get(self, path, method="GET", headers=None):
        # The inherited tests run as a browser that already holds the cookie.
        return self.raw(path, method, {"Cookie": self.cookie, **(headers or {})})

    def raw(self, path, method="GET", headers=None):
        return ServerTests.get(self, path, method, headers)

    def test_requests_without_the_token_are_refused(self):
        for path in ("/", "/data/explorer.json", "/audio/abc.wav", "/assets/app.js"):
            with self.subTest(path=path):
                response, body = self.raw(path)
                self.assertEqual(response.status, 401)
                self.assertIn(b"access token", body)
                self.assertNotIn(b"kind", body)
        response, body = self.raw("/audio/abc.wav", method="HEAD")
        self.assertEqual((response.status, body), (401, b""))
        for headers in ({"Cookie": f"harmonic_token_{self.server.server_address[1]}=wrong-token"},
                        {"Cookie": f"harmonic_token_1={self.TOKEN}"},  # another port's cookie
                        {"Cookie": "bad\"cookie;;=="}):
            with self.subTest(headers=headers):
                self.assertEqual(self.raw("/", headers=headers)[0].status, 401)
        self.assertEqual(self.raw("/?token=wrong-token")[0].status, 401)
        self.assertEqual(self.raw("/?token=%C3%A9t%C3%A9")[0].status, 401)  # non-ASCII is refused, not a crash

    def test_token_in_the_url_sets_the_cookie_and_redirects_without_it(self):
        response, body = self.raw(f"/wiki/page?view=a&token={self.TOKEN}&x=1")
        self.assertEqual((response.status, body), (303, b""))
        self.assertEqual(response.getheader("Location"), "/wiki/page?view=a&x=1")
        cookie = response.getheader("Set-Cookie")
        self.assertTrue(cookie.startswith(self.cookie + ";"), cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertEqual(self.raw(f"/?token={self.TOKEN}")[0].getheader("Location"), "/")
        response, body = self.raw("/wiki/page?view=a&x=1", headers={"Cookie": "other=1; " + self.cookie})
        self.assertEqual(response.status, 200)
        self.assertIn(b"Harmonic", body)

    def test_token_values(self):
        self.assertIsNone(access_token(None))
        self.assertIsNone(access_token(""))
        generated = access_token("auto")
        self.assertRegex(generated, r"^[A-Za-z0-9_-]{24}$")
        self.assertNotEqual(generated, access_token("auto"))
        self.assertEqual(access_token(self.TOKEN), self.TOKEN)
        for bad in ("short", "has space in it", "semi;colon-token", "x" * 129):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "--token"):
                access_token(bad)


class ServerUrlTests(unittest.TestCase):
    def test_urls_carry_the_token(self):
        self.assertEqual(server_urls("0.0.0.0", 8765, "192.168.1.20", "abcdefgh"),
                         ["http://127.0.0.1:8765/?token=abcdefgh", "http://192.168.1.20:8765/?token=abcdefgh"])
        self.assertEqual(server_urls("127.0.0.1", 8765, token=None), ["http://127.0.0.1:8765/"])

    def test_wildcard_bind_lists_localhost_and_lan(self):
        self.assertEqual(server_urls("0.0.0.0", 8765, "192.168.1.20"),
                         ["http://127.0.0.1:8765/", "http://192.168.1.20:8765/"])
        self.assertEqual(server_urls("::", 80, "10.0.0.5"), ["http://127.0.0.1:80/", "http://10.0.0.5:80/"])

    def test_wildcard_bind_without_lan_route_lists_localhost(self):
        self.assertEqual(server_urls("0.0.0.0", 8765, None), ["http://127.0.0.1:8765/"])

    def test_specific_hosts(self):
        self.assertEqual(server_urls("127.0.0.1", 8765), ["http://127.0.0.1:8765/"])
        self.assertEqual(server_urls("192.168.1.20", 9000), ["http://192.168.1.20:9000/"])
        self.assertEqual(server_urls("fe80::1", 9000), ["http://[fe80::1]:9000/"])

    def test_lan_address_is_not_loopback(self):
        address = lan_address()
        if address is not None:
            self.assertFalse(address.startswith("127."))

    def test_wildcard_server_answers_on_loopback(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "app").mkdir()
        (root / "app/index.html").write_text("<title>Harmonic</title>")
        server = make_server(root / "app", root / "out", host="0.0.0.0", port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        conn.request("GET", "/")
        self.assertEqual(conn.getresponse().status, 200)
        conn.close()


if __name__ == "__main__":
    unittest.main()
