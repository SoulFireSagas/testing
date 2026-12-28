# database/ia_filterdb.py
import asyncio
import base64
import logging
import re
import time
from struct import pack

from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ASCENDING, TEXT
from pymongo.errors import BulkWriteError, DuplicateKeyError, OperationFailure
from pyrogram.file_id import FileId

import config

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

SAVED = 1
DUPLICATE = 0
ERROR = 2
RECONNECT_DELAY = 30

_URL_RE = re.compile(r"(?:https?://|t\.me/|telegram\.me/|telegram\.dog/|www\.)\S+", re.I)
_NAME_CLEAN = re.compile(r"[\[\]\(\)\{\}@_\-\.\+~`!#$%^&*=|\\/;:<>?\"']+")
_HSPACE = re.compile(r"[ \t\r\f\v]+")


def clean_text(text: str) -> str:
    if not text:
        return ""
    s = str(text)
    s = re.sub(r"<[^>]+>", " ", s)
    s = _URL_RE.sub(" ", s)
    s = _NAME_CLEAN.sub(" ", s)
    return " ".join(s.split())


def clean_name(text: str) -> str:
    return clean_text(text)


def clean_caption(text: str) -> str:
    """
    Preserve multi-line captions. Only collapse horizontal whitespace.
    """
    if not text:
        return ""
    s = str(text)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"<[^>]+>", " ", s)
    s = _URL_RE.sub(" ", s)
    s = _NAME_CLEAN.sub(" ", s)
    lines = []
    for line in s.split("\n"):
        line = _HSPACE.sub(" ", line).strip()
        lines.append(line)
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def build_doc(media):
    """
    Build document for the main repo schema:
      _id, file_name, file_size, caption, created_at (plain text epoch)
    """
    raw_id = getattr(media, "file_id", None)
    if not raw_id:
        return None
    try:
        packed, _ = unpack_new_file_id(raw_id)
    except Exception as e:
        logger.warning(f"Could not decode file_id: {e}")
        return None

    caption = getattr(media, "caption", None)
    caption_text = ""
    if caption:
        caption_text = getattr(caption, "html", None) or str(caption)

    raw_name = getattr(media, "file_name", None) or ""
    if not raw_name and caption_text:
        for line in str(caption_text).split("\n"):
            if line.strip():
                raw_name = line.strip()[:200]
                break

    size = int(getattr(media, "file_size", 0) or 0)

    return {
        "_id": packed,
        "file_name": clean_name(raw_name),
        "file_size": size,
        "caption": clean_caption(caption_text),
        "created_at": str(int(time.time())),
    }


class Shard:
    def __init__(self, number: int, uri: str):
        self.number = number
        self.uri = uri
        self.client = None
        self.col = None
        self.online = False
        self.full = False
        self.size = 0
        self.checked_at = 0.0
        self.retry_at = 0.0
        self.notified = False


