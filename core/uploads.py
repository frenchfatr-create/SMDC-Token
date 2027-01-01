"""Bounded, resumable listing uploads for one running Mini App instance."""
import asyncio
from dataclasses import dataclass, field
import logging
from pathlib import Path
import shutil
import tempfile
import time

from aiohttp import web
from aiogram.types import FSInputFile

from config import DATA_DIR
from core.market import ListingError
from core.video import MAX_VIDEO, MIB, prepare_video
from core.web_media import BOT, USER, MAX_FILE, send_asset
from db.blocks import is_blocked

CHUNK = MIB
VIDEOS = {"video/mp4", "video/quicktime", "video/webm"}
PHOTOS = {"image/jpeg", "image/png"}
EXPIRY = 3600


@dataclass
class Upload:
    key: str
    owner: int
    ad: dict
    files: list
    directory: Path
    state: str = "uploading"
    index: int = 0
    offset: int = 0
    percent: int = 0
    error: str = ""
    result: dict = field(default_factory=dict)
    touched: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    task: asyncio.Task | None = None

    def status(self):
        return web.json_response({
            "state": self.state, "index": self.index, "offset": self.offset,
            "percent": self.percent, "error": self.error, "chunk_size": CHUNK,
            **self.result,
        })

    def remaining(self):
        if self.state != "uploading":
            return 0
        return sum(f["size"] for f in self.files[self.index:]) - self.offset

    def cleanup(self):
        shutil.rmtree(self.directory, ignore_errors=True)


def validate_files(files):
    if not isinstance(files, list) or not 1 <= len(files) <= 3:
        raise ListingError("Добавь от одного до трёх файлов", 400)
    for item in files:
        if not isinstance(item, dict) or item.get("type") not in VIDEOS | PHOTOS:
            raise ListingError("Поддерживаются JPEG, PNG, MP4, MOV и WebM", 400)
        limit = MAX_VIDEO if item["type"] in VIDEOS else MAX_FILE
        if type(item.get("size")) is not int or not 0 < item["size"] <= limit:
            raise ListingError(f"Размер файла должен быть от 1 байта до {limit // MIB} МБ", 413)


def write_part(path, offset, data, mime):
    if not offset:
        if mime in {"video/mp4", "video/quicktime"}:
            valid = data[4:8] in (b"ftyp", b"moov", b"wide", b"mdat", b"free")
        else:
            valid = data.startswith({
                "video/webm": b"\x1a\x45\xdf\xa3", "image/png": b"\x89PNG\r\n\x1a\n",
                "image/jpeg": b"\xff\xd8\xff",
            }[mime])
        if not valid:
            raise ListingError("Содержимое файла не соответствует формату.", 400)
    with path.open("r+b" if offset else "wb") as output:
        output.seek(offset)
        output.write(data)


