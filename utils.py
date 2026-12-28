# utils.py
import logging
import re
import asyncio
from datetime import datetime
from typing import Optional

import pytz
import aiohttp
from pyrogram import enums
from pyrogram.errors import UserNotParticipant, FloodWait
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from shortzy import Shortzy

from info import (
    LONG_IMDB_DESCRIPTION, ADMINS, IS_PREMIUM, TIME_ZONE, VERIFY_EXPIRE,
    TMDB_API_KEY, UPDATES_SEND_CHANNELS, FILMS_LINK
)
from database.users_chats_db import db
from Script import script
from series.series_parser import parse_series_info, parse_series_title

logger = logging.getLogger(__name__)

RESTART_FILE = "restart.json"

LINK_RE = re.compile(
    r"^(?:https?://)?(?:t\.me|telegram\.me|telegram\.dog)/(?:c/)?([A-Za-z0-9_]+)/(\d+)/?$"
)

MEDIA_ATTRS = (
    enums.MessageMediaType.VIDEO,
    enums.MessageMediaType.DOCUMENT,
    enums.MessageMediaType.AUDIO,
)


class Temp:
    START_TIME = 0
    BANNED_USERS = []
    BANNED_CHATS = []
    ME = None
    CANCEL = False
    U_NAME = None
    B_NAME = None
    SETTINGS = {}
    VERIFICATIONS = {}
    FILES = {}
    USERS_CANCEL = False
    GROUPS_CANCEL = False
    BOT = None
    PREMIUM = {}
    SEARCH_RESULT = {}
    PENDING_MESSAGE = {}
    PENDING_POST = {}
    # indexing
    BOT_NAME = "FileIndexBot"
    BOT_USERNAME = ""
    OWNER = 0
    ADMINS = []
    CHANNELS = []
    CURRENT = 0
    INDEXING = False


temp = Temp()


