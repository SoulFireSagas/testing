# plugins/pm_filter.py
import asyncio
import html
import logging
import math
import time
from time import time as time_now

from pyrogram import Client, enums, filters
from pyrogram.errors import MessageNotModified
from pyrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

import config
from info import LANGUAGES, QUALITY, MAX_BTN, DELETE_TIME, LOG_CHANNEL, FILMS_LINK, SUPPORT_GROUP
from utils import get_size, temp
from database.users_chats_db import db
from database.ia_filterdb import get_all_search_results

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
ALL_FILES = {}        # key -> full result list
FILTERED_FILES = {}   # key -> currently filtered list
BUTTONS = {}          # key -> display query
SELECT = {}           # key -> {"type": "lang"|"qual"|None, "value": str|None}
SEARCH_TIME = {}      # key -> float seconds
OWNER = {}            # key -> user id that owns this search
EXPIRY = {}           # key -> expiry timestamp (for cleanup)

STATE_TTL = 3600      # seconds a search stays in memory

MAX_BTN = int(MAX_BTN)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _cleanup_expired():
    now = time.time()
    for k in list(EXPIRY.keys()):
        if EXPIRY[k] < now:
            for d in (ALL_FILES, FILTERED_FILES, BUTTONS, SELECT, SEARCH_TIME, OWNER, EXPIRY):
                d.pop(k, None)


def _touch(key):
    EXPIRY[key] = time.time() + STATE_TTL


def _is_bad_message(message):
    if message.forward_date or message.forward_from or message.forward_from_chat:
        return True
    if message.entities:
        for entity in message.entities:
            if entity.type in (
                enums.MessageEntityType.URL,
                enums.MessageEntityType.TEXT_LINK,
                enums.MessageEntityType.MENTION,
            ):
                return True
    text = message.text or ""
    # emoji quick check
    for ch in text:
        if ord(ch) > 0x1F000:
            return True
    return False


def _parse_query(query: str) -> dict:
    original = query
    year = None
    language = None
    quality = None
    main_title = query

    import re
    year_match = re.search(r'\b(19|20)\d{2}\b', main_title)
    if year_match:
        year = year_match.group()
        main_title = main_title.replace(year, "").strip()
    for q in QUALITY:
        if q.lower() in main_title.lower():
            quality = q.lower()
            main_title = re.sub(re.escape(q), '', main_title, flags=re.IGNORECASE).strip()
            break
    for lang in LANGUAGES:
        if lang.lower() in main_title.lower():
            language = lang.lower()
            main_title = re.sub(re.escape(lang), '', main_title, flags=re.IGNORECASE).strip()
            break
    main_title = re.sub(r'\s+', ' ', main_title).strip()
    display_parts = [main_title] if main_title else []
    if year:
        display_parts.append(f"({year})")
    if language:
        display_parts.append(f"[{language.title()}]")
    if quality:
        display_parts.append(quality.upper())
    display_search = " ".join(display_parts) if display_parts else original
    return {
        "title": main_title,
        "year": year,
        "language": language,
        "quality": quality,
        "original": original,
        "display": display_search,
    }


def _file_matches(file_doc: dict, value: str, kind: str) -> bool:
    fname = (file_doc.get("file_name") or "").lower()
    if kind == "lang":
        return value.lower() in fname
    return value.lower() in fname


def _available(files, kind: str) -> list[tuple[str, int]]:
    """Return [(value, count)] for values present in files."""
    pool = LANGUAGES if kind == "lang" else QUALITY
    counts = {}
    for doc in files:
        fname = (doc.get("file_name") or "").lower()
        for v in pool:
            if v.lower() in fname:
                counts[v.lower()] = counts.get(v.lower(), 0) + 1
    return sorted(counts.items(), key=lambda x: (-x[1], x[0]))


def _apply_filter(key: str) -> None:
    base = ALL_FILES.get(key, [])
    sel = SELECT.get(key) or {"type": None, "value": None}
    if not sel.get("type"):
        FILTERED_FILES[key] = list(base)
        return
    FILTERED_FILES[key] = [d for d in base if _file_matches(d, sel["value"], sel["type"])]


def _header(key: str, total_all: int, total_now: int) -> str:
    query = html.escape(BUTTONS.get(key, ""))
    sel = SELECT.get(key) or {}
    if sel.get("type"):
        return (
            f"<b>Search:</b> <code>{query}</code>\n"
            f"<b>Filter:</b> {sel['type'].title()} = <code>{html.escape(str(sel['value']))}</code>\n"
            f"<b>Total:</b> <code>{total_now}</code> / <code>{total_all}</code>"
        )
    return f"<b>Search:</b> <code>{query}</code>\n<b>Total:</b> <code>{total_all}</code>"


