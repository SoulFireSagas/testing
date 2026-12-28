# plugins/index.py
import asyncio
import logging
import time
from collections import deque

from pyrogram import Client, enums, filters
from pyrogram.errors import FloodWait
from pyrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
from database.forward_db import forward_db
from database.ia_filterdb import build_doc, filedb
from utils import LINK_RE, fmt_time, get_media, should_index, temp

logger = logging.getLogger(__name__)

CHUNK_SIZE = 200
FETCH_WORKERS = 1
SAVE_BATCH = 500
START_DELAY = 2.0
MIN_DELAY = 0.2
MAX_DELAY = 8.0
PENALTY_FACTOR = 1.6
RELAX_AFTER = 30.0
RELAX_FACTOR = 0.7
SPEED_UP_AFTER = 8
CLEAN_RELAX_FACTOR = 0.9
SLOW_CALL = 4.0
FETCH_TIMEOUT = 120
MAX_RETRIES = 5
STATUS_EDIT_INTERVAL = 60
CHECKPOINT_EVERY = CHUNK_SIZE * 5
FLOOD_LOG_MAX = 500

STOP_CB = "idx:stop"
CANCEL_CB = "idx:cancel"
CLOSE_CB = "idx:close"
RESTART_CB = "idx:restart"
CONTINUE_CB = "idx:continue"
DELETE_CB = "idx:delete"

_active_job = None


class IndexJob:
    def __init__(self, chat_id, start_id, end_id, mode="top_to_bottom"):
        self.chat_id = chat_id
        self.start_id = start_id
        self.end_id = end_id
        self.mode = mode
        self.total = abs(start_id - end_id) + 1
        self.current_id = start_id
        self.checked = 0
        self.saved = 0
        self.duplicates = 0
        self.filtered = 0
        self.no_media = 0
        self.errors = 0
        self.error_msg = ""
        self.started_at = time.time()
        self.cancel = asyncio.Event()
        self.finished = asyncio.Event()
        self.pace = None
        self.durable_id = None
        self.durable_ok = True
        self.status = "running"
        self.flood_log = []
        self._cancel_kind = "stop"


def _is_private_admin(message: Message) -> bool:
    if not message.from_user or message.chat.type != enums.ChatType.PRIVATE:
        return False
    uid = message.from_user.id
    return uid == temp.OWNER or uid in set(temp.ADMINS)


def _is_private_admin_user(user) -> bool:
    if not user:
        return False
    uid = user.id
    return uid == temp.OWNER or uid in set(temp.ADMINS)


def _forward_info(message):
    origin = getattr(message, "forward_origin", None)
    if origin:
        return getattr(origin, "chat", None), getattr(origin, "message_id", None)
    return (getattr(message, "forward_from_chat", None),
            getattr(message, "forward_from_message_id", None))


def _parse_link(token: str):
    m = LINK_RE.match(token.strip())
    if not m:
        return None, None
    raw_peer, msg_id = m.group(1), int(m.group(2))
    if "/c/" in token:
        return int(f"-100{raw_peer}"), msg_id
    return raw_peer, msg_id


def _parse_target(message: Message, parts: list[str]):
    reply = message.reply_to_message
    if reply:
        chat, mid = _forward_info(reply)
        if chat is not None and mid:
            return chat.id, int(mid)
    if len(parts) > 1:
        return _parse_link(parts[1])
    return None, None


async def _canonical_chat(client: Client, chat_id):
    if isinstance(chat_id, str):
        try:
            return (await client.get_chat(chat_id)).id
        except Exception:
            return chat_id
    return chat_id


def _chunks(start_id: int, end_id: int):
    cur = start_id
    if start_id >= end_id:
        while cur >= end_id:
            low = max(end_id, cur - CHUNK_SIZE + 1)
            yield list(range(cur, low - 1, -1))
            cur = low - 1
    else:
        while cur <= end_id:
            high = min(end_id, cur + CHUNK_SIZE - 1)
            yield list(range(cur, high + 1))
            cur = high + 1


async def _sleep(cancel, seconds):
    try:
        await asyncio.wait_for(cancel.wait(), timeout=seconds)
    except asyncio.TimeoutError:
        pass