def setup_uploads(app, *, parse_fields, check_seller, save_listing):
    root = Path(DATA_DIR) / ".mini-uploads"
    jobs = {}
    encoder = asyncio.Semaphore(1)
    send_slots = asyncio.Semaphore(3)

    async def expire():
        while True:
            await asyncio.sleep(60)
            for uid, job in list(jobs.items()):
                if (time.monotonic() - job.touched > EXPIRY and not job.lock.locked()
                        and (job.task is None or job.task.done())):
                    job.cleanup()
                    del jobs[uid]

    async def lifecycle(_app):
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        for path in root.glob("transfer-*"):
            shutil.rmtree(path, ignore_errors=True)
        janitor = asyncio.create_task(expire())
        yield
        tasks = [janitor] + [j.task for j in jobs.values() if j.task]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for job in jobs.values():
            job.cleanup()

    async def process(job, user):
        try:
            prepared = []
            for index, meta in enumerate(job.files):
                path = job.directory / str(index)
                mime = meta["type"]
                video = mime in VIDEOS
                if video:
                    job.state, job.index, job.percent = "queued", index, 0
                    async with encoder:
                        job.state = "encoding"
                        path = await prepare_video(path, mime, lambda p: setattr(job, "percent", p))
                ext = "mp4" if video else "png" if mime == "image/png" else "jpg"
                prepared.append((FSInputFile(path, filename="listing." + ext), video))

            if await is_blocked(job.owner):
                raise ListingError("Вам запрещено выставлять товары", 403)
            job.state = "sending"
            media = []
            async with send_slots:
                for index, (file, video) in enumerate(prepared):
                    job.index = index
                    media.append(await send_asset(app[BOT], job.owner, file, video))
            job.ad["media"] = media
            job.state = "saving"
            job.result = await save_listing(app, user, job.ad)
            job.state = "done"
        except ListingError as exc:
            job.error, job.state = str(exc), "error"
        except Exception:
            logging.exception("Media processing failed")
            job.error, job.state = "Ошибка обработки вложений. Попробуй ещё раз.", "error"
        finally:
            job.touched = time.monotonic()
            job.cleanup()

    def find(request):
        job = jobs.get(request[USER]["id"])
        if job is None or job.key != request.match_info["key"]:
            raise ListingError("Сессия загрузки истекла. Начни заново.", 404)
        return job

    async def start(request):
        user = request[USER]
        uid, key = user["id"], request.match_info["key"]
        if request.content_length is None or request.content_length > 32768:
            raise ListingError("Некорректное описание загрузки", 400)
        data = await request.json()
        if not isinstance(data, dict):
            raise ListingError("Проверь данные", 400)
        validate_files(data.get("files"))
        ad = parse_fields(data, user)
        old = jobs.get(uid)
        if old and old.key == key:
            return old.status()
        await check_seller(app, uid)
        old = jobs.get(uid)
        if old:
            if old.key == key:
                return old.status()
            if old.lock.locked() or old.state not in ("uploading", "done", "error"):
                raise ListingError("Дождись обработки предыдущего объявления", 409)
            old.cleanup()
            del jobs[uid]
        outstanding = sum(job.remaining() for job in jobs.values())
        required = sum(f["size"] for f in data["files"])
        if outstanding + required + 128 * MIB > shutil.disk_usage(root).free:
            raise ListingError("На сервере мало свободного места. Попробуй позже.", 507)
        folder = Path(tempfile.mkdtemp(prefix="transfer-", dir=root))
        job = jobs[uid] = Upload(key, uid, ad, data["files"], folder)
        return job.status()

    async def status(request):
        return find(request).status()

    async def part(request):
        job = find(request)
        size = request.content_length
        if size is None or not 0 < size <= CHUNK:
            raise ListingError("Некорректный размер части файла", 413)
        data = await request.read()
        index = int(request.query.get("index", "-1"))
        offset = int(request.query.get("offset", "-1"))
        if index < 0 or index >= len(job.files) or offset < 0 or offset >= job.files[index]["size"]:
            raise ListingError("Некорректный номер файла или смещение", 400)
        async with job.lock:
            if find(request) is not job:
                raise ListingError("Загрузка уже закрыта", 409)
            # Lost response or a repeated PUT: report the committed offset.
            if (index, offset) != (job.index, job.offset) or job.state != "uploading":
                return job.status()
            meta = job.files[index]
            if len(data) != min(CHUNK, meta["size"] - offset):
                raise ListingError("Размер части файла не совпадает", 400)
            try:
                await asyncio.to_thread(write_part, job.directory / str(index),
                                        offset, data, meta["type"])
            except OSError as exc:
                raise ListingError("Не удалось записать файл на сервер", 507) from exc
            job.touched = time.monotonic()
            job.offset += len(data)
            if job.offset == meta["size"]:
                job.offset = 0
                job.index += 1
                if job.index == len(job.files):
                    job.state, job.index = "queued", 0
                    job.task = asyncio.create_task(process(job, request[USER]))
            return job.status()

    async def cancel(request):
        job = find(request)
        async with job.lock:
            if job.state == "uploading" and jobs.get(job.owner) is job:
                del jobs[job.owner]
                job.cleanup()
                return web.json_response({"state": "cancelled"})
            return job.status()

    route = r"/api/uploads/{key:[a-f0-9]{32}}"
    app.cleanup_ctx.append(lifecycle)
    app.add_routes([web.post(route, start), web.put(route, part),
                    web.get(route, status), web.delete(route, cancel)])