def get_size(size_bytes) -> str:
    size = float(max(0, int(size_bytes or 0)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0 or unit == "TB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.2f} {unit}"
        size /= 1024.0
    return "0 B"


def fmt_time(seconds: float) -> str:
    sec = max(0, int(seconds))
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if days: parts.append(f"{days}d")
    if hours: parts.append(f"{hours}h")
    if minutes: parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def get_media(message):
    if not message or getattr(message, "empty", False) or not getattr(message, "media", None):
        return None
    if message.media not in MEDIA_ATTRS:
        return None
    media = getattr(message, message.media.value, None)
    if not media:
        return None
    media.file_type = message.media.value
    media.caption = getattr(message, "caption", None)
    return media


def should_index(media) -> bool:
    if not media or not getattr(media, "file_id", None):
        return False
    import config
    size_bytes = int(getattr(media, "file_size", 0) or 0)
    min_bytes = max(0, int(config.MIN_FILE_SIZE_MB)) * 1024 * 1024
    if min_bytes and size_bytes < min_bytes:
        return False
    raw_name = str(getattr(media, "file_name", "") or "").strip().lower()
    if raw_name and "." in raw_name:
        ext = raw_name.rsplit(".", 1)[-1]
        if ext in config.BLOCKED_EXTENSIONS:
            return False
        if config.ALLOWED_EXTENSIONS and ext not in config.ALLOWED_EXTENSIONS:
            return False
    return True


def list_to_str(k):
    if not k:
        return "N/A"
    elif len(k) == 1:
        return str(k[0])
    else:
        return ", ".join(str(i) for i in k)


def humanbytes(size):
    if not size:
        return ""
    power = 2**10
    n = 0
    Dic_powerN = {0: ' ', 1: 'Ki', 2: 'Mi', 3: 'Gi', 4: 'Ti'}
    while size > power:
        size /= power
        n += 1
    return str(round(size, 2)) + " " + Dic_powerN[n] + 'B'


def get_readable_time(seconds):
    periods = [('d', 86400), ('h', 3600), ('m', 60), ('s', 1)]
    result = ''
    for period_name, period_seconds in periods:
        if seconds >= period_seconds:
            period_value, seconds = divmod(seconds, period_seconds)
            result += f'{int(period_value)}{period_name}'
    return result


def get_wish():
    time = datetime.now(pytz.timezone(TIME_ZONE))
    now = time.strftime("%H")
    if now < "12":
        status = "ɢᴏᴏᴅ ᴍᴏʀɴɪɴɢ 🌞"
    elif now < "18":
        status = "ɢᴏᴏᴅ ᴀꜰᴛᴇʀɴᴏᴏɴ 🌗"
    else:
        status = "ɢᴏᴏᴅ ɴɪɢʜᴛ 🌘"
    return status


async def get_seconds(time_string):
    def extract_value_and_unit(ts):
        value = ""
        unit = ""
        index = 0
        while index < len(ts) and ts[index].isdigit():
            value += ts[index]
            index += 1
        unit = ts[index:]
        if value:
            value = int(value)
        return value, unit
    value, unit = extract_value_and_unit(time_string)
    if unit == 's':
        return value
    elif unit == 'min':
        return value * 60
    elif unit == 'hour':
        return value * 3600
    elif unit == 'day':
        return value * 86400
    elif unit == 'month':
        return value * 86400 * 30
    elif unit == 'year':
        return value * 86400 * 365
    else:
        return 0


async def is_check_admin(bot, chat_id, user_id):
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in [enums.ChatMemberStatus.ADMINISTRATOR, enums.ChatMemberStatus.OWNER]
    except:
        return False


async def is_subscribed(bot, query):
    btn = []
    if await is_premium(query.from_user.id, bot):
        return btn
    f_channels = await db.get_force_sub_channels()

    for chat_id in f_channels:
        try:
            chat = await bot.get_chat(int(chat_id))
            await bot.get_chat_member(int(chat_id), query.from_user.id)
        except UserNotParticipant:
            if chat.username:
                invite_link = f"https://t.me/{chat.username}"
            else:
                try:
                    invite_link = (await bot.create_chat_invite_link(int(chat_id))).invite_link
                except:
                    invite_link = f"https://t.me/c/{str(chat_id)[4:]}"
            btn.append([InlineKeyboardButton(f'📢 Join : {chat.title}', url=invite_link)])
        except Exception as e:
            logger.error(f"Force sub error for {chat_id}: {e}")
            continue

    r_channels = await db.get_request_force_sub_channels()

    for chat_id in r_channels:
        if not await db.find_join_req(query.from_user.id):
            try:
                chat = await bot.get_chat(int(chat_id))
                await bot.get_chat_member(int(chat_id), query.from_user.id)
            except UserNotParticipant:
                try:
                    url = await bot.create_chat_invite_link(int(chat_id), creates_join_request=True)
                    invite_link = url.invite_link
                except:
                    if chat.username:
                        invite_link = f"https://t.me/{chat.username}"
                    else:
                        invite_link = f"https://t.me/c/{str(chat_id)[4:]}"
                btn.append([InlineKeyboardButton(f'📢 Request : {chat.title}', url=invite_link)])
            except Exception as e:
                logger.error(f"Request force sub error for {chat_id}: {e}")
                continue
    return btn


async def get_poster(query, bulk=False, id=False, file=None):
    if not TMDB_API_KEY:
        return None
    TMDB_BASE = "https://api.themoviedb.org/3"
    year = None
    title = query

    if not id:
        query = query.strip()
        year_match = re.findall(r"[1-2]\d{3}$", query)
        if year_match:
            year = year_match[0]
            title = query.replace(year, "").strip()
        elif file:
            file_year = re.findall(r"[1-2]\d{3}", file)
            if file_year:
                year = file_year[0]

        url = f"{TMDB_BASE}/search/multi"
        params = {"api_key": TMDB_API_KEY, "query": title}
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params) as response:
                    if response.status == 200:
                        data = await response.json()
                    else:
                        return None
        except Exception:
            return None

        results = [r for r in data.get("results", []) if r.get("media_type") in ["movie", "tv"]]
        if not results:
            return None
        if year:
            filtered = []
            for r in results:
                release = r.get("release_date") or r.get("first_air_date")
                if release and release.startswith(str(year)):
                    filtered.append(r)
            if filtered:
                results = filtered
        if bulk:
            _bulk = []
            for r in results[:10]:
                _title = r.get("title") or r.get("name")
                release = r.get("release_date") or r.get("first_air_date")
                _year = release[:4] if release else None
                if _title:
                    _bulk.append({"title": _title, "id": r["id"], "year": _year})
            return _bulk
        data = results[0]
        tmdb_id = data["id"]
        media_type = data["media_type"]
    else:
        tmdb_id = query
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{TMDB_BASE}/movie/{tmdb_id}", params={"api_key": TMDB_API_KEY}) as response:
                    if response.status == 200:
                        media_type = "movie"
                        data = await response.json()
                    else:
                        async with session.get(f"{TMDB_BASE}/tv/{tmdb_id}", params={"api_key": TMDB_API_KEY}) as response2:
                            if response2.status == 200:
                                media_type = "tv"
                                data = await response2.json()
                            else:
                                return None
        except Exception:
            return None

    if not id:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{TMDB_BASE}/{media_type}/{tmdb_id}", params={"api_key": TMDB_API_KEY}) as response:
                    if response.status == 200:
                        data = await response.json()
                    else:
                        return None
        except Exception:
            return None

    title = data.get("title") or data.get("name")
    poster = f"https://image.tmdb.org/t/p/original{data['poster_path']}" if data.get("poster_path") else None
    release_date = data.get("release_date") or data.get("first_air_date")
    genres = list_to_str([g["name"] for g in data.get("genres", [])])
    runtime = data.get("runtime") if media_type == "movie" else list_to_str(data.get("episode_run_time"))
    plot = data.get("overview") if LONG_IMDB_DESCRIPTION else str(data.get("overview"))[:200]
    rating = data.get("vote_average")
    votes = data.get("vote_count")
    languages = list_to_str([l["english_name"] for l in data.get("spoken_languages", [])])
    countries = list_to_str([c["name"] for c in data.get("production_countries", [])])

    return {
        "title": title, "tmdb_id": tmdb_id, "kind": media_type,
        "languages": languages, "countries": countries,
        "release_date": release_date, "year": release_date[:4] if release_date else None,
        "genres": genres, "runtime": runtime, "rating": rating, "votes": votes,
        "poster": poster, "plot": plot,
        "url": f"https://www.themoviedb.org/{media_type}/{tmdb_id}"
    }


def extract_language_from_title(title, filename=None):
    languages = {
        'tamil': ['tamil', 'tam'], 'hindi': ['hindi', 'hin'], 'english': ['english', 'eng'],
        'telugu': ['telugu', 'tel'], 'malayalam': ['malayalam', 'mal'],
        'kannada': ['kannada', 'kan'], 'punjabi': ['punjabi', 'pun'],
        'bengali': ['bengali', 'ben'], 'marathi': ['marathi', 'mar'],
        'gujarati': ['gujarati', 'guj'], 'urdu': ['urdu', 'urd'],
        'spanish': ['spanish', 'spa'], 'french': ['french', 'fre'],
        'japanese': ['japanese', 'jap'], 'korean': ['korean', 'kor'],
        'chinese': ['chinese', 'chi'], 'russian': ['russian', 'rus'],
        'german': ['german', 'ger'], 'italian': ['italian', 'ita'],
        'portuguese': ['portuguese', 'por'], 'arabic': ['arabic', 'ara'],
        'dutch': ['dutch', 'dut'], 'turkish': ['turkish', 'tur'],
        'indonesian': ['indonesian', 'ind'], 'vietnamese': ['vietnamese', 'vie'],
        'thai': ['thai', 'tha'], 'persian': ['persian', 'per'],
        'polish': ['polish', 'pol'], 'swedish': ['swedish', 'swe'],
        'norwegian': ['norwegian', 'nor'], 'danish': ['danish', 'dan'],
        'finnish': ['finnish', 'fin'], 'greek': ['greek', 'gre'],
        'hebrew': ['hebrew', 'heb'], 'hungarian': ['hungarian', 'hun'],
        'czech': ['czech', 'cze'], 'romanian': ['romanian', 'rom'],
        'bulgarian': ['bulgarian', 'bul'], 'serbian': ['serbian', 'srp'],
        'croatian': ['croatian', 'cro'],
    }
    search_text = f"{title} {filename or ''}".lower()
    for language, variants in languages.items():
        for variant in variants:
            if re.search(rf'\b{re.escape(variant)}\b', search_text):
                return language.capitalize()
    return "Original Audio"


async def send_update(title, year, filename=None):
    from database.ia_filterdb import updates_collection
    if not UPDATES_SEND_CHANNELS:
        return
    search_year = year if year else ""
    tmdb_data = await get_poster(f"{title} {search_year}".strip())
    if tmdb_data:
        exact_title = tmdb_data.get('title', title)
        exact_year = tmdb_data.get('year', year)
        genre = tmdb_data.get('genres', 'N/A')
        rating = tmdb_data.get('rating', 'N/A')
        language = extract_language_from_title(title, filename)
    else:
        exact_title = title
        exact_year = year
        genre = 'N/A'
        rating = 'N/A'
        language = extract_language_from_title(title, filename)

    if exact_year is None or exact_year == 0:
        existing = await updates_collection.find_one({"title": exact_title.lower().strip()})
    else:
        existing = await updates_collection.find_one({"title": exact_title.lower().strip(), "year": exact_year})
    if existing:
        return

    is_series = False
    season = None
    if filename:
        series_info = parse_series_info(filename)
        if series_info and series_info.get('season') is not None:
            is_series = True
            season = series_info.get('season')

    if is_series and season:
        await send_series_notification(exact_title, exact_year, season, genre, rating, language)
    else:
        await send_movie_notification(exact_title, exact_year, genre, rating, language)

    try:
        data = {"title": exact_title.lower().strip(), "notified_at": datetime.now()}
        if exact_year:
            data["year"] = exact_year
        await updates_collection.insert_one(data)
    except Exception:
        pass


async def send_movie_notification(title, year, genre, rating, language):
    from pyrogram import enums as pgenums
    rating_text = f"{rating}/10" if rating != 'N/A' else 'N/A'
    genre_text = ", ".join([f"#{g.replace(' ', '')}" for g in genre.split(', ')]) if genre != 'N/A' else "#N/A"
    language_hashtag = f"#{language.replace(' ', '')}" if language != "Original Audio" else "#OriginalAudio"
    title_display = f"{title} {year}" if year else title
    caption = f"""<b><blockquote>➪ Title : <code>{title_display}</code></blockquote> 
═════════════════════ 
🍿 Type : #MOVIE
🔊 Audio : {language_hashtag}
📽 Genre: {genre_text}
⭐️ Rating: {rating_text}
═════════════════════</b>"""
    btn = [[InlineKeyboardButton('✅ GET HERE ✅', url=FILMS_LINK)]]
    sticker_id = "CAACAgUAAxkBAAERlzVqYq3Au_ImgjCK5uFKtL-Sp6Q-BgACARIAAqifuVdQTPegpcP5Lz0E"
    for channel_id in UPDATES_SEND_CHANNELS:
        try:
            await temp.BOT.send_message(
                chat_id=channel_id, text=caption, reply_markup=InlineKeyboardMarkup(btn),
                parse_mode=pgenums.ParseMode.HTML, disable_web_page_preview=True
            )
            await temp.BOT.send_sticker(chat_id=channel_id, sticker=sticker_id)
        except Exception as e:
            logger.error(f"❌ Failed to send update to {channel_id}: {e}")


async def send_series_notification(title, year, season, genre, rating, language):
    from pyrogram import enums as pgenums
    rating_text = f"{rating}/10" if rating != 'N/A' else 'N/A'
    genre_text = ", ".join([f"#{g.replace(' ', '')}" for g in genre.split(', ')]) if genre != 'N/A' else "#N/A"
    language_hashtag = f"#{language.replace(' ', '')}" if language != "Original Audio" else "#OriginalAudio"
    season_display = f"S{season:02d}" if season else ""
    title_display = f"{title} {season_display}".strip()
    caption = f"""<b><blockquote>➪ Title : <code>{title_display}</code></blockquote> 
═════════════════════ 
🍿 Type : #SERIES
🔊 Audio : {language_hashtag}
📽 Genre: {genre_text}
⭐️ Rating: {rating_text}
═════════════════════</b>"""
    btn = [[InlineKeyboardButton('✅ GET HERE ✅', url=FILMS_LINK)]]
    sticker_id = "CAACAgUAAxkBAAERlzVqYq3Au_ImgjCK5uFKtL-Sp6Q-BgACARIAAqifuVdQTPegpcP5Lz0E"
    for channel_id in UPDATES_SEND_CHANNELS:
        try:
            await temp.BOT.send_message(
                chat_id=channel_id, text=caption, reply_markup=InlineKeyboardMarkup(btn),
                parse_mode=pgenums.ParseMode.HTML, disable_web_page_preview=True
            )
            await temp.BOT.send_sticker(chat_id=channel_id, sticker=sticker_id)
        except Exception as e:
            logger.error(f"❌ Failed to send update to {channel_id}: {e}")


async def get_verify_status(user_id):
    verify = temp.VERIFICATIONS.get(user_id)
    if not verify:
        verify = await db.get_verify_status(user_id)
        temp.VERIFICATIONS[user_id] = verify
    return verify


async def update_verify_status(user_id, verify_token="", is_verified=False, link="", expire_time=0):
    current = await get_verify_status(user_id)
    current['verify_token'] = verify_token
    current['is_verified'] = is_verified
    current['link'] = link
    current['expire_time'] = expire_time
    temp.VERIFICATIONS[user_id] = current
    await db.update_verify_status(user_id, current)


async def is_premium(user_id, bot):
    if not IS_PREMIUM:
        return True
    if user_id in ADMINS:
        return True
    mp = await db.get_plan(user_id)
    if mp['premium']:
        if mp['expire'] < datetime.now():
            await bot.send_message(user_id, f"Your premium {mp['plan']} plan is expired in {mp['expire'].strftime('%Y.%m.%d %H:%M:%S')}, use /plan to activate new plan again")
            mp['expire'] = ''
            mp['plan'] = ''
            mp['premium'] = False
            await db.update_plan(user_id, mp)
            return False
        return True
    else:
        return False


async def check_premium(bot):
    while True:
        async for p in await db.get_premium_users():
            mp = p['status']
            if mp.get('premium') and mp.get('expire') and mp['expire'] < datetime.now():
                try:
                    await bot.send_message(p['id'], f"Your premium {mp['plan']} plan is expired in {mp['expire'].strftime('%Y.%m.%d %H:%M:%S')}, use /plan to activate new plan again")
                except Exception:
                    pass
                mp['expire'] = ''
                mp['plan'] = ''
                mp['premium'] = False
                await db.update_plan(p['id'], mp)
        await asyncio.sleep(1200)


async def broadcast_messages(user_id, message, pin):
    try:
        m = await message.copy(chat_id=user_id)
        if pin:
            await m.pin(both_sides=True)
        return "Success"
    except FloodWait as e:
        await asyncio.sleep(e.value)
        return await broadcast_messages(user_id, message, pin)
    except Exception:
        await db.delete_user(int(user_id))
        return "Error"


async def groups_broadcast_messages(chat_id, message, pin):
    try:
        k = await message.copy(chat_id=chat_id)
        if pin:
            try:
                await k.pin()
            except:
                pass
        return "Success"
    except FloodWait as e:
        await asyncio.sleep(e.value)
        return await groups_broadcast_messages(chat_id, message, pin)
    except Exception:
        await db.delete_chat(chat_id)
        return "Error"


async def get_settings():
    if not temp.SETTINGS:
        settings = await db.get_settings()
        temp.SETTINGS = settings
    return temp.SETTINGS


async def save_settings(key, value):
    current = await get_settings()
    current.update({key: value})
    temp.SETTINGS = current
    await db.update_settings(current)


async def get_shortlink(url, api, link):
    shortzy = Shortzy(api_key=api, base_site=url)
    link = await shortzy.convert(link)
    return link


async def auto_delete_message(message, delay=300):
    async def _delete():
        await asyncio.sleep(delay)
        try:
            await message.delete()
        except:
            pass
    asyncio.create_task(_delete())
