"""The catalog has only a Telegram-authenticated read endpoint and needs no listings."""
import io
import json
from unittest.mock import AsyncMock, patch

from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import UniqueGift

from tests.test_market import signed
from keyboards.common import main_menu
from webapp_api import setup_api


def gift():
    sticker = dict(file_id="private-file", file_unique_id="unique", width=512, height=512,
                   type="regular", is_animated=True, is_video=False,
                   thumbnail=dict(file_id="private-thumb", file_unique_id="thumb",
                                  width=128, height=128, file_size=20))
    return UniqueGift.model_validate(dict(
        gift_id="123", base_name="Plush Pepe", number=42, name="PlushPepe-42",
        model=dict(name="Model", rarity_per_mille=30, sticker=sticker),
        symbol=dict(name="Spark", rarity_per_mille=5, sticker=sticker),
        backdrop=dict(name="Blue", rarity_per_mille=20,
                      colors=dict(center_color=0x6CB4EF, edge_color=0x0000CE,
                                  symbol_color=77, text_color=88))))


class GiftTests(AioHTTPTestCase):
    async def get_application(self):
        app = web.Application()
        self.bot = AsyncMock()
        self.bot.get_unique_gift.return_value = gift()
        self.bot.download.return_value = io.BytesIO(b"RIFF1234WEBPdata")
        setup_api(app, self.bot)
        return app

    async def fetch(self, name="PlushPepe-42", uid=11):
        return await self.client.get("/api/gifts/" + name, headers={"X-Telegram-Init-Data": signed(uid)})

    async def test_minimal_fields_thumbnail_and_case_insensitive_cache(self):
        first = await self.fetch()
        self.assertEqual(first.status, 200)
        card = await first.json()
        self.assertEqual([card[k] for k in ("title", "number", "center", "edge")],
                         ["Plush Pepe", 42, "#6cb4ef", "#0000ce"])
        self.assertEqual(card["symbol"]["per_mille"], 5)
        self.assertTrue(card["thumbnail"].startswith("data:image/webp;base64,"))
        self.assertNotIn("private-", json.dumps(card))
        self.assertEqual(await (await self.fetch("plushpepe-42", 12)).json(), card)
        self.bot.get_unique_gift.assert_awaited_once_with(name="PlushPepe-42")
        self.bot.send_message.assert_not_awaited()

    async def test_validation_authentication_and_throttling(self):
        self.assertEqual((await self.client.get("/api/gifts/PlushPepe-42")).status, 401)
        for value in ("Pepe-0", "PlushPepe", "A--5", "B-2147483648", "foo.bar-42"):
            self.assertEqual((await self.fetch(value)).status, 400)
        self.bot.get_unique_gift.assert_not_awaited()
        self.bot.get_unique_gift.side_effect = TelegramBadRequest(method=None, message="secret")
        result = await self.fetch()
        self.assertEqual(result.status, 404)
        self.assertNotIn("secret", await result.text())
        self.assertEqual((await self.fetch("PlushPepe-43")).status, 429)
        self.bot.get_unique_gift.side_effect = TimeoutError()
        self.assertEqual((await self.fetch(uid=12)).status, 503)

    async def test_optional_thumbnail(self):
        self.bot.download.side_effect = TimeoutError()
        response = await self.fetch()
        self.assertEqual(response.status, 200)
        self.assertIsNone((await response.json())["thumbnail"])

    async def test_menu_keeps_existing_url(self):
        with patch("keyboards.common.WEBAPP_URL", "https://example.org/app?mode=1"):
            menu = main_menu(10).inline_keyboard
            self.assertEqual(menu[0][0].web_app.url, "https://example.org/app?mode=1")
            self.assertEqual(menu[1][0].web_app.url, "https://example.org/app?mode=1&section=nft")
        with patch("keyboards.common.WEBAPP_URL", ""):
            self.assertFalse(any(b.web_app for row in main_menu(10).inline_keyboard for b in row))