class FileDB:
    def __init__(self):
        self.shards = []
        self.limit = int(config.DB_SIZE_LIMIT_MB * 1024 * 1024)
        self._ready = False
        self._save_sem = None
        self.round_robin = 0
        self._rr_lock = asyncio.Lock()

    async def init(self) -> bool:
        if self._ready:
            return any(s.online for s in self.shards)
        self._save_sem = asyncio.Semaphore(10)
        self.shards = [Shard(i, u) for i, u in enumerate(config.FILE_URIS, 1)]
        await asyncio.gather(*(self._connect(s) for s in self.shards))
        await asyncio.gather(*(self._refresh(s) for s in self.shards if s.online))
        self._ready = True
        online = [s.number for s in self.shards if s.online]
        logger.info(f"File DB shards online: {online} / {len(self.shards)}")
        return bool(online)

    async def close(self):
        for s in self.shards:
            if s.client is not None:
                s.client.close()
        self._ready = False

    async def _connect(self, shard: Shard):
        shard.retry_at = time.time() + RECONNECT_DELAY
        try:
            if shard.client is None:
                shard.client = AsyncIOMotorClient(shard.uri, serverSelectionTimeoutMS=8000, maxPoolSize=20)
            await shard.client.admin.command("ping")
            shard.col = shard.client[config.FILE_DB_NAME][config.FILE_COLLECTION_NAME]
            shard.online = True
        except Exception as e:
            shard.online = False
            logger.error(f"File DB {shard.number}: connection failed: {e}")

    async def _refresh(self, shard: Shard, force: bool = False):
        now = time.time()
        if not shard.online:
            if force or now >= shard.retry_at:
                await self._connect(shard)
            if not shard.online:
                return
        try:
            stats = await shard.col.database.command("dbstats")
            shard.size = int(stats.get("dataSize", 0)) + int(stats.get("indexSize", 0))
            shard.full = shard.size >= self.limit
            shard.checked_at = time.time()
        except Exception as e:
            logger.error(f"File DB {shard.number}: dbstats failed: {e}")
            shard.online = False
            shard.retry_at = time.time() + RECONNECT_DELAY

    def _needs_refresh(self, shard: Shard, now: float) -> bool:
        if shard.online:
            return now - shard.checked_at >= config.SIZE_CHECK_INTERVAL
        return now >= shard.retry_at

    async def _usable(self):
        now = time.time()
        if any(self._needs_refresh(s, now) for s in self.shards):
            stale = [s for s in self.shards if self._needs_refresh(s, time.time())]
            await asyncio.gather(*(self._refresh(s) for s in stale))
        return [s for s in self.shards if s.online and not s.full]

    async def _pick_round_robin(self):
        usable = await self._usable()
        if not usable:
            return None
        async with self._rr_lock:
            idx = self.round_robin % len(usable)
            self.round_robin += 1
            return usable[idx]

    @staticmethod
    def _is_quota_error(e: Exception) -> bool:
        return getattr(e, "code", None) == 8000 or "quota" in str(e).lower()

    async def _exists(self, shard: Shard, _id: str) -> bool:
        try:
            return await shard.col.find_one({"_id": _id}, {"_id": 1}) is not None
        except Exception:
            return False

    async def save_file(self, media, source: str = ""):
        if not self._ready:
            await self.init()
        async with self._save_sem:
            doc = build_doc(media)
            if doc is None:
                return False, ERROR
            online = [s for s in self.shards if s.online]
            if not online:
                return False, ERROR
            found = await asyncio.gather(*(self._exists(s, doc["_id"]) for s in online))
            if any(found):
                return False, DUPLICATE
            for shard in await self._usable():
                try:
                    await shard.col.insert_one(doc)
                    return True, SAVED
                except DuplicateKeyError:
                    return False, DUPLICATE
                except OperationFailure as e:
                    if self._is_quota_error(e):
                        shard.full = True
                        shard.checked_at = time.time()
                except Exception as e:
                    logger.error(f"File DB {shard.number}: insert failed: {e}")
            return False, ERROR

    async def save_many(self, docs: list[dict]):
        if not docs:
            return 0, 0, 0
        if not self._ready:
            await self.init()
        async with self._save_sem:
            usable = await self._usable()
            online = [s for s in self.shards if s.online]
            if not online:
                return 0, 0, len(docs)
            unique = {d["_id"]: d for d in docs}
            dup = len(docs) - len(unique)
            ids = list(unique)

            async def known(shard):
                try:
                    cursor = shard.col.find({"_id": {"$in": ids}}, {"_id": 1})
                    return {x["_id"] async for x in cursor}
                except Exception:
                    return set()

            found = set().union(*await asyncio.gather(*(known(s) for s in online)))
            dup += len(found)
            todo = [d for fid, d in unique.items() if fid not in found]
            saved = 0
            for shard in usable:
                if not todo:
                    break
                try:
                    res = await shard.col.insert_many(todo, ordered=False)
                    saved += len(res.inserted_ids)
                    todo = []
                except BulkWriteError as e:
                    errs = e.details.get("writeErrors", [])
                    saved += int(e.details.get("nInserted", 0))
                    dup += sum(1 for x in errs if x.get("code") == 11000)
                    if any(x.get("code") == 8000 for x in errs):
                        shard.full = True
                        shard.checked_at = time.time()
                    failed = sorted({x["index"] for x in errs if x.get("code") != 11000})
                    todo = [todo[i] for i in failed]
                except Exception as e:
                    logger.error(f"File DB {shard.number}: insert_many failed: {e}")
                    if self._is_quota_error(e):
                        shard.full = True
                        shard.checked_at = time.time()
            return saved, dup, len(todo)

    async def _search_one(self, shard, query: str, limit: int):
        words = [w for w in clean_text(query).lower().split() if w]
        if not words:
            return [], 0
        conds = []
        for w in words:
            pat = re.escape(w)
            conds.append({"$or": [
                {"file_name": {"$regex": pat, "$options": "i"}},
                {"caption": {"$regex": pat, "$options": "i"}},
            ]})
        flt = {"$and": conds}
        try:
            docs = await shard.col.find(flt).limit(limit).to_list(length=limit)
            count = await shard.col.count_documents(flt, limit=config.MAX_RESULTS)
            return docs, count
        except Exception as e:
            logger.error(f"File DB {shard.number}: search failed: {e}")
            return [], 0

    async def search_files(self, query: str, offset: int = 0, limit: int = 10):
        if not self._ready:
            await self.init()
        await self._usable()
        online = [s for s in self.shards if s.online]
        if not online:
            return [], 0
        results = await asyncio.gather(*(self._search_one(s, query, offset + limit) for s in online))
        merged = [d for docs, _ in results for d in docs]
        total = min(sum(c for _, c in results), config.MAX_RESULTS)
        return merged[offset:offset + limit], total

    async def get_file(self, _id: str):
        online = [s for s in self.shards if s.online]

        async def one(shard):
            try:
                return await shard.col.find_one({"_id": _id})
            except Exception:
                return None

        for doc in await asyncio.gather(*(one(s) for s in online)):
            if doc:
                return doc
        return None

    async def delete_file(self, _id: str) -> bool:
        deleted = False
        for s in self.shards:
            if not s.online:
                continue
            try:
                res = await s.col.delete_one({"_id": _id})
                if res.deleted_count:
                    deleted = True
            except Exception:
                pass
        return deleted

    async def count_files(self) -> int:
        if not self._ready:
            await self.init()

        async def count(shard):
            if not shard.online:
                return 0
            try:
                return await shard.col.estimated_document_count()
            except Exception:
                return 0

        return sum(await asyncio.gather(*(count(s) for s in self.shards)))

    async def get_stats(self):
        if not self._ready:
            await self.init()
        await asyncio.gather(*(self._refresh(s, force=True) for s in self.shards))

        async def count(shard):
            if not shard.online:
                return 0
            try:
                return await shard.col.estimated_document_count()
            except Exception:
                return 0

        counts = await asyncio.gather(*(count(s) for s in self.shards))
        rows = []
        for shard, files in zip(self.shards, counts):
            if not shard.online:
                status = "offline"
            elif shard.full:
                status = "full"
            else:
                status = "online"
            rows.append({
                "number": shard.number,
                "status": status,
                "files": files,
                "size": shard.size,
                "limit": self.limit,
                "free": max(0, self.limit - shard.size),
                "percent": (shard.size / self.limit * 100) if self.limit else 0,
            })
        return rows


