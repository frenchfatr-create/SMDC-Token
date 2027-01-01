"""Prepare a complete, mobile-friendly MP4 from a private upload."""
import asyncio
import re
import shutil
from functools import lru_cache
from pathlib import Path

from core.market import ListingError

MIB = 1024 * 1024
MAX_VIDEO = 500 * MIB
MAX_PLAYBACK = 20 * MIB


@lru_cache(maxsize=1)
def ffmpeg_path():
    binary = shutil.which("ffmpeg")
    if binary:
        return binary
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        raise ListingError("На сервере не установлен FFmpeg. Сообщи администратору.", 503)


async def run_ffmpeg(args, progress=None):
    process = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL if progress else asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(900 if progress else 20):
            if progress:
                async for line in process.stdout:
                    if line.startswith(b"out_time_us="):
                        value = line.split(b"=", 1)[1].strip()
                        if value.isdigit():
                            progress(int(value) / 1_000_000)
                await process.wait()
            else:
                _, report = await process.communicate()
            if process.returncode:
                raise ListingError("Видео не читается. Попробуй другой MP4, MOV или WebM.", 400)
            if not progress:
                return report.decode(errors="replace")
    except TimeoutError as exc:
        raise ListingError("Обработка заняла слишком много времени. Сократи видео.", 422) from exc
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def prepare_video(source: Path, mime: str, on_progress):
    # Use a fixed demuxer, no playlists or network resources, no user filenames.
    demuxer = "matroska" if mime == "video/webm" else "mov"
    base = [
        await asyncio.to_thread(ffmpeg_path), "-hide_banner", "-nostdin", "-nostats", "-threads", "2",
        "-protocol_whitelist", "file", "-f", demuxer, "-i", str(source),
        "-map", "0:V:0",
    ]
    report = await run_ffmpeg(base + ["-frames:v", "1", "-f", "null", "-"])
    match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", report)
    if not match:
        raise ListingError("Не удалось определить длительность видео. Экспортируй его в MP4.", 422)
    h, m, s = map(float, match.groups())
    seconds = h * 3600 + m * 60 + s
    if seconds <= 0:
        raise ListingError("Пустое видео", 400)
    # Copy an already-compatible small MP4 without a second lossy encode.
    original = report.split("Stream mapping:", 1)[0]
    if (mime == "video/mp4" and source.stat().st_size <= MAX_PLAYBACK
            and re.search(r"Video: h264[^\n]*yuv420p\b", original)
            and ("Audio:" not in original or "Audio: aac" in original)):
        return source

    # Reserve headroom for audio and MP4 overhead, preserving the full duration.
    total_kbps = int(18 * MIB * 8 / seconds / 1000)
    audio = 80 if total_kbps >= 500 else 40
    video = min(4000, total_kbps - audio)
    if video < 80:
        raise ListingError("Видео слишком длинное для предпросмотра. Раздели его на части.", 422)
    side = 1280 if video >= 1200 else 854 if video >= 480 else 480
    scale = (f"scale='min(iw,{side})':'min(ih,{side})':force_original_aspect_ratio=decrease:"
             "force_divisible_by=2,setsar=1")
    output = source.with_suffix(".mp4")
    await run_ffmpeg(base + [
        "-loglevel", "error", "-progress", "pipe:1", "-map", "0:a:0?",
        "-map_metadata", "-1", "-map_chapters", "-1", "-vf", scale,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-threads", "2",
        "-fpsmax", "30", "-b:v", f"{video}k", "-maxrate", f"{video}k",
        "-bufsize", f"{video*2}k", "-c:a", "aac", "-b:a", f"{audio}k", "-ac", "2",
        "-movflags", "+faststart", "-fs", str(MAX_PLAYBACK + MIB), "-y", str(output),
    ], lambda t: on_progress(min(99, int(t / seconds * 100))))
    if not 0 < output.stat().st_size <= MAX_PLAYBACK:
        raise ListingError("Не удалось уместить видео в 20 МБ. Раздели ролик на части.", 422)
    return output