def _build_markup(key: str, files: list, total_all: int, offset: int, uid: int):
    rows = []
    page = files[offset:offset + MAX_BTN]

    # Row 1: filter buttons
    sel = SELECT.get(key) or {"type": None, "value": None}
    lang_label = f"🌐 {sel['value'].title()}" if sel.get("type") == "lang" else "🌐 Languages"
    qual_label = f"🎥 {sel['value'].upper()}" if sel.get("type") == "qual" else "🎥 Quality"
    rows.append([
        InlineKeyboardButton(lang_label, callback_data=f"languages|{uid}|{key}|{offset}"),
        InlineKeyboardButton(qual_label, callback_data=f"quality|{uid}|{key}|{offset}"),
    ])

    # Rows 2+: results
    for idx, doc in enumerate(page, start=offset + 1):
        name = (doc.get("file_name") or "File")[:48]
        size = get_size(doc.get("file_size") or 0)
        rows.append([InlineKeyboardButton(
            f"{idx}. {name} [{size}]",
            callback_data=f"getfile|{uid}|{key}|{idx - 1}"
        )])

    # Last row: pagination (and Back to Home if filtered)
    nav = []
    if sel.get("type"):
        nav.append(InlineKeyboardButton("🏠 Back to Home", callback_data=f"home|{uid}|{key}"))
    if offset > 0:
        nav.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"next|{uid}|{key}|{max(0, offset - MAX_BTN)}"))
    total_pages = max(1, math.ceil(max(len(files), 1) / MAX_BTN))
    current_page = (offset // MAX_BTN) + 1
    nav.append(InlineKeyboardButton(f"{current_page}/{total_pages}", callback_data="p"))
    if offset + MAX_BTN < len(files):
        nav.append(InlineKeyboardButton("Next ➡️", callback_data=f"next|{uid}|{key}|{offset + MAX_BTN}"))
    if nav:
        rows.append(nav)

    rows.append([InlineKeyboardButton("❌ Close", callback_data="c")])
    return InlineKeyboardMarkup(rows)


# ---------------------------------------------------------------------------
# Callback handlers (exported via handle_pm_callback)
# ---------------------------------------------------------------------------
async def _render(client, query: CallbackQuery, key: str, offset: int):
    files = FILTERED_FILES.get(key, [])
    total_all = len(ALL_FILES.get(key, []))
    if not files:
        await query.answer("No results.", show_alert=True)
        return
    offset = max(0, min(offset, max(0, len(files) - 1)))
    text = _header(key, total_all, len(files))
    markup = _build_markup(key, files, total_all, offset, OWNER.get(key, query.from_user.id))
    try:
        await query.message.edit_text(text, reply_markup=markup, parse_mode=enums.ParseMode.HTML, disable_web_page_preview=True)
        await query.answer()
    except MessageNotModified:
        await query.answer()
    except Exception as e:
        logger.warning(f"render failed: {e}")
        await query.answer("Failed to render.", show_alert=True)


async def _handle_next(client, query: CallbackQuery, parts: list):
    _, uid, key, off = parts[0], int(parts[1]), parts[2], int(parts[3])
    if query.from_user.id != uid:
        return await query.answer("🔒 Not your search.", show_alert=True)
    await _render(client, query, key, off)


async def _handle_home(client, query: CallbackQuery, parts: list):
    _, uid, key = parts[0], int(parts[1]), parts[2]
    if query.from_user.id != uid:
        return await query.answer("🔒 Not your search.", show_alert=True)
    SELECT[key] = {"type": None, "value": None}
    FILTERED_FILES[key] = list(ALL_FILES.get(key, []))
    await _render(client, query, key, 0)


async def _handle_languages(client, query: CallbackQuery, parts: list):
    _, uid, key, off = parts[0], int(parts[1]), parts[2], int(parts[3])
    if query.from_user.id != uid:
        return await query.answer("🔒 Not your search.", show_alert=True)
    base = ALL_FILES.get(key, [])
    counts = _available(base, "lang")
    sel = SELECT.get(key) or {"type": None, "value": None}
    rows = []
    any_label = "• Any Language •" if sel.get("type") != "lang" else "Any Language"
    rows.append([InlineKeyboardButton(any_label, callback_data=f"pick_lang|{uid}|{key}|any")])
    for i in range(0, len(counts), 2):
        row = []
        for v, c in counts[i:i + 2]:
            label = f"{v.title()} ({c})"
            if sel.get("type") == "lang" and sel.get("value") == v:
                label = f"• {label} •"
            row.append(InlineKeyboardButton(label, callback_data=f"pick_lang|{uid}|{key}|{v}"))
        rows.append(row)
    rows.append([InlineKeyboardButton("🏠 Back to Home", callback_data=f"home|{uid}|{key}")])
    try:
        await query.message.edit_text(
            f"<b>🌐 Select Language</b>\nSearch: <code>{html.escape(BUTTONS.get(key, ''))}</code>",
            reply_markup=InlineKeyboardMarkup(rows),
            parse_mode=enums.ParseMode.HTML,
        )
        await query.answer()
    except Exception:
        await query.answer()


async def _handle_quality(client, query: CallbackQuery, parts: list):
    _, uid, key, off = parts[0], int(parts[1]), parts[2], int(parts[3])
    if query.from_user.id != uid:
        return await query.answer("🔒 Not your search.", show_alert=True)
    base = ALL_FILES.get(key, [])
    counts = _available(base, "qual")
    sel = SELECT.get(key) or {"type": None, "value": None}
    rows = []
    any_label = "• Any Quality •" if sel.get("type") != "qual" else "Any Quality"
    rows.append([InlineKeyboardButton(any_label, callback_data=f"pick_qual|{uid}|{key}|any")])
    for i in range(0, len(counts), 2):
        row = []
        for v, c in counts[i:i + 2]:
            label = f"{v.upper()} ({c})"
            if sel.get("type") == "qual" and sel.get("value") == v:
                label = f"• {label} •"
            row.append(InlineKeyboardButton(label, callback_data=f"pick_qual|{uid}|{key}|{v}"))
        rows.append(row)
    rows.append([InlineKeyboardButton("🏠 Back to Home", callback_data=f"home|{uid}|{key}")])
    try:
        await query.message.edit_text(
            f"<b>🎥 Select Quality</b>\nSearch: <code>{html.escape(BUTTONS.get(key, ''))}</code>",
            reply_markup=InlineKeyboardMarkup(rows),
            parse_mode=enums.ParseMode.HTML,
        )
        await query.answer()
    except Exception:
        await query.answer()


async def _handle_pick_lang(client, query: CallbackQuery, parts: list):
    _, uid, key, value = parts[0], int(parts[1]), parts[2], parts[3]
    if query.from_user.id != uid:
        return await query.answer("🔒 Not your search.", show_alert=True)
    SELECT[key] = {"type": None, "value": None} if value == "any" else {"type": "lang", "value": value}
    _apply_filter(key)
    if not FILTERED_FILES.get(key):
        await query.answer(f"No files for {value.title()}.", show_alert=True)
        return
    await _render(client, query, key, 0)


async def _handle_pick_qual(client, query: CallbackQuery, parts: list):
    _, uid, key, value = parts[0], int(parts[1]), parts[2], parts[3]
    if query.from_user.id != uid:
        return await query.answer("🔒 Not your search.", show_alert=True)
    SELECT[key] = {"type": None, "value": None} if value == "any" else {"type": "qual", "value": value}
    _apply_filter(key)
    if not FILTERED_FILES.get(key):
        await query.answer(f"No files for {value.upper()}.", show_alert=True)
        return
    await _render(client, query, key, 0)


async def _handle_getfile(client, query: CallbackQuery, parts: list):
    _, uid, key, idx = parts[0], int(parts[1]), parts[2], int(parts[3])
    if query.from_user.id != uid:
        return await query.answer("🔒 Not your search.", show_alert=True)
    files = FILTERED_FILES.get(key) or ALL_FILES.get(key) or []
    if idx < 0 or idx >= len(files):
        return await query.answer("File no longer available.", show_alert=True)
    doc = files[idx]
    file_id = doc.get("_id")
    if not file_id:
        return await query.answer("Invalid file.", show_alert=True)
    # Deep link to existing /start handler (keeps force-sub / verify / premium / caption flow)
    await query.answer(url=f"https://t.me/{temp.U_NAME}?start=file_{query.message.chat.id}_{file_id}")


# ---------------------------------------------------------------------------
# Master entry point for callback.py
# ---------------------------------------------------------------------------
async def handle_pm_callback(client, query: CallbackQuery) -> bool:
    data = query.data or ""
    if "|" not in data:
        return False
    parts = data.split("|")
    head = parts[0]
    try:
        if head == "next":
            await _handle_next(client, query, parts); return True
        if head == "home":
            await _handle_home(client, query, parts); return True
        if head == "languages":
            await _handle_languages(client, query, parts); return True
        if head == "quality":
            await _handle_quality(client, query, parts); return True
        if head == "pick_lang":
            await _handle_pick_lang(client, query, parts); return True
        if head == "pick_qual":
            await _handle_pick_qual(client, query, parts); return True
        if head == "getfile":
            await _handle_getfile(client, query, parts); return True
    except Exception as e:
        logger.error(f"pm callback {head} failed: {e}")
        try:
            await query.answer("Error.", show_alert=True)
        except Exception:
            pass
        return True
    return False


# ---------------------------------------------------------------------------
# Auto-filter entry (PM + group)
# ---------------------------------------------------------------------------
async def auto_filter(client, message, status_msg, start_time=None):
    _cleanup_expired()
    query = (message.text or "").strip()
    if not query:
        return
    parsed = _parse_query(query)

    started = start_time or time_now()
    files = await get_all_search_results(parsed["title"] or query)

    # year / language / quality pre-filter (same as before, but only for the parsed hints)
    filtered = []
    for doc in files:
        fname = (doc.get("file_name") or "").lower()
        if parsed["year"] and parsed["year"] not in fname:
            continue
        if parsed["language"] and parsed["language"] not in fname:
            continue
        if parsed["quality"] and parsed["quality"] not in fname:
            continue
        filtered.append(doc)
    if filtered:
        files = filtered

    if not files:
        try:
            await client.send_message(
                LOG_CHANNEL,
                f"#No_Result\nRequester: {message.from_user.mention if message.from_user else 'anon'}\n"
                f"User ID: {message.from_user.id if message.from_user else 0}\nContent: {query}"
            )
        except Exception:
            pass
        try:
            await status_msg.edit_text("❌ No results found.")
        except Exception:
            pass
        return

    key = f"{message.chat.id}-{message.id}-{int(time_now() * 1000)}"
    uid = message.from_user.id if message.from_user else 0

    ALL_FILES[key] = files
    FILTERED_FILES[key] = list(files)
    BUTTONS[key] = parsed["display"]
    SELECT[key] = {"type": None, "value": None}
    SEARCH_TIME[key] = round(time_now() - started, 2)
    OWNER[key] = uid
    _touch(key)

    total_all = len(files)
    text = _header(key, total_all, total_all)
    markup = _build_markup(key, files, total_all, 0, uid)
    try:
        sent = await status_msg.edit_text(
            text, reply_markup=markup, parse_mode=enums.ParseMode.HTML, disable_web_page_preview=True
        )
        if DELETE_TIME > 0:
            asyncio.create_task(_auto_delete(sent, DELETE_TIME))
    except MessageNotModified:
        pass
    except Exception as e:
        logger.error(f"auto_filter render failed: {e}")


async def _auto_delete(message, delay: int):
    await asyncio.sleep(delay)
    try:
        await message.delete()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Message handlers
# ---------------------------------------------------------------------------
@Client.on_message(filters.private & filters.text & filters.incoming)
async def pm_search(client, message):
    if message.text.startswith("/"):
        return
    if _is_bad_message(message):
        return
    stg = await db.get_bot_sttgs()
    if not stg.get("PM_SEARCH"):
        return
    s = await message.reply_text(f"<b>🔍 Searching for <code>{html.escape(message.text)}</code>...</b>")
    await auto_filter(client, message, s)


@Client.on_message(filters.group & filters.text & filters.incoming)
async def group_search(client, message):
    chat_id = message.chat.id
    user_id = message.from_user.id if message.from_user else 0
    if not user_id:
        return
    if message.text.startswith("/"):
        return
    stg = await db.get_bot_sttgs()
    grp = await db.get_chat(chat_id) or await db.add_chat(chat_id, message.chat.title)
    if not (stg.get("AUTO_FILTER") and grp.get("auto_filter", True)):
        return
    query = message.text.strip()

    if chat_id == SUPPORT_GROUP:
        files = await get_all_search_results(query)
        if files:
            await message.reply(
                f"<b>{len(files)} results available!</b>",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("GET FILES HERE", url=FILMS_LINK)]])
            )
        return

    if "#request" in query.lower():
        try:
            await client.send_message(LOG_CHANNEL, f"#REQUEST\n👤 {message.from_user.mention}\n💬 {query}")
        except Exception:
            pass
        await message.reply("<b>Request sent to admins!</b>")
        return

    s = await message.reply_text("<b>🔍 Searching...</b>")
    await auto_filter(client, message, s)


__all__ = [
    "ALL_FILES", "FILTERED_FILES", "BUTTONS", "SELECT", "SEARCH_TIME",
    "auto_filter", "handle_pm_callback",
]