class _Pace:
    def __init__(self, cancel):
        self.cancel = cancel
        now = time.monotonic()
        self.delay = START_DELAY
        self.next_at = now + START_DELAY
        self.blocked_until = 0.0
        self.quiet_since = now
        self.clean = 0
        self.throttles = 0
        self.floods = 0
        self.flood_wait_total = 0.0
        self._lock = asyncio.Lock()

    def _decay(self, now):
        if self.delay > MIN_DELAY and now - self.quiet_since >= RELAX_AFTER:
            self.delay = max(MIN_DELAY, self.delay * RELAX_FACTOR)
            self.quiet_since = now

    async def gate(self):
        while not self.cancel.is_set():
            async with self._lock:
                now = time.monotonic()
                self._decay(now)
                ready = max(self.next_at, self.blocked_until)
                if ready <= now:
                    self.next_at = now + self.delay
                    return True
                wait = ready - now
            await _sleep(self.cancel, min(wait, 1.0))
        return False

    def throttle(self, waited=0.0):
        self.throttles += 1
        self.clean = 0
        self.quiet_since = time.monotonic()
        self.delay = min(MAX_DELAY, self.delay * PENALTY_FACTOR + waited * 0.05)

    def flood(self, seconds):
        self.floods += 1
        self.flood_wait_total += seconds
        self.blocked_until = max(self.blocked_until, time.monotonic() + seconds + 1)
        self.throttle(seconds)

    def ok(self, elapsed):
        if elapsed >= SLOW_CALL:
            self.throttle(elapsed)
            return
        self.clean += 1
        if self.clean >= SPEED_UP_AFTER:
            self.clean = 0
            self.delay = max(MIN_DELAY, self.delay * CLEAN_RELAX_FACTOR)


def _format(job, state="Running"):
    elapsed = max(1.0, time.time() - job.started_at)
    rate = job.checked / elapsed
    pct = min(100.0, job.checked / job.total * 100.0) if job.total else 100.0
    lines = [
        f"**Indexing {state} ({job.mode})**",
        f"Chat: `{job.chat_id}`",
        f"Range: `{job.start_id}` -> `{job.end_id}` | Now: `{job.current_id}`",
        f"Progress: `{job.checked}/{job.total}` (`{pct:.1f}%`)",
        f"Saved: `{job.saved}` | Dup: `{job.duplicates}` | Errors: `{job.errors}`",
        f"Speed: `{rate:.0f} msg/s` | Elapsed: `{fmt_time(elapsed)}`",
    ]
    if job.pace:
        lines.append(
            f"FloodWaits: `{job.pace.floods}` (`{job.pace.flood_wait_total:.0f}s`) | Delay: `{job.pace.delay:.1f}s`"
        )
    if state == "Running" and rate > 0:
        lines.append(f"ETA: `{fmt_time((job.total - job.checked) / rate)}`")
    if job.error_msg:
        lines.append(f"Reason: `{job.error_msg}`")
    return "\n".join(lines)


def _active_markup():
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("⏹ Stop", callback_data=STOP_CB),
        InlineKeyboardButton("✖ Cancel", callback_data=CANCEL_CB),
    ]])


def _closed_markup(status, chat_id, mode="top_to_bottom"):
    rows = []
    if status in ("stopped", "failed", "completed"):
        rows.append([
            InlineKeyboardButton("🔄 Restart", callback_data=f"{RESTART_CB}:{chat_id}:{mode}"),
            InlineKeyboardButton("▶️ Continue", callback_data=f"{CONTINUE_CB}:{chat_id}:{mode}"),
        ])
    if status == "cancelled":
        rows.append([InlineKeyboardButton("🗑 Delete", callback_data=f"{DELETE_CB}:{chat_id}:{mode}")])
    rows.append([InlineKeyboardButton("✖ Close", callback_data=CLOSE_CB)])
    return InlineKeyboardMarkup(rows)


