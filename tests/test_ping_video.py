import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from heroku.ping_video import convert, is_video, prepare, probe, tl


class BannerVideoTest(unittest.IsolatedAsyncioTestCase):
    def test_urls(self):
        for ext in ("MOV", "webm", "mp4", "mkv", "AVI", "gif", "3gp", "m4v"):
            self.assertTrue(is_video(f"https://example.org/video.{ext}?key=test"))
        self.assertFalse(is_video("https://example.org/photo.jpg"))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_video_conversion(self):
        with tempfile.TemporaryDirectory() as directory:
            for ext, encoder in (("mov", "libx264"), ("webm", "libvpx-vp9"),
                                 ("mkv", "mpeg4"), ("avi", "mpeg4")):
                with self.subTest(ext=ext):
                    src = Path(directory) / ("sample." + ext)
                    dst = Path(directory) / (ext + ".mp4")
                    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                                    "color=purple:s=320x180:d=0.5", "-f", "lavfi",
                                    "-i", "sine=duration=0.5", "-c:v", encoder,
                                    "-c:a", "libopus" if ext == "webm" else "aac",
                                    str(src)], check=True)
                    raw = src.replace(Path(directory) / (ext + ".bin"))
                    duration, width, height = convert(raw, dst)
                    self.assertEqual((width, height), (320, 180))
                    self.assertGreater(duration, 0)
                    self.assertEqual([s["codec_name"] for s in probe(dst)["streams"]],
                                     ["h264", "aac"])

    async def test_cache(self):
        owner = SimpleNamespace()
        doc = tl.Document(1, 2, b"ref", 0, "video/mp4", 128, 2,
                          [tl.DocumentAttributeVideo(1, 320, 180)])
        client = AsyncMock(return_value=SimpleNamespace(document=doc))
        msg = SimpleNamespace(client=client, peer_id=1)
        first = await prepare(owner, msg, "https://example.org/a.mp4")
        self.assertIsInstance(first, tl.InputMediaDocument)
        self.assertIs(first, await prepare(owner, msg, "https://example.org/a.mp4"))
        client.assert_awaited_once()
