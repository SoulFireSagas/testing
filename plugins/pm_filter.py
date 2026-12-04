import asyncio
import re
import math
import time
import logging
from time import time as time_now
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from pyrogram import Client, filters, enums
from pyrogram.errors import MessageNotModified
from Script import script
from info import TUTORIAL, SHORTLINK_API, SHORTLINK_URL, SECOND_FILES_DATABASE_URL, ADMINS, MAX_BTN, DELETE_TIME, FILMS_LINK, LOG_CHANNEL, SUPPORT_GROUP, SUPPORT_LINK, UPDATES_LINK, LANGUAGES, QUALITY, UPDATE_CHANNEL_URL, TMDB_API_KEY
from utils import get_poster, is_premium, get_size, is_subscribed, is_check_admin, get_wish, get_shortlink, get_readable_time, temp, get_settings, save_settings, auto_delete_message
from database.users_chats_db import db
from database.ia_filterdb import get_search_results, get_all_search_results, delete_files, db_count_documents, second_db_count_documents
from urllib.parse import quote_plus

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

EMOJI_PATTERN = re.compile(
    r"["
    r"\U0001F600-\U0001F64F"
    r"\U0001F300-\U0001F5FF"
    r"\U0001F680-\U0001F6FF"
    r"\U0001F1E0-\U0001F1FF"
    r"\U00002702-\U000027B0"
    r"\U0001F900-\U0001F9FF"
    r"\u200d\u2640-\u2642"
    r"]+", flags=re.UNICODE
)

BUTTONS = {}
CAP = {}
ALL_FILES = {}
FILTERED_FILES = {}
SELECT = {}
QUERY_CACHE = {}
SEARCH_TIME = {}

def parse_search_query(query):
    original = query
    year = None
    language = None
    quality = None
    main_title = query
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
        'title': main_title,
        'year': year,
        'language': language,
        'quality': quality,
        'original': original,
        'display': display_search
    }

def is_bad_message(message):
    if message.forward_date or message.forward_from or message.forward_from_chat:
        return True
    if message.entities:
        for entity in message.entities:
            if entity.type in [enums.MessageEntityType.URL, enums.MessageEntityType.TEXT_LINK, enums.MessageEntityType.MENTION]:
                return True
    text = message.text or ""
    if EMOJI_PATTERN.search(text):
        return True
    return False

def build_file_links(files, chat_id, start_num=1):
    return ''.join([
        f"<b>\n\n{num}. <a href=https://t.me/{temp.U_NAME}?start=file_{chat_id}_{file['_id']}>[📁 {get_size(file['file_size'])}] {file['file_name']}</a></b>"
        for num, file in enumerate(files, start=start_num)
    ])

async def build_pagination_buttons(key, req, offset, total, current_page):
    btn = []
    total_pages = max(1, math.ceil(total / MAX_BTN))
    pagination_row = []
    if offset >= MAX_BTN:
        pagination_row.append(InlineKeyboardButton("🔙 Back", callback_data=f"next|{req}|{key}|{offset - MAX_BTN}"))
    pagination_row.append(InlineKeyboardButton(f"{current_page}/{total_pages}", callback_data="p"))
    if offset + MAX_BTN < total:
        pagination_row.append(InlineKeyboardButton("Next ⏭", callback_data=f"next|{req}|{key}|{offset + MAX_BTN}"))
    if pagination_row:
        btn.append(pagination_row)
    current_lang = SELECT.get(key, {}).get('lang', 'any')
    current_qual = SELECT.get(key, {}).get('qual', 'any')
    lang_text = "🌐 Languages" if current_lang == 'any' else f"✅ {current_lang.title()}"
    qual_text = "🎥 Quality" if current_qual == 'any' else f"✅ {current_qual.title()}"
    btn.append([
        InlineKeyboardButton(lang_text, callback_data=f"languages|{key}|{req}|{offset}"),
        InlineKeyboardButton(qual_text, callback_data=f"quality|{key}|{req}|{offset}")
    ])
    btn.append([InlineKeyboardButton("❌ Close", callback_data="c")])
    return btn

async def handle_pagination(files, offset=0, max_results=MAX_BTN):
    total = len(files)
    start = offset
    end = offset + max_results
    paginated_files = files[start:end]
    next_offset = end if end < total else 0
    return paginated_files, next_offset, total

def get_available_languages(files):
    available = set()
    for file in files:
        fname = file.get('file_name', '').lower()
        for lang in LANGUAGES:
            if lang.lower() in fname:
                available.add(lang.lower())
    return sorted(available)

