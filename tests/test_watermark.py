import os
import subprocess
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, patch

from PIL import Image

os.environ.setdefault("BOT_TOKEN", "12345:offline")
from core import watermark as wm
from core.video import ffmpeg_path


def png(size, color):
    out = BytesIO()
    Image.new("RGBA", size, color).save(out, "PNG")
    return out.getvalue()


class WatermarkTests(unittest.IsolatedAsyncioTestCase):
    def test_centered_photo(self):
        image = wm.add_watermark_to_image(png((800, 500), "black"), png((80, 120), "white"))
        red = Image.open(BytesIO(image)).getchannel("R")
        self.assertAlmostEqual(red.getpixel((400, 250)), 198, delta=3)
        self.assertEqual(red.point(lambda p: 255 if p > 70 else 0).getbbox(), (324, 136, 475, 363))

    async def test_video_off_with_legacy_photo(self):
        settings = {"watermark_file_id": "original"}
        with patch.object(wm, "get_setting", AsyncMock(side_effect=settings.get)):
            self.assertEqual(await wm.process_video_with_watermark(None, "clip"), "clip")

    async def test_bottom_right_video(self):
        with tempfile.TemporaryDirectory() as folder:
            source, mark, output = (Path(folder) / p for p in ("in.mp4", "logo.png", "out.mp4"))
            mark.write_bytes(png((80, 80), "red"))
            ff = [ffmpeg_path(), "-loglevel", "error"]
            subprocess.run(ff + ["-f", "lavfi", "-i", "color=black:s=1136x512:d=1",
                                 "-f", "lavfi", "-i", "sine=duration=1", str(source)], check=True)
            await wm.render_video(source, mark, output)
            frame = subprocess.check_output(ff + ["-ss", "0.8", "-i", str(output),
                "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"])
            red = Image.open(BytesIO(frame)).getchannel("R")
            bounds = red.point(lambda p: 255 if p > 120 else 0).getbbox()
            for actual, expected in zip(bounds, (1044, 420, 1126, 502)):
                self.assertAlmostEqual(actual, expected, delta=2)
            subprocess.run(ff + ["-i", str(output), "-map", "0:a", "-f", "null", "-"], check=True)

    async def test_custom_emoji_and_sticker(self):
        from types import SimpleNamespace
        from handlers.admin.watermark import select_logo
        sticker = SimpleNamespace(is_video=False, is_animated=False, file_id="mark")
        message = SimpleNamespace(photo=None, document=None, sticker=sticker)
        self.assertEqual(await select_logo(message), (sticker, False))
        message.sticker = None
        message.entities = [SimpleNamespace(type="custom_emoji", custom_emoji_id="23")]
        message.bot = AsyncMock()
        message.bot.get_custom_emoji_stickers.return_value = [sticker]
        self.assertEqual(await select_logo(message), (sticker, False))
        message.bot.get_custom_emoji_stickers.assert_awaited_once_with(custom_emoji_ids=["23"])
        sticker.is_animated = True
        sticker.thumbnail = "preview"
        self.assertEqual(await select_logo(message), ("preview", True))
