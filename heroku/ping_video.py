"""Prepare personal video banners using Telegram for URL fetching."""
import asyncio
import json
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit
import mimetypes

from herokutl.tl import types as tl
from herokutl.tl.functions.messages import UploadMediaRequest
from herokutl.utils import get_input_document

MAX_BYTES = 32 * 1024 * 1024
_VIDEO = set("mov webm mkv avi m4v flv f4v mpg mpeg m2ts mts ts 3gp 3g2 ogv wmv asf vob divx mpv mxf rm rmvb m2v m4s hevc h264 h265 av1 gif mp4".split())
_lock = asyncio.Lock()


def extension(url):
    return Path(unquote(urlsplit(url).path)).suffix.lower().lstrip(".")


def is_video(url):
    mime = mimetypes.guess_type(urlsplit(url).path)[0] or ""
    return extension(url) in _VIDEO or mime.startswith("video/")


# Allow standalone media containers only, never playlists or network protocols.
_INPUT = ["-protocol_whitelist", "file", "-format_whitelist",
          "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,flv,mpeg,mpegvideo,mpegts,"
          "ogg,asf,mxf,rm,hevc,h264,av1,gif,ivf,dv,yuv4mpegpipe,vc1,amv"]


def probe(path):
    data = subprocess.check_output([
        "ffprobe", "-v", "error", *_INPUT,
        "-show_entries", "stream=codec_type,codec_name,width,height,pix_fmt:format=duration",
        "-of", "json", str(path)
    ], timeout=10, stderr=subprocess.DEVNULL)
    return json.loads(data)


def convert(src, dst):
    meta = probe(src)
    video = next((s for s in meta["streams"] if s["codec_type"] == "video"), None)
    if not video:
        raise ValueError("No video stream")
    copy = video["codec_name"] == "h264" and video.get("pix_fmt") == "yuv420p"
    codec = ["-c:v", "copy"] if copy else [
        "-vf", "scale='min(1280,iw)':'min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
        "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-pix_fmt", "yuv420p",
    ]
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", *_INPUT,
        "-threads", "2", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
        *codec, "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        "-map_metadata", "-1", str(dst)
    ], timeout=75, check=True, stderr=subprocess.DEVNULL)
    if dst.stat().st_size > MAX_BYTES:
        raise ValueError("Converted banner is too large")
    result = probe(dst)
    stream = next(s for s in result["streams"] if s["codec_type"] == "video")
    return float(result["format"]["duration"]), stream["width"], stream["height"]


async def prepare(owner, message, url):
    client, peer = message.client, message.peer_id
    async with _lock:
        cache = getattr(owner, "_video_banners", {})
        if url in cache and cache[url][0] > time.monotonic():
            return cache[url][1]
        source = await client(UploadMediaRequest(peer, tl.InputMediaDocumentExternal(url)))
        doc = source.document
        native = extension(url) in ("gif", "mp4") and any(
            isinstance(a, (tl.DocumentAttributeAnimated, tl.DocumentAttributeVideo))
            and getattr(a, "video_codec", None) in (None, "h264", "avc1")
            for a in doc.attributes
        )
        if not native:
            if doc.size > MAX_BYTES:
                raise ValueError("Banner is too large for local conversion")
            with tempfile.TemporaryDirectory() as directory:
                src = Path(directory) / "source.bin"
                dst = Path(directory) / "banner.mp4"
                await client.download_media(doc, file=str(src))
                duration, width, height = await asyncio.to_thread(convert, src, dst)
                uploaded = tl.InputMediaUploadedDocument(
                    await client.upload_file(str(dst)), "video/mp4",
                    [tl.DocumentAttributeFilename("banner.mp4"),
                     tl.DocumentAttributeVideo(duration, width, height, supports_streaming=True)],
                )
                doc = (await client(UploadMediaRequest(peer, uploaded))).document
        media = tl.InputMediaDocument(get_input_document(doc))
        if len(cache) >= 8:
            cache.pop(next(iter(cache)))
        cache[url] = time.monotonic() + 600, media
        owner._video_banners = cache
        return media
