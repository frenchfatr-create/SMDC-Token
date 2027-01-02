"""Offline integration tests. Run in a fresh process with python -m unittest."""
import asyncio
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import urlencode

from aiohttp import FormData, web
from aiohttp.test_utils import AioHTTPTestCase

tmp = tempfile.TemporaryDirectory()
os.environ.update(DATA_DIR=tmp.name, BOT_TOKEN="12345:offline", ADMIN_IDS="71,72",
                  PUBLIC_CHANNEL="@testmarket", PUBLIC_CHANNEL_URL="", LOG_CHAT_ID="",
                  SELL_COOLDOWN_SECONDS="0", SUPPORT_CONTACT="@DemoSupportBot",
                  AD_EXPIRY_DAYS="0")
from config import BOT_TOKEN, DB_PATH
from core.market import ListingError, moderate
from core.utils import format_prices
from core.video import MIB
from db.ads import create_ad, get_ad, set_published, update_product_number
from db.blocks import block_user
from db.catalog import catalog
from db.init import init_db
from db.users import set_user_rating
from keyboards.buy import product_list_kb
from webapp_api import setup_api

payload = {"title": "Синий мех", "price": "120.50", "description": "Сборка", "currency": "₽"}
sample = {"game": "Гром", "price_rub": 80, "price_stars": 45, "description": "Импульс",
          "kind": "service", "payment": "both", "contact": "@Pilot"}


def signed(uid, age=0, **profile):
    data = {"auth_date": str(int(time.time()) - age), "user": json.dumps(
        {"id": uid, "first_name": "Алексей", "username": "Pilot" + str(uid), **profile})}
    check = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
    key = hmac.digest(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256)
    data["hash"] = hmac.digest(key, check.encode(), hashlib.sha256).hex()
    return urlencode(data)


def fake_bot():
    bot = AsyncMock()
    bot.get_chat.return_value = SimpleNamespace(photo=None)
    bot.get_chat_member.return_value = SimpleNamespace(status="member")
    bot.send_message.return_value = SimpleNamespace(message_id=55)
    bot.send_photo.return_value = SimpleNamespace(message_id=56, photo=[SimpleNamespace(file_id="file")])
    bot.get_file.return_value = SimpleNamespace(file_size=5, file_path="private")
    bot.download_file.return_value = io.BytesIO(b"image")
    return bot