filedb = FileDB()


async def save_file(media, source: str = ""):
    return await filedb.save_file(media, source)


def encode_file_id(s: bytes) -> str:
    r = b""
    n = 0
    for i in s + bytes([22]) + bytes([4]):
        if i == 0:
            n += 1
        else:
            if n:
                r += b"\x00" + bytes([n])
                n = 0
            r += bytes([i])
    return base64.urlsafe_b64encode(r).decode().rstrip("=")


def encode_file_ref(file_ref: bytes) -> str:
    return base64.urlsafe_b64encode(file_ref).decode().rstrip("=")


def unpack_new_file_id(new_file_id):
    decoded = FileId.decode(new_file_id)
    packed = encode_file_id(pack("<iiqq", int(decoded.file_type), decoded.dc_id,
                                  decoded.media_id, decoded.access_hash))
    return packed, encode_file_ref(decoded.file_reference)


# ---- Compatibility wrappers for the main repo ----
async def get_file_details(file_id):
    return await filedb.get_file(file_id)


async def get_search_results(query, max_results=10, offset=0, lang=None, qual=None,
                            episode=None, season=None, fast=False, return_time=False):
    docs, total = await filedb.search_files(query, offset=offset, limit=max_results)
    next_offset = offset + max_results
    if next_offset >= total:
        next_offset = ''
    return docs, next_offset, total


async def get_all_search_results(query):
    docs, _ = await filedb.search_files(query, offset=0, limit=config.MAX_RESULTS)
    return docs


async def delete_files(query):
    deleted = 0
    for s in filedb.shards:
        if not s.online:
            continue
        try:
            res = await s.col.delete_many({"file_name": {"$regex": re.escape(query), "$options": "i"}})
            deleted += res.deleted_count
        except Exception:
            pass
    return deleted


async def db_count_documents():
    return await filedb.count_files()


async def second_db_count_documents():
    return 0


async def init_indexes():
    for s in filedb.shards:
        if not s.online:
            continue
        try:
            await s.col.create_index([("file_name", TEXT), ("caption", TEXT)], name="file_name_caption_text")
            await s.col.create_index([("created_at", ASCENDING)])
        except Exception:
            pass


async def setup_database():
    await filedb.init()
    await init_indexes()
