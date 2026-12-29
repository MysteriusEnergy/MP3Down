import functools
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

            def local(client, url, download):
                return client.process_ie_result({
                    "id": "abcdefghijk", "title": "Prueba", "duration": 1,
                    "extractor": "generic", "extractor_key": "Generic",
                    "formats": [{"url": f"http://127.0.0.1:{server.server_port}/sample.wav",
                                 "ext": "wav", "acodec": "pcm_s16le", "vcodec": "none"}],
                }, download=download)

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
                self.assertFalse(list(folder.iterdir()))
                window.evaluate_js.side_effect = None
                for name in ("Prueba.mp3", "Prueba (1).mp3"):
                    self.assertEqual(api.download(LINK)["file"], name)
                    self.assertGreater((folder / name).stat().st_size, 500)
                with patch("os.startfile") as start:
                    api.open_folder()
                    start.assert_called_once_with(folder)
