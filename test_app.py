import functools
from concurrent.futures import ThreadPoolExecutor
import http.server
from pathlib import Path
import runpy
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import wave


app = runpy.run_path(str(Path(__file__).with_name("app.pyw")))
LINK = "https://youtu.be/abcdefghijk"


class Workflow(unittest.TestCase):
    def test_preview_in_progress(self):
        api = app["App"]()
        entered, release = threading.Event(), threading.Event()
        raw = {"title": "Prueba", "duration": 70}

        def lookup(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(5))
            return raw

        client = Mock()
        with patch.object(app["yt_dlp"].YoutubeDL, "extract_info", side_effect=lookup), \
                ThreadPoolExecutor(max_workers=2) as pool:
            preview = pool.submit(api.preview, LINK)
            self.assertTrue(entered.wait(5))
            download = pool.submit(api._metadata, app["video_url"](LINK), client)
            release.set()
            self.assertEqual(preview.result()["duration"], "1:10")
            self.assertIs(download.result(), raw)
            client.extract_info.assert_not_called()

    def test_local_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Audio 100%"
            folder.mkdir()
            with wave.open(str(Path(tmp) / "sample.wav"), "wb") as audio:
                audio.setparams((1, 2, 44100, 0, "NONE", ""))
                audio.writeframes(bytes(44100 * 2))
            handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=tmp)
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)

            lookups = []
            def local(client, url, download, process):
                self.assertFalse(download or process)
                lookups.append(url)
                return {
                    "id": "abcdefghijk", "title": "Prueba", "duration": 1,
                    "extractor": "generic", "extractor_key": "Generic",
                    "formats": [{"url": f"http://127.0.0.1:{server.server_port}/sample.wav",
                                 "ext": "wav", "acodec": "pcm_s16le", "vcodec": "none"}],
                }

            api = app["App"]()
            window = Mock()
            window.create_file_dialog.return_value = [str(folder)]
            with patch.dict(api.download.__globals__, window=window), \
                    patch.object(app["yt_dlp"].YoutubeDL, "extract_info", local):
                self.assertIsNone(api.preview("https://invalid.example/"))
                self.assertEqual(api.preview(LINK)["title"], "Prueba")
                self.assertFalse(list(folder.iterdir()))
                window.evaluate_js.side_effect = lambda js: api.cancel() if js.startswith("progress(") else None
                self.assertTrue(api.download(LINK)["cancelled"])
                self.assertEqual(len(lookups), 1)
                self.assertFalse(list(folder.iterdir()))
                window.evaluate_js.side_effect = None
                for name in ("Prueba.mp3", "Prueba (1).mp3"):
                    result = api.download(LINK)
                    self.assertEqual(result["file"], name)
                    self.assertEqual(len(result["times"]), 3)
                    self.assertTrue(all(t >= 0 for t in result["times"]))
                    self.assertGreater((folder / name).stat().st_size, 500)
                with patch("os.startfile") as start:
                    api.open_folder()
                    start.assert_called_once_with(folder)