async def _fetch(client, job, ids, pace):
    errors = 0
    while errors < MAX_RETRIES:
        if not await pace.gate():
            return None
        started = time.monotonic()
        try:
            msgs = await asyncio.wait_for(client.get_messages(job.chat_id, ids), timeout=FETCH_TIMEOUT)
        except FloodWait as e:
            pace.flood(e.value)
            since = int(time.time() - job.started_at)
            if len(job.flood_log) < FLOOD_LOG_MAX:
                job.flood_log.append((since, int(e.value)))
            logger.warning(f"FLOODWAIT t=+{since}s value={e.value}s delay={pace.delay:.2f}s")
            continue
        except Exception as e:
            errors += 1
            logger.warning(f"get_messages failed ({errors}/{MAX_RETRIES}): {e}")
            await _sleep(job.cancel, 2 * errors)
            continue
        pace.ok(time.monotonic() - started)
        if msgs is None:
            return []
        return msgs if isinstance(msgs, list) else [msgs]
    return None


async def _produce(client, job, pace, save_q):
    pending = deque()
    buffer = []
    last_ckpt_checked = 0

    async def flush(checkpoint):
        nonlocal buffer
        await save_q.put((buffer, job.current_id, checkpoint))
        buffer = []

    async def drain_one():
        nonlocal last_ckpt_checked
        ids, task = pending.popleft()
        msgs = await task
        job.checked += len(ids)
        job.current_id = ids[-1]
        if msgs is None:
            if not job.cancel.is_set():
                job.errors += len(ids)
                job.durable_ok = False
            return
        for m in msgs:
            media = get_media(m)
            if media is None:
                job.no_media += 1
                continue
            if not should_index(media):
                job.filtered += 1
                continue
            doc = build_doc(media)
            if doc is None:
                job.errors += 1
                continue
            buffer.append(doc)
        if job.checked - last_ckpt_checked >= CHECKPOINT_EVERY:
            last_ckpt_checked = job.checked
            await flush(checkpoint=True)
        elif len(buffer) >= SAVE_BATCH:
            await flush(checkpoint=False)

    try:
        for ids in _chunks(job.start_id, job.end_id):
            if job.cancel.is_set():
                break
            while len(pending) >= FETCH_WORKERS:
                await drain_one()
            pending.append((ids, asyncio.create_task(_fetch(client, job, ids, pace))))
        while pending and not job.cancel.is_set():
            await drain_one()
        if buffer and not job.cancel.is_set():
            await flush(checkpoint=False)
    finally:
        for _, task in pending:
            task.cancel()
        await save_q.put(None)


async def _saver(job, save_q):
    while True:
        item = await save_q.get()
        if item is None:
            return
        docs, done_id, checkpoint = item
        if job.cancel.is_set():
            continue
        try:
            saved, dup, err = await filedb.save_many(docs)
        except Exception as e:
            logger.error(f"save_many failed: {e}")
            saved, dup, err = 0, 0, len(docs)
        job.saved += saved
        job.duplicates += dup
        job.errors += err
        if err:
            job.durable_ok = False
        if job.durable_ok:
            job.durable_id = done_id
            if checkpoint:
                await _persist(job)


async def _persist(job):
    await forward_db.save_index_job(job.chat_id, job.mode, {
        "chat_id": job.chat_id, "start_id": job.start_id, "end_id": job.end_id,
        "mode": job.mode, "current_id": job.durable_id,
        "checked": job.checked, "saved": job.saved, "duplicates": job.duplicates,
        "filtered": job.filtered, "no_media": job.no_media, "errors": job.errors,
        "status": job.status,
    })


async def _status_loop(job, status_msg):
    last = ""
    while True:
        try:
            await asyncio.wait_for(job.finished.wait(), timeout=STATUS_EDIT_INTERVAL)
            return
        except asyncio.TimeoutError:
            pass
        text = _format(job)
        if text == last:
            continue
        try:
            await status_msg.edit_text(text, reply_markup=_active_markup())
            last = text
        except Exception:
            pass


async def _run_job(client, job, status_msg):
    global _active_job
    _active_job = job
    temp.INDEXING = True
    job.pace = pace = _Pace(job.cancel)
    save_q = asyncio.Queue(maxsize=2)
    saver = asyncio.create_task(_saver(job, save_q))
    status = asyncio.create_task(_status_loop(job, status_msg))
    try:
        await _produce(client, job, pace, save_q)
    except Exception as e:
        job.error_msg = str(e)[:200]
        logger.exception("Index job failed")
    finally:
        await asyncio.gather(saver, return_exceptions=True)
        job.finished.set()
        await asyncio.gather(status, return_exceptions=True)
        temp.INDEXING = False
        _active_job = None

    if job.error_msg:
        job.status = "failed"
    elif job.cancel.is_set():
        job.status = "cancelled" if job._cancel_kind == "cancel" else "stopped"
    else:
        job.status = "completed" if job.durable_ok else "failed"

    await _persist(job)
    try:
        await status_msg.edit_text(
            _format(job, job.status.capitalize()),
            reply_markup=_closed_markup(job.status, job.chat_id, job.mode),
        )
    except Exception:
        pass