def get_available_qualities(files):
    available = set()
    for file in files:
        fname = file.get('file_name', '').lower()
        for qual in QUALITY:
            if qual.lower() in fname:
                available.add(qual.lower())
    return sorted(available)

def apply_filters(files, lang, qual):
    filtered = []
    for file in files:
        fname = file.get('file_name', '').lower()
        lang_ok = lang == 'any' or lang.lower() in fname
        qual_ok = qual == 'any' or qual.lower() in fname
        if lang_ok and qual_ok:
            filtered.append(file)
    return filtered

async def build_result_message(search, files, offset, total, key, req, chat_id, user_mention, time_taken):
    files_link = build_file_links(files, chat_id, offset + 1)
    current_page = (offset // MAX_BTN) + 1
    total_pages = max(1, math.ceil(total / MAX_BTN))
    cap = f"<b><blockquote expandable>👋 ʜᴇʏ {user_mention},\n\n🍿 ʏᴏᴜʀ sᴇᴀʀᴄʜ  ⋟ {search}\n🎯 sʜᴏᴡɴ ɪɴ  ⋟ {time_taken} sᴇᴄᴏɴᴅs</blockquote></b>"
    pagination_row = []
    if offset >= MAX_BTN:
        pagination_row.append(InlineKeyboardButton("🔙 Back", callback_data=f"next|{req}|{key}|{offset - MAX_BTN}"))
    pagination_row.append(InlineKeyboardButton(f"{current_page}/{total_pages}", callback_data="p"))
    if offset + MAX_BTN < total:
        pagination_row.append(InlineKeyboardButton("Next ⏭", callback_data=f"next|{req}|{key}|{offset + MAX_BTN}"))
    btn = [pagination_row] if pagination_row else []
    current_lang = SELECT.get(key, {}).get('lang', 'any')
    current_qual = SELECT.get(key, {}).get('qual', 'any')
    lang_text = "🌐 Languages" if current_lang == 'any' else f"✅ {current_lang.title()}"
    qual_text = "🎥 Quality" if current_qual == 'any' else f"✅ {current_qual.title()}"
    btn.append([
        InlineKeyboardButton(lang_text, callback_data=f"languages|{key}|{req}|{offset}"),
        InlineKeyboardButton(qual_text, callback_data=f"quality|{key}|{req}|{offset}")
    ])
    btn.append([InlineKeyboardButton("❌ Close", callback_data="c")])
    
    return cap + files_link, btn

async def handle_pm_next_page(client: Client, query: CallbackQuery, parts: list):
    if len(parts) < 4:
        return
    req = parts[1]
    key = parts[2]
    offset = int(parts[3])
    if int(req) != query.from_user.id:
        return await query.answer("🔒 Not your search results!", show_alert=True)
    full_files = FILTERED_FILES.get(key, [])
    if not full_files:
        return await query.answer("⚠️ No more results! Please send new search.", show_alert=True)
    paginated_files, next_offset, total = await handle_pagination(full_files, offset)
    if not paginated_files:
        return await query.answer("❌ No more files on this page!", show_alert=True)
    search = BUTTONS.get(key, "Unknown")
    time_taken = SEARCH_TIME.get(key, 0)
    user_mention = query.from_user.mention
    content, btn = await build_result_message(
        search, paginated_files, offset, total, key, req, query.message.chat.id, 
        user_mention, time_taken
    )
    try:
        await query.message.edit(content, reply_markup=InlineKeyboardMarkup(btn), disable_web_page_preview=True, parse_mode=enums.ParseMode.HTML)
        await query.answer()
    except MessageNotModified:
        await query.answer("📄 Already on this page!", show_alert=True)
    except Exception as e:
        logger.error(f"Next page error: {e}")
        await query.answer("❌ Error loading page!", show_alert=True)

async def handle_pm_languages(client: Client, query: CallbackQuery, parts: list):
    if len(parts) < 4:
        return
    key = parts[1]
    req = parts[2]
    offset = parts[3]
    if int(req) != query.from_user.id:
        return await query.answer("🔒 Not your search results!", show_alert=True)
    current_files = FILTERED_FILES.get(key, [])
    if not current_files:
        current_files = ALL_FILES.get(key, [])
    if not current_files:
        return await query.answer("⚠️ Search expired! Send new request.", show_alert=True)
    available_langs = get_available_languages(current_files)
    current_lang = SELECT.get(key, {}).get('lang', 'any')
    btn = []
    any_text = "🌐 Any Language"
    if current_lang == 'any':
        any_text = "• " + any_text + " •"
    btn.append([InlineKeyboardButton(any_text, callback_data=f"pick_lang|any|{key}|{req}")])
    for i in range(0, len(available_langs) - 1, 2):
        l1 = available_langs[i]
        l2 = available_langs[i+1]
        text1 = l1.title()
        text2 = l2.title()
        if current_lang == l1:
            text1 = "•  " + text1 + " •"
        if current_lang == l2:
            text2 = "•  " + text1 + " •"
        btn.append([
            InlineKeyboardButton(text1, callback_data=f"pick_lang|{l1}|{key}|{req}"),
            InlineKeyboardButton(text2, callback_data=f"pick_lang|{l2}|{key}|{req}")
        ])
    if len(available_langs) % 2 != 0:
        last = available_langs[-1]
        text = last.title()
        if current_lang == last:
            text = "•  " + text + " •"
        btn.append([InlineKeyboardButton(text, callback_data=f"pick_lang|{last}|{key}|{req}")])
    btn.append([InlineKeyboardButton("🔙 Back To Resuts", callback_data=f"next|{req}|{key}|{offset}")])
    await query.message.edit(f"<b>🌐 Select Language for: {BUTTONS.get(key, 'Unknown')}</b>", reply_markup=InlineKeyboardMarkup(btn))
    await query.answer()

async def handle_pm_lang_search(client: Client, query: CallbackQuery, parts: list):
    if len(parts) < 4:
        return
    lang = parts[1]
    key = parts[2]
    req = parts[3]
    if int(req) != query.from_user.id:
        return await query.answer("🔒 Not your search results!", show_alert=True)
    all_files = ALL_FILES.get(key, [])
    if not all_files:
        return await query.answer("⚠️ Search expired! Send new request.", show_alert=True)
    if key not in SELECT:
        SELECT[key] = {'lang': 'any', 'qual': 'any'}
    SELECT[key]['lang'] = lang
    current_qual = SELECT[key].get('qual', 'any')
    if lang == 'any':
        filtered = apply_filters(all_files, 'any', current_qual)
    else:
        filtered = apply_filters(all_files, lang, current_qual)
    if not filtered:
        await query.answer(f"😕 No {lang.title() if lang != 'any' else ''}language files found!", show_alert=True)
        return
    FILTERED_FILES[key] = filtered
    paginated_files, next_offset, total = await handle_pagination(filtered, 0)
    search = BUTTONS.get(key, "Unknown")
    time_taken = SEARCH_TIME.get(key, 0)
    user_mention = query.from_user.mention
    content, btn = await build_result_message(
        search, paginated_files, 0, total, key, req, query.message.chat.id,
        user_mention, time_taken
    )
    try:
        await query.message.edit(content, reply_markup=InlineKeyboardMarkup(btn), disable_web_page_preview=True, parse_mode=enums.ParseMode.HTML)
        if lang != 'any':
            await query.answer(f"✅ Showing {lang.title()} language files")
        else:
            await query.answer(f"✅ Showing all languages")
    except MessageNotModified:
        await query.answer("Already on this page!")

async def handle_pm_quality(client: Client, query: CallbackQuery, parts: list):
    if len(parts) < 4:
        return
    key = parts[1]
    req = parts[2]
    offset = parts[3]
    if int(req) != query.from_user.id:
        return await query.answer("🔒 Not your search results!", show_alert=True)
    current_files = FILTERED_FILES.get(key, [])
    if not current_files:
        current_files = ALL_FILES.get(key, [])
    if not current_files:
        return await query.answer("⚠️ Search expired! Send new request.", show_alert=True)
    available_quals = get_available_qualities(current_files)
    current_qual = SELECT.get(key, {}).get('qual', 'any')
    btn = []
    any_text = "🎞 Any Quality"
    if current_qual == 'any':
        any_text = "• " + any_text + " •"
    btn.append([InlineKeyboardButton(any_text, callback_data=f"pick_qual|any|{key}|{req}")])
    for i in range(0, len(available_quals) - 1, 2):
        q1 = available_quals[i]
        q2 = available_quals[i+1]
        text1 = q1.upper()
        text2 = q2.upper()
        if current_qual == q1:
            text1 = "•  " + text1 + " •"
        if current_qual == q2:
            text2 = "•  " + text1 + " •"
        btn.append([
            InlineKeyboardButton(text1, callback_data=f"pick_qual|{q1}|{key}|{req}"),
            InlineKeyboardButton(text2, callback_data=f"pick_qual|{q2}|{key}|{req}")
        ])
    if len(available_quals) % 2 != 0:
        last = available_quals[-1]
        text = last.upper()
        if current_qual == last:
            text = "•  " + text + " •"
        btn.append([InlineKeyboardButton(text, callback_data=f"pick_qual|{last}|{key}|{req}")])
    btn.append([InlineKeyboardButton("🔙 Back To Resuts", callback_data=f"next|{req}|{key}|{offset}")])
    await query.message.edit(f"<b>🎥 Select Quality for: {BUTTONS.get(key, 'Unknown')}</b>", reply_markup=InlineKeyboardMarkup(btn))
    await query.answer()

async def handle_pm_qual_search(client: Client, query: CallbackQuery, parts: list):
    if len(parts) < 4:
        return
    qual = parts[1]
    key = parts[2]
    req = parts[3]
    if int(req) != query.from_user.id:
        return await query.answer("🔒 Not your search results!", show_alert=True)
    all_files = ALL_FILES.get(key, [])
    if not all_files:
        return await query.answer("⚠️ Search expired! Send new request.", show_alert=True)
    if key not in SELECT:
        SELECT[key] = {'lang': 'any', 'qual': 'any'}
    SELECT[key]['qual'] = qual
    current_lang = SELECT[key].get('lang', 'any')
    if qual == 'any':
        filtered = apply_filters(all_files, current_lang, 'any')
    else:
        filtered = apply_filters(all_files, current_lang, qual)
    if not filtered:
        await query.answer(f"😕 No {qual.upper() if qual != 'any' else ''}quality files found!", show_alert=True)
        return
    FILTERED_FILES[key] = filtered
    paginated_files, next_offset, total = await handle_pagination(filtered, 0)
    search = BUTTONS.get(key, "Unknown")
    time_taken = SEARCH_TIME.get(key, 0)
    user_mention = query.from_user.mention
    content, btn = await build_result_message(
        search, paginated_files, 0, total, key, req, query.message.chat.id,
        user_mention, time_taken
    )
    try:
        await query.message.edit(content, reply_markup=InlineKeyboardMarkup(btn), disable_web_page_preview=True, parse_mode=enums.ParseMode.HTML)
        if qual != 'any':
            await query.answer(f"✅ Showing {qual.upper()} quality files")
        else:
            await query.answer(f"✅ Showing all qualities")
    except MessageNotModified:
        await query.answer("Already on this page!")

@Client.on_message(filters.private & filters.text & filters.incoming)
async def pm_search(client, message):
    if message.text.startswith("/"):
        return
    if is_bad_message(message):
        return
    stg = await db.get_bot_sttgs()
    if not stg.get('PM_SEARCH'):
        return
    if message.from_user.id in ADMINS:
        s = await message.reply(f"<b>🔍 Searching for `{message.text}`...</b>")
        await auto_filter(client, message, s)
    else:
        files = await get_all_search_results(message.text)
        total = len(files)
        btn = [[InlineKeyboardButton("🗂 JOIN GROUP 🗂", url=FILMS_LINK)]]
        msg = await message.reply(f'<b>🤗 Total <code>{total}</code> results found.\n\nJoin our group to get files!</b>', reply_markup=InlineKeyboardMarkup(btn))
        if DELETE_TIME > 0:
            await asyncio.sleep(DELETE_TIME)
            try:
                await msg.delete()
                await message.delete()
            except:
                pass

@Client.on_message(filters.group & filters.text & filters.incoming)
async def group_search(client, message):
    chat_id = message.chat.id
    user_id = message.from_user.id if message.from_user else 0
    if not user_id:
        return
    is_admin = await is_check_admin(client, chat_id, user_id)
    if not is_admin and is_bad_message(message):
        return
    if message.text.startswith("/"):
        return
    stg = await db.get_bot_sttgs()
    grp = await db.get_chat(chat_id) or await db.add_chat(chat_id, message.chat.title)
    if stg.get('AUTO_FILTER') and grp.get('auto_filter', True):
        query = message.text
        if chat_id == SUPPORT_GROUP:
            files = await get_all_search_results(query)
            if files:
                await message.reply(f"<b>{len(files)} results available!</b>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("GET FILES HERE", url=FILMS_LINK)]]))
            return
        if '#request' in query.lower():
            await client.send_message(LOG_CHANNEL, f"#REQUEST\n👤 {message.from_user.mention}\n💬 {query}")
            await message.reply("<b>Request sent to admins!</b>")
            return
        s = await message.reply(f"<b>🔍 Searching...</b>")
        await auto_filter(client, message, s, start_time=time_now())

async def spell_search_callback(client, query, parts):
    title = parts[1]
    year = parts[2] if len(parts) > 2 else ""
    search = f"{title} {year}".strip()
    user_name = query.from_user.first_name
    files = await get_all_search_results(title)
    if files:
        class FakeMsg:
            def __init__(self, text, user, chat):
                self.text = text
                self.from_user = user
                self.chat = chat
                self.id = 0
                self.message_id = 0
            def reply(self, *args, **kwargs):
                pass
            def delete(self):
                pass
        fake = FakeMsg(search, query.from_user, query.message.chat)
        s = await query.message.edit(f"🔍 Searching for '{search}'...")
        await auto_filter(client, fake, s)
    else:
        encoded_search = quote_plus(search)
        btn = [[InlineKeyboardButton("📝 Send Request", callback_data=f"send_request|{title}|{year}"), InlineKeyboardButton("🔎 Google Search", url=f"https://www.google.com/search?q={encoded_search}")]]
        await query.message.edit(text=script.NOT_IN_DATABASE_TXT.format(user_name, search), reply_markup=InlineKeyboardMarkup(btn))
        await query.answer() 
    await auto_delete_message(query.message, 300)


async def send_request_callback(client, query, parts):
    if len(parts) == 2:
        search = parts[1]
        title = search
        year = ""
    else:
        title = parts[1]
        year = parts[2] if len(parts) > 2 else ""
        search = f"{title} {year}".strip()
    
    user_name = query.from_user.first_name
    
    try:
        await client.send_message(
            LOG_CHANNEL,
            f"#MovieRequest\n\n"
            f"👤 **User:** {query.from_user.mention}\n"
            f"🆔 **User ID:** `{query.from_user.id}`\n"
            f"🎬 **Movie:** `{title}`\n"
            f"📅 **Year:** `{year if year else 'N/A'}`\n"
            f"🔗 **Source:** User Request"
        )
        
        await query.message.edit(text=script.REQUEST_SENT_TXT.format(user_name, search),reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Close", callback_data="c")]]))
        await query.answer("Request sent to owner!", show_alert=True)
        
    except Exception as e:
        logger.error(f"Send request error: {e}")
        await query.answer("Failed to send request!", show_alert=True)
    await auto_delete_message(query.message, 300)


async def not_there_callback(client, query, parts):
    try:
        user_search = parts[1] if len(parts) > 1 else ""
        user_name = query.from_user.first_name
        encoded_search = quote_plus(user_search)
        btn = [[
            InlineKeyboardButton("📝 Send Request", callback_data=f"send_request|{user_search}"),
            InlineKeyboardButton("🔎 Google Search", url=f"https://www.google.com/search?q={encoded_search}")
        ]]
        await query.message.edit(text=script.NOT_THERE_TXT.format(user_name, user_search), reply_markup=InlineKeyboardMarkup(btn))
        await query.answer()
        await auto_delete_message(query.message, 300)
    except:
        logger.error(f"Not There callback error: {e}")
        await query.answer("Something went wrong!", show_alert=True)

async def auto_filter(client, msg, s, spoll=False, start_time=None):
    if not spoll:
        message = msg
        original_search = message.text.strip()
        settings = await get_settings() if message.chat.type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP] else await get_settings()
        parsed = parse_search_query(original_search)
        if parsed['title']:
            cache_key = parsed['title'].lower()
            if cache_key in QUERY_CACHE:
                files = QUERY_CACHE[cache_key]
            else:
                files = await get_all_search_results(parsed['title'])
                QUERY_CACHE[cache_key] = files
        else:
            files = await get_all_search_results("")
        if not files:
            await client.send_message(LOG_CHANNEL, f"#No_Result\n\nRequester: {message.from_user.mention}\nUser ID: {message.from_user.id}\nContent: {original_search}")
            await advantage_spell_chok(message, s)
            return
        filtered_files = []
        for file in files:
            fname = file.get('file_name', '').lower()
            match = True
            if parsed['year'] and parsed['year'] not in fname:
                match = False
            if match and parsed['language'] and parsed['language'] not in fname:
                match = False
            if match and parsed['quality'] and parsed['quality'] not in fname:
                match = False
            if match:
                filtered_files.append(file)
        if not filtered_files and (parsed['year'] or parsed['language'] or parsed['quality']):
            missing = []
            if parsed['year']:
                missing.append(f"year {parsed['year']}")
            if parsed['language']:
                missing.append(f"language {parsed['language']}")
            if parsed['quality']:
                missing.append(f"quality {parsed['quality']}")
            await s.edit(f"⚠️ No files found with {', '.join(missing)}. Showing all results for '{parsed['title'] or 'recent files'}'.")
            await asyncio.sleep(3)
            filtered_files = files
        files = filtered_files
        if not files:
            await s.edit(f"❌ No results found for '{parsed['title'] or original_search}'")
            return
        start_time = start_time or time_now()
        time_taken = round(time_now() - start_time, 2)
    else:
        message = msg.message.reply_to_message
        original_search, files = spoll
        parsed = parse_search_query(original_search)
        time_taken = SEARCH_TIME.get(list(SEARCH_TIME.keys())[-1] if SEARCH_TIME else 0, 0)
    key = f"{message.chat.id}-{message.id}-{int(time_now() * 1000)}"
    ALL_FILES[key] = files
    FILTERED_FILES[key] = files.copy()
    BUTTONS[key] = parsed['display']
    initial_lang = parsed['language'] if parsed['language'] else 'any'
    initial_qual = parsed['quality'] if parsed['quality'] else 'any'
    SELECT[key] = {'lang': initial_lang, 'qual': initial_qual}
    SEARCH_TIME[key] = time_taken
    paginated_files, next_offset, total = await handle_pagination(files, 0)
    req = message.from_user.id if message.from_user else 0
    user_mention = message.from_user.mention if message.from_user else 'ᴀɴᴏɴʏᴍᴏᴜs'
    content, btn = await build_result_message(parsed['display'], paginated_files, 0, total, key, req, message.chat.id, user_mention, time_taken)
    try:
        k = await s.edit(content, reply_markup=InlineKeyboardMarkup(btn), disable_web_page_preview=True, parse_mode=enums.ParseMode.HTML)
        if settings.get("auto_delete", False):
            await auto_delete_message(k, DELETE_TIME)
                
    except MessageNotModified:
        k = s
    except Exception as e:
        logger.error(f"Auto filter error: {e}")
        await s.edit(f"❌ Error displaying results: {e}")


async def advantage_spell_chok(message, s):
    search = message.text
    google_search = quote_plus(search)
    user_name = message.from_user.first_name
    suggestions = []
    
    if TMDB_API_KEY:
        try:
            movies = await get_poster(search, bulk=True)
            if movies and isinstance(movies, list):
                suggestions = movies[:5]
        except Exception:
            pass
    
    if suggestions:
        btn = []
        for movie in suggestions:
            title = movie.get('title', '')
            year = movie.get('year', '')
            display_text = f"{title} ({year})" if year else title
            btn.append([InlineKeyboardButton(display_text, callback_data=f"spell|{title}|{year}")])
        btn.append([InlineKeyboardButton("⛔ Not There ⛔", callback_data=f"not_there|{search}")])
        
        k=await s.edit(text=script.SUGGESTION_TXT.format(user_name, search), reply_markup=InlineKeyboardMarkup(btn))
    else:
        btn = [
            [InlineKeyboardButton("📝 Send Request", callback_data=f"send_request|{search}")],
            [InlineKeyboardButton("🔎 Google Search", url=f"https://www.google.com/search?q={google_search}")],
        ]
        k = await s.edit(text=script.NOT_IN_DATABASE_TXT.format(user_name, search),reply_markup=InlineKeyboardMarkup(btn))

    await auto_delete_message(k, 300)

#_______________________________________________________________________________
__all__ = [
    'BUTTONS', 'CAP', 'ALL_FILES', 'FILTERED_FILES', 'SELECT', 'SEARCH_TIME',
    'handle_pm_next_page', 'handle_pm_languages', 'handle_pm_lang_search',
    'handle_pm_quality', 'handle_pm_qual_search', 'build_pagination_buttons',
    'build_file_links', 'handle_pagination', 'get_available_languages',
    'get_available_qualities', 'apply_filters', 'build_result_message',
    'spell_search_callback', 'send_request_callback', 'not_there_callback', 'auto_filter'
]