class MarketTests(AioHTTPTestCase):
    async def get_application(self):
        for name in (DB_PATH, Path(tmp.name)/"webapp_market.db"):
            Path(name).unlink(missing_ok=True)
        await init_db()
        app = web.Application(client_max_size=16 * 1024 * 1024)
        self.bot = fake_bot()
        setup_api(app, self.bot)
        return app

    async def request(self, path, uid=11, status=200, body=None, **kw):
        if body is not None:
            kw["json"] = body
        response = await self.client.request(
            "POST" if kw else "GET", "/api/" + path,
            headers={"X-Telegram-Init-Data": signed(uid)}, **kw)
        data = await response.json()
        self.assertEqual(response.status, status, data)
        return data

    async def test_profile_name_and_photo(self):
        url = "https://t.me/i/userpic/test.jpg"
        token = signed(11, first_name="\u3164  Борис", last_name="\uffa0", photo_url=url)
        response = await self.client.get("/api/profile", headers={"X-Telegram-Init-Data": token})
        profile = await response.json()
        self.assertEqual(profile["name"], "Борис")
        self.assertEqual(profile["photo_url"], url)
        self.bot.get_user_profile_photos.assert_not_awaited()

    async def test_private_avatar(self):
        path = "/api/profile/photo"
        self.assertEqual((await self.client.get(path)).status, 401)
        headers = {"X-Telegram-Init-Data": signed(11)}
        photos = self.bot.get_user_profile_photos
        photos.return_value = SimpleNamespace(photos=[])
        self.assertEqual((await self.client.get(path, headers=headers)).status, 204)
        photos.return_value = SimpleNamespace(photos=[[
            SimpleNamespace(width=640, file_id="large"), SimpleNamespace(width=160, file_id="small")
        ]])
        self.bot.download.return_value = io.BytesIO(b"avatar")
        response = await self.client.get(path + "?user_id=72", headers=headers)
        photos.assert_awaited_with(user_id=11, limit=1)
        self.bot.download.assert_awaited_once_with("small")
        self.assertEqual(response.content_type, "image/jpeg")
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.assertEqual(await response.read(), b"avatar")
        photos.side_effect = TimeoutError()
        self.assertEqual((await self.client.get(path, headers=headers)).status, 503)

    async def test_photo_refresh_in_same_telegram_session(self):
        token = signed(11, first_name="\u3164", photo_url="https://t.me/old.jpg")
        headers = {"X-Telegram-Init-Data": token}
        path = "/api/profile/photo"
        self.bot.get_user_profile_photos.return_value = SimpleNamespace(photos=[])
        self.assertEqual((await self.client.get(path, headers=headers)).status, 204)
        for file_id in ("new", "replacement"):
            self.bot.get_chat.return_value = SimpleNamespace(
                photo=SimpleNamespace(small_file_id=file_id))
            self.bot.download.return_value = io.BytesIO(file_id.encode())
            response = await self.client.get(path + "?user_id=72", headers=headers)
            self.bot.get_chat.assert_awaited_with(chat_id=11)
            self.bot.download.assert_awaited_with(file_id)
            self.assertEqual(await response.read(), file_id.encode())
            self.assertIn("no-store", response.headers["Cache-Control"])

    async def test_avatar_falls_back_when_private_chat_unavailable(self):
        self.bot.get_chat.side_effect = OSError()
        self.bot.get_user_profile_photos.return_value = SimpleNamespace(
            photos=[[SimpleNamespace(width=160, file_id="thumb")]])
        self.bot.download.return_value = io.BytesIO(b"fallback")
        response = await self.client.get("/api/profile/photo", headers={"X-Telegram-Init-Data": signed(11)})
        self.assertEqual(await response.read(), b"fallback")

    async def test_roles(self):
        for token in ("", "invalid", signed(71, 90000), signed(71, -200)):
            res = await self.client.get("/api/admin/queue", headers={"X-Telegram-Init-Data": token})
            self.assertEqual(res.status, 401)
        for endpoint in ("admin/queue", "admin/stats"):
            await self.request(endpoint, status=403)
        await self.request("admin/listings/1/moderate", body={"status":"approved"}, status=403)
        self.assertFalse((await self.request("admin/status"))["is_admin"])
        self.assertEqual((await self.request("profile"))["support"], "https://t.me/DemoSupportBot")
        self.bot.get_chat_member.return_value = SimpleNamespace(status="left")
        await self.request("listings", body=payload, status=403)
        await block_user(12)
        await self.request("listings", 12, body=payload, status=403)

    async def test_web_to_bot_and_back(self):
        result = await self.request("listings", body=payload)
        ad_id = result["id"]
        self.assertEqual((await get_ad(ad_id))["status"], "pending")
        self.assertEqual(await self.request("listings"), [])
        self.assertEqual(await self.request("my-listings", 12), [])
        self.assertEqual(len(await self.request("my-listings")), 1)
        self.assertEqual((await self.request("admin/queue", 71))[0]["user_id"], 11)
        await moderate(self.bot, 71, ad_id, approve=True)
        items = await self.request("listings", 12)
        self.assertNotIn("contact", items[0])
        self.assertNotIn("user_id", items[0])
        self.assertEqual(items[0]["link"], "https://t.me/testmarket/55")
        self.assertEqual((await self.request("listings/1/contact"))["contact"], "@Pilot11")
        self.assertTrue((await self.request("listings/1/favorite", 12, body={}))["favorite"])
        self.assertEqual(len(await self.request("favorites", 12)), 1)
        await self.request("listings/1/sold", 12, status=403, body={})
        await self.request("listings/1/sold", body={})
        await self.request("listings/1/sold", status=409, body={})
        self.assertEqual(await self.request("favorites", 12), [])
        self.assertEqual(await self.request("listings"), [])
        self.assertEqual((await self.request("profile"))["sold"], 1)
        self.assertEqual((await self.request("admin/stats", 72))["week"][-1]["count"], 1)
        self.bot.edit_message_text.assert_awaited_once()

    async def test_bot_to_web(self):
        ad_id = await create_ad(sample, 11, "Pilot")
        await set_user_rating(11, 4.7)
        await self.request(f"admin/listings/{ad_id}/moderate", 71, body={"status":"approved"})
        await self.request(f"admin/listings/{ad_id}/moderate", 72, status=409, body={"status":"rejected"})
        self.assertEqual((await get_ad(ad_id))["status"], "published")
        rows = await self.request("listings?kind=service&q=ИМПУЛЬС&currency=⭐&min=44&max=46")
        self.assertEqual(rows[0]["price_label"], "80 ₽ / 45 ⭐")
        self.assertEqual(rows[0]["rating"], 4.7)
        self.assertTrue((await self.request("profile"))["achievements"][-1]["earned"])
        self.assertEqual(await self.request("listings?currency=₽&min=81"), [])
        self.assertEqual(await self.request("listings?q=%25"), [])

    async def test_nfi_category(self):
        for kind in ("service", "nfi"):
            ad_id = await create_ad({**sample, "kind": kind}, 11, "Pilot")
            await set_published(ad_id, None)
        rows = await self.request("listings?kind=nfi")
        self.assertEqual([row["kind"] for row in rows], ["nfi"])
        self.assertCountEqual([row["kind"] for row in await self.request("listings")], ["service", "nfi"])

    async def test_pagination_and_order(self):
        for i in range(13):
            ad_id = await create_ad({**sample, "price_rub": 100+i}, 11, "Pilot")
            await set_published(ad_id, None)
        rows = await self.request("listings?sort=low&limit=2&offset=2")
        self.assertEqual([r["price"] for r in rows], [102, 103])
        self.assertEqual(len(await self.request("listings?offset=12")), 1)
        rows, total = await catalog(11, search="гром", sort="high")
        self.assertEqual(total, 13)
        self.assertEqual(rows[0]["price"], 112)
        kb = product_list_kb(rows[:10], 0, total, "all", "123", "new")
        self.assertTrue(all(len(b.callback_data.encode()) <= 64 for row in kb.inline_keyboard for b in row))

    async def test_rejection(self):
        await self.request("listings", body=payload)
        await self.request("admin/listings/1/moderate", 71, body={"status":"rejected","note":"<фото>"})
        self.assertEqual((await self.request("my-listings"))[0]["review_note"], "<фото>")
        self.assertIn("&lt;фото&gt;", self.bot.send_message.await_args.args[1])
        self.assertEqual(await self.request("admin/queue", 71), [])

    async def test_only_one_decision(self):
        ad_id = await create_ad(sample, 11, "Pilot")
        results = await asyncio.gather(moderate(self.bot, 71, ad_id, approve=True),
                                       moderate(self.bot, 72, ad_id, approve=False),
                                       return_exceptions=True)
        self.assertEqual(sum(isinstance(r, ListingError) for r in results), 1)
        self.assertIn((await get_ad(ad_id))["status"], ("published", "rejected"))

    async def test_retry_after_channel_failure(self):
        ad_id = await create_ad(sample, 11, "Pilot")
        self.bot.send_message.side_effect = RuntimeError("offline")
        with self.assertLogs(level="ERROR"):
            await self.request("admin/listings/1/moderate", 71, 502, {"status":"approved"})
        self.assertEqual((await get_ad(ad_id))["status"], "pending")
        self.bot.send_message.side_effect = None
        with patch("core.market.PUBLIC_CHANNEL", ""):
            await self.request("admin/listings/1/moderate", 71, body={"status":"approved"})
        self.assertEqual((await get_ad(ad_id))["status"], "published")

    async def test_validation(self):
        for change in ({"price":"NaN"}, {"price":"inf"}, {"price":49}, {"price":1.1,"currency":"⭐"},
                       {"price":"100.111"}, {"description":""}, {"title":[]},
                       {"kind":"currency","tokens":7501}, {"kind":"invalid"}, {"currency":"XXX"}):
            await self.request("listings", body={**payload, **change}, status=400)
        for q in ("sort=wrong", "min=NaN", "min=5", "limit=-1", "offset=-1", "currency=₽&min=4&max=3"):
            await self.request("listings?"+q, status=400)
        await self.request("listings", body={**payload,"currency":"⭐","price":"56"})
        self.assertEqual((await self.request("my-listings"))[0]["price_label"], "56 ⭐")

    async def test_media(self):
        data = FormData()
        for k, v in payload.items():
            data.add_field(k,v)
        data.add_field("media", b"image", filename="photo.jpg", content_type="image/jpeg")
        await self.request("listings", data=data)
        await self.request("listings/1/media/0", 12, 404)
        for uid in (11,71):
            res = await self.client.get("/api/listings/1/media/0",
                                        headers={"X-Telegram-Init-Data": signed(uid)})
            self.assertEqual(await res.read(), b"image")
        self.assertNotIn("file_id", str(await self.request("my-listings")))

    async def test_upload_limits_ownership_and_retry(self):
        path = "/api/uploads/" + "a"*32
        headers = {"X-Telegram-Init-Data": signed(11)}
        info = {**payload, "files": [{"type": "video/mp4", "size": 500 * MIB + 1}]}
        await self.request(path[5:], body=info, status=413)
        info["files"][0]["size"] = 500 * MIB
        first = await self.request(path[5:], body=info)
        self.assertEqual(first["chunk_size"], MIB)
        await self.request(path[5:], 12, status=404)
        missing = await self.client.get(path)
        self.assertEqual(missing.status, 401)
        part = path + "?index=0&offset=0"
        chunk = b"\0\0\0\x18ftyp" + b"a"*(MIB - 8)
        wrong = await self.client.put(part, data=chunk, headers={"X-Telegram-Init-Data": signed(12)})
        self.assertEqual(wrong.status, 404)
        for _ in range(2):
            response = await self.client.put(part, data=chunk, headers=headers)
            self.assertEqual((await response.json())["offset"], MIB)
        resumed = await self.request(path[5:], body=info)
        self.assertEqual(resumed["offset"], MIB)
        cancelled = await self.client.delete(path, headers=headers)
        self.assertEqual((await cancelled.json())["state"], "cancelled")
        self.assertEqual(list((Path(tmp.name)/".mini-uploads").iterdir()), [])
        self.bot.send_video.assert_not_called()

    async def test_invalid_and_blocked_uploads(self):
        path = "/api/uploads/" + "d"*32
        info = {**payload, "files": [{"type": "video/mp4", "size": 100}]}
        await block_user(45)
        await self.request(path[5:], 45, status=403, body=info)
        await self.request(path[5:], body=info)
        headers = {"X-Telegram-Init-Data": signed(11)}
        for blob in (b"x" * 10, b"x" * 100):
            response = await self.client.put(path + "?index=0&offset=0", data=blob, headers=headers)
            self.assertEqual(response.status, 400)
        self.assertEqual((await self.request(path[5:]))["offset"], 0)
        self.assertEqual(await self.request("my-listings"), [])

    async def test_mixed_album(self):
        from core.market import publish, send_for_review
        items = [{"type": kind, "file_id": str(i)}
                 for i, kind in enumerate(("photo", "photo", "video"))]
        ad = await get_ad(await create_ad({**sample, "media": items}, 11, "Pilot"))
        self.bot.send_media_group.return_value = [SimpleNamespace(message_id=44)] * 3
        await send_for_review(self.bot, 71, ad)
        self.assertEqual(await publish(self.bot, ad), 44)
        self.assertEqual(self.bot.send_media_group.await_count, 2)
        for call in self.bot.send_media_group.await_args_list:
            album = call.kwargs["media"]
            self.assertEqual([x.media for x in album], ["0", "1", "2"])
            self.assertEqual([x.type for x in album], ["photo", "photo", "video"])
        self.assertTrue(album[0].caption)
        self.assertFalse(any(x.caption for x in album[1:]))
        self.bot.send_photo.assert_not_awaited()
        self.bot.send_video.assert_not_awaited()

    async def test_video_and_photo_submission(self):
        path = "/api/uploads/" + "b"*32
        headers = {"X-Telegram-Init-Data": signed(11)}
        video = b"\x00\x00\x00\x18ftyp" + b"x"*45
        photo = b"\xff\xd8\xffphoto"
        info = {**payload, "files": [{"type":"video/mp4", "size":len(video)},
                                     {"type":"image/jpeg", "size":len(photo)}]}
        clip = SimpleNamespace(video=SimpleNamespace(
            file_id="private_clip", thumbnail=SimpleNamespace(file_id="private_thumb")))
        self.bot.send_media_group.return_value = [clip, self.bot.send_photo.return_value]
        await self.request(path[5:], body=info)
        async def prepared(source, mime, on_progress):
            self.assertEqual(source.read_bytes(), video)
            on_progress(75)
            return source
        with patch("core.uploads.prepare_video", prepared):
            for idx, data in enumerate((video, photo)):
                response = await self.client.put(f"{path}?index={idx}&offset=0", data=data, headers=headers)
                self.assertEqual(response.status, 200)
            for _ in range(100):
                job = await self.request(path[5:])
                if job["state"] in ("done","error"):
                    break
                await asyncio.sleep(.01)
            self.assertEqual(job["state"], "done", job)
            again = await self.request(path[5:], body=info)
            self.assertEqual(again["id"], job["id"])
        self.assertEqual((await self.request("my-listings"))[0]["media"], ["video", "photo"])
        self.assertEqual(len(await self.request("my-listings")), 1)
        await self.request("listings/1/media/0", 12, 404)
        thumb = await self.client.get("/api/listings/1/media/0?thumb=1",headers=headers)
        self.assertEqual(thumb.content_type, "image/jpeg")
        self.bot.get_file.assert_awaited_with("private_thumb")
        self.assertEqual(await thumb.read(), b"image")
        await set_published(1, None)
        item = (await self.request("listings", 12))[0]
        self.assertTrue(item["video_cover"])
        self.assertNotIn("private_clip", str(item))
        self.bot.session = Mock()
        self.bot.session.api.is_local = False
        self.bot.get_file.return_value = SimpleNamespace(file_size=len(video), file_path="internal")
        async def stream(**kw):
            yield video[:3]
            yield video[3:]
        self.bot.session.stream_content = stream
        response = await self.client.get("/api/listings/1/media/0", headers={"X-Telegram-Init-Data": signed(12)})
        self.assertEqual(response.content_length, len(video))
        self.assertEqual(response.content_type, "video/mp4")
        self.assertEqual(await response.read(), video)

    async def test_migration(self):
        ad_id = await create_ad(sample, 11, "Pilot")
        await update_product_number(ad_id, 2)
        source = Path(tmp.name)/"webapp_market.db"
        with sqlite3.connect(source) as old:
            old.execute("CREATE TABLE listings(id,user_id,username,title,description,price,currency,status,created_at)")
            for i,(currency,status) in enumerate([("$","approved"),("€","pending"),("₽","rejected")],1):
                old.execute("INSERT INTO listings VALUES (?,?,?,?,?,?,?,?,?)",
                            (i,22,"Player","Лот","Тест",55,currency,status,1700000000))
        original = source.read_bytes()
        await init_db()
        await init_db()
        self.assertEqual(original, source.read_bytes())
        self.assertEqual(len(await self.request("my-listings", 22)), 3)
        self.assertEqual((await get_ad(2))["price_rub"], 0)
        self.assertEqual(format_prices(await get_ad(2)), "55.00 $")
        self.assertEqual((await get_ad(4))["status"], "rejected")
        self.assertEqual(len(await self.request("listings")), 1)
        self.assertEqual((await get_ad(1))["product_number"], 2)
        self.assertNotEqual((await get_ad(2))["product_number"], 2)
