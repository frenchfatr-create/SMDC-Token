"""Independent channel watermarks. Keep the original photo setting."""
import asyncio
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from aiogram.types import BufferedInputFile
from PIL import Image, ImageOps

from db.settings import get_setting

KEYS = {"photo": "watermark_file_id", "video": "video_watermark_file_id"}


async def watermark_status():
    photo = await get_setting(KEYS["photo"])
    video = await get_setting(KEYS["video"])
    return f"Фото {'✅' if photo else '—'} · Видео {'✅' if video else '—'}"


def logo(data):
    with Image.open(BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as src:
        if src.width * src.height > 16_000_000:
            raise ValueError("Logo too large")
        mark = ImageOps.exif_transpose(src).convert("RGBA")
    bounds = mark.getchannel("A").getbbox()
    if not bounds:
        raise ValueError("Empty logo")
    return mark.crop(bounds)


async def download(bot, file_id):
    stream = BytesIO()
    await bot.download(file_id, destination=stream)
    return stream.getvalue()


def add_watermark_to_image(image_data, watermark_data):
    with Image.open(BytesIO(image_data)) as src:
        base = ImageOps.exif_transpose(src).convert("RGB")
    mark = logo(watermark_data)
    # Scale both original bounds down equally to preserve proportions.
    ratio = min(.68 * base.height / mark.height, .80 * base.width / mark.width) / 1.5
    mark = mark.resize(tuple(max(1, round(d * ratio)) for d in mark.size), Image.Resampling.LANCZOS)
    mask = mark.getchannel("A").point(lambda a: round(a * .775))
    base.paste(mark, ((base.width-mark.width)//2, (base.height-mark.height)//2), mask)
    result = BytesIO()
    base.save(result, "JPEG", quality=94)
    return result.getvalue()


process_photo_bytes_with_watermark = add_watermark_to_image


async def process_photo_with_watermark(bot, file_id):
    mark = await get_setting(KEYS["photo"])
    if not mark:
        return file_id
    data = await asyncio.to_thread(add_watermark_to_image, await download(bot, file_id),
                                   await download(bot, mark))
    return BufferedInputFile(data, filename="photo.jpg")


async def render_video(source, mark, output):
    # Lazy import because core.video uses the market's ListingError.
    from core.video import ffmpeg_path, run_ffmpeg
    filters = (
        "[0:V:0]pad=ceil(iw/2)*2:ceil(ih/2)*2[base];"
        "[1:v]format=rgba,pad=max(iw\\,ih):max(iw\\,ih):(ow-iw)/2:(oh-ih)/2:color=black@0[square];"
        "[square][base]scale2ref=w='max(2,min(iw,ih)*0.16)':h=ow"
        "[wm][frame];"
        "[frame][wm]overlay=x='W-w-min(W,H)*0.02':y='H-h-min(W,H)*0.02'[v]"
    )
    await run_ffmpeg([
        ffmpeg_path(), "-nostdin", "-loglevel", "error", "-filter_complex_threads", "1",
        "-protocol_whitelist", "file", "-f", "mov", "-i", str(source), "-i", str(mark),
        "-filter_complex", filters, "-map", "[v]", "-map", "0:a:0?",
        "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "22",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart",
        "-progress", "pipe:1", str(output)
    ], progress=lambda _: None)


async def process_video_with_watermark(bot, file_id):
    mark = await get_setting(KEYS["video"])
    if not mark:
        return file_id
    with TemporaryDirectory() as folder:
        source, png, output = (Path(folder) / name for name in ("in.mp4", "mark.png", "out.mp4"))
        image = logo(await download(bot, mark))
        image.thumbnail((1024, 1024))
        image.save(png)
        await bot.download(file_id, destination=source, timeout=180)
        await render_video(source, png, output)
        return BufferedInputFile(output.read_bytes(), filename="video.mp4")