async def _launch(client, message, job, resumed=False):
    if temp.INDEXING:
        await message.reply_text("An indexing job is already running.")
        return
    temp.INDEXING = True
    try:
        await client.get_messages(job.chat_id, max(job.start_id, job.end_id))
    except Exception as e:
        temp.INDEXING = False
        await message.reply_text(f"Cannot read `{job.chat_id}`: `{e}`. Make me admin.")
        return
    status_msg = await message.reply_text(_format(job, "Starting"), reply_markup=_active_markup())
    asyncio.create_task(_run_job(client, job, status_msg))


@Client.on_message(filters.command("index") & filters.private)
async def index_cmd(client, message):
    if not _is_private_admin(message):
        return
    parts = (message.text or "").strip().split()
    chat_id, end_id = _parse_target(message, parts)
    if not chat_id or not end_id:
        await message.reply_text("Reply to a forwarded message, or pass a link:\n`/index https://t.me/c/123/50000`")
        return
    chat_id = await _canonical_chat(client, chat_id)
    ckpt = await forward_db.get_index_job(chat_id, "top_to_bottom")
    if ckpt and ckpt.get("status") in ("running", "stopped", "failed") and ckpt.get("current_id"):
        start = min(end_id, int(ckpt["current_id"]) + 1)
        await _launch(client, message, IndexJob(chat_id, start, end_id, "top_to_bottom"), resumed=True)
        return
    await _launch(client, message, IndexJob(chat_id, 1, end_id, "top_to_bottom"))


@Client.on_message(filters.command("aindex") & filters.private)
async def aindex_cmd(client, message):
    if not _is_private_admin(message):
        return
    parts = (message.text or "").strip().split()
    usage = "Usage: `/aindex <chat_id> <start> <end>`"
    if len(parts) != 4:
        await message.reply_text(usage)
        return
    try:
        chat_id, start, end = int(parts[1]), int(parts[2]), int(parts[3])
    except ValueError:
        await message.reply_text(usage)
        return
    if start < 1 or end < start:
        await message.reply_text(usage)
        return
    await _launch(client, message, IndexJob(chat_id, start, end, "range"))


@Client.on_message(filters.command("status") & filters.private)
async def status_cmd(client, message):
    if not _is_private_admin(message):
        return
    parts = (message.text or "").strip().split()
    if len(parts) > 1:
        try:
            chat_id = int(parts[1])
        except ValueError:
            await message.reply_text("Usage: `/status <channel_id>`")
            return
        live = await forward_db.get_live_job(chat_id)
        if live:
            await message.reply_text(
                f"**Live** `{chat_id}`: last_message_id = `{live.get('last_message_id')}`"
            )
        found_any = False
        for mode in ("top_to_bottom", "range"):
            doc = await forward_db.get_index_job(chat_id, mode)
            if not doc:
                continue
            found_any = True
            text = (
                f"**Channel `{chat_id}` — {mode}**\n"
                f"Status: `{doc.get('status')}`\n"
                f"Range: `{doc.get('start_id')}` -> `{doc.get('end_id')}` | Now: `{doc.get('current_id')}`\n"
                f"Saved: `{doc.get('saved')}` | Dup: `{doc.get('duplicates')}` | Errors: `{doc.get('errors')}`"
            )
            await message.reply_text(text, reply_markup=_closed_markup(doc.get("status"), chat_id, mode))
        if not live and not found_any:
            await message.reply_text("No records for that channel.")
        return
    if _active_job is not None:
        await message.reply_text(_format(_active_job), reply_markup=_active_markup())
    else:
        await message.reply_text("No job running. Use `/status <channel_id>` for saved jobs.")


@Client.on_message(filters.command("cancel") & filters.private)
async def cancel_cmd(client, message):
    if not _is_private_admin(message):
        return
    if _active_job is None:
        await message.reply_text("No indexing job is running.")
        return
    _active_job._cancel_kind = "cancel"
    _active_job.cancel.set()
    await message.reply_text("Cancelling indexing...")


@Client.on_callback_query(filters.regex(rf"^{STOP_CB}$"))
async def stop_cb(client, q: CallbackQuery):
    if not _is_private_admin_user(q.from_user):
        await q.answer("Unauthorized.", show_alert=True)
        return
    if _active_job is None:
        await q.answer("No job running.", show_alert=True)
        return
    _active_job._cancel_kind = "stop"
    _active_job.cancel.set()
    await q.answer("Stopping...")
    try:
        await q.message.edit_reply_markup(None)
    except Exception:
        pass


@Client.on_callback_query(filters.regex(rf"^{CANCEL_CB}$"))
async def cancel_cb(client, q: CallbackQuery):
    if not _is_private_admin_user(q.from_user):
        await q.answer("Unauthorized.", show_alert=True)
        return
    if _active_job is None:
        await q.answer("No job running.", show_alert=True)
        return
    _active_job._cancel_kind = "cancel"
    _active_job.cancel.set()
    await q.answer("Cancelling...")
    try:
        await q.message.edit_reply_markup(None)
    except Exception:
        pass


@Client.on_callback_query(filters.regex(rf"^{CLOSE_CB}$"))
async def close_cb(client, q: CallbackQuery):
    try:
        await q.message.delete()
    except Exception:
        pass
    await q.answer()


@Client.on_callback_query(filters.regex(rf"^{RESTART_CB}:"))
async def restart_cb(client, q: CallbackQuery):
    if not _is_private_admin_user(q.from_user):
        await q.answer("Unauthorized.", show_alert=True)
        return
    parts = q.data.split(":", 2)
    chat_id = int(parts[1])
    mode = parts[2] if len(parts) > 2 else "top_to_bottom"
    doc = await forward_db.get_index_job(chat_id, mode)
    if not doc:
        await q.answer("No record.", show_alert=True)
        return
    end_id = int(doc["end_id"])
    await q.answer("Restarting...")
    try:
        await client.get_messages(chat_id, end_id)
    except Exception as e:
        await q.message.reply_text(f"Cannot read: `{e}`. Make me admin.")
        return
    if temp.INDEXING:
        await q.message.reply_text("Another job is running.")
        return
    temp.INDEXING = True
    job = IndexJob(chat_id, 1, end_id, mode)
    status_msg = await q.message.reply_text(_format(job, "Restarting"), reply_markup=_active_markup())
    asyncio.create_task(_run_job(client, job, status_msg))


@Client.on_callback_query(filters.regex(rf"^{CONTINUE_CB}:"))
async def continue_cb(client, q: CallbackQuery):
    if not _is_private_admin_user(q.from_user):
        await q.answer("Unauthorized.", show_alert=True)
        return
    parts = q.data.split(":", 2)
    chat_id = int(parts[1])
    mode = parts[2] if len(parts) > 2 else "top_to_bottom"
    doc = await forward_db.get_index_job(chat_id, mode)
    if not doc:
        await q.answer("No record.", show_alert=True)
        return
    end_id = int(doc["end_id"])
    current = int(doc.get("current_id") or 0)
    start = min(end_id, current + 1)
    if start > end_id:
        await q.answer("Already at the end.", show_alert=True)
        return
    await q.answer("Continuing...")
    if temp.INDEXING:
        await q.message.reply_text("Another job is running.")
        return
    temp.INDEXING = True
    job = IndexJob(chat_id, start, end_id, mode)
    status_msg = await q.message.reply_text(_format(job, "Continuing"), reply_markup=_active_markup())
    asyncio.create_task(_run_job(client, job, status_msg))


@Client.on_callback_query(filters.regex(rf"^{DELETE_CB}:"))
async def delete_cb(client, q: CallbackQuery):
    if not _is_private_admin_user(q.from_user):
        await q.answer("Unauthorized.", show_alert=True)
        return
    parts = q.data.split(":", 2)
    chat_id = int(parts[1])
    mode = parts[2] if len(parts) > 2 else "top_to_bottom"
    await forward_db.delete_index_job(chat_id, mode)
    await q.answer("Status deleted.")
    try:
        await q.message.delete()
    except Exception:
        pass
