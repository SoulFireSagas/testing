import time
import asyncio
import logging
from pyrogram import Client, filters, enums
from pyrogram.errors import FloodWait
from info import ADMINS, INDEX_EXTENSIONS, LOG_CHANNEL
from database.ia_filterdb import save_file
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, Message
from utils import temp

logger = logging.getLogger(__name__)
lock = asyncio.Lock()

# --- Helper to get user input ---
async def get_user_input(client: Client, chat_id: int, user_id: int, timeout: int = 120):
    """Wait for user to send a message and return it"""
    future = asyncio.Future()
    
    async def waiter(client: Client, message: Message):
        if message.from_user.id == user_id and message.chat.id == chat_id:
            if not future.done():
                future.set_result(message)
                try:
                    client.remove_handler(waiter)
                except ValueError:
                    pass
    
    client.add_handler(waiter, group=1)
    
    try:
        result = await asyncio.wait_for(future, timeout=timeout)
        return result
    except asyncio.TimeoutError:
        try:
            client.remove_handler(waiter)
        except ValueError:
            pass
        return None

async def _safe_edit(msg, text, reply_markup=None):
    try: 
        await msg.edit(text, reply_markup=reply_markup)
    except: 
        pass

def _get_status_text(total, saved, dup, err, skip, del_msg):
    return (
        f"📊 **Statistics**\n"
        f"┣ 🔍 Scanned: `{total}`\n"
        f"┣ ✅ Saved: `{saved}`\n"
        f"┣ 🔄 Dups: `{dup}`\n"
        f"┣ 🎯 Skip: `{skip}`\n"
        f"┗ ⚠️ Error: `{err}`"
    )

# ==================== ENGINE ====================

async def smart_retry(coro_func_factory):
    attempt = 0
    while True:
        try: 
            return await coro_func_factory()
        except FloodWait as fw:
            await asyncio.sleep(fw.value + 1)
            attempt = 0 
        except Exception:
            attempt += 1
            if attempt > 10: 
                raise
            await asyncio.sleep(min(2 ** attempt, 60))

async def run_indexer_engine(bot, chat, msg, start_id, end_id, file_filter=None):
    stats = {'total': 0, 'saved': 0, 'dup': 0, 'err': 0, 'del': 0, 'skip': 0}
    all_ids = list(range(start_id, end_id - 1, -1)) if start_id >= end_id else list(range(start_id, end_id + 1))
    
    total_ids = len(all_ids)
    last_ui = 0
    
    for i in range(0, total_ids, 200):
        if temp.CANCEL: 
            break
        chunk = all_ids[i:i + 200]
        
        messages = await smart_retry(lambda: bot.get_messages(chat, chunk))
        eligible = []
        
        for m in (messages if isinstance(messages, list) else [messages]):
            stats['total'] += 1
            if not m or m.empty or not m.media: 
                continue
            if m.media not in [enums.MessageMediaType.VIDEO, enums.MessageMediaType.DOCUMENT]: 
                continue
            
            media = getattr(m, m.media.value, None)
            fname = str(getattr(media, 'file_name', '')).lower()
            if not fname.endswith(tuple(INDEX_EXTENSIONS)): 
                continue
            if file_filter and file_filter.lower() not in fname: 
                continue
            
            media.caption = m.caption
            eligible.append(media)

        if eligible:
            for med in eligible:
                try:
                    success, code = await save_file(med)
                    if success:
                        stats['saved'] += 1
                    else:
                        if code == 0:
                            stats['dup'] += 1
                        else:
                            stats['err'] += 1
                except Exception as e:
                    stats['err'] += 1
                    logger.error(f"Error: {e}")

        if time.time() - last_ui > 30:
            await _safe_edit(msg, f"⚡ **Indexing...**\n" + _get_status_text(stats['total'], stats['saved'], stats['dup'], stats['err'], stats['skip'], stats['del']),
                             InlineKeyboardMarkup([[InlineKeyboardButton('❌ Cancel', callback_data='cancel_indexing')]]))
            last_ui = time.time()

    await _safe_edit(msg, f"✅ **Completed!**\n" + _get_status_text(stats['total'], stats['saved'], stats['dup'], stats['err'], stats['skip'], stats['del']))

# ==================== COMMANDS ====================

@Client.on_message(filters.command('index') & filters.private)
async def index_handler(bot: Client, message: Message):
    if message.from_user.id not in ADMINS:
        await message.reply("📝 **Index Request Sent.** Admins will review your request.")
        return await bot.send_message(LOG_CHANNEL, f"📩 **Index Request**\nUser: {message.from_user.mention}\nData: `{message.text}`",
                                     reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("✅ Approve", callback_data=f"approve_index_{message.from_user.id}_{message.id}")]]))

    m = await message.reply("1️⃣ **Forward the last message** from the channel.\n\nSend any message to cancel.")
    
    response = await get_user_input(bot, message.chat.id, message.from_user.id, timeout=120)
    
    if not response:
        await m.edit("❌ **Timeout!** Indexing cancelled.")
        return
    
    if not response.forward_from_chat:
        await m.edit("❌ Please forward a message from a channel.\nProcess cancelled.")
        return
    
    chat_id = response.forward_from_chat.id
    last_id = response.forward_from_message_id

    m2 = await message.reply("2️⃣ **How many messages should I skip?** (Send `0` to start from the very beginning)")
    
    skip_response = await get_user_input(bot, message.chat.id, message.from_user.id, timeout=60)
    
    if not skip_response:
        await m2.edit("❌ **Timeout!** Indexing cancelled.")
        return
    
    try: 
        skip_count = int(skip_response.text)
    except: 
        skip_count = 0

    start_id = max(1, last_id - skip_count)
    temp.CANCEL = False
    status = await message.reply("🚀 **Starting indexing...**")
    await run_indexer_engine(bot, chat_id, status, start_id, 1)

@Client.on_message(filters.command('afindex') & filters.user(ADMINS))
async def afindex(bot: Client, message: Message):
    cmd = message.command
    if len(cmd) < 4: 
        return await message.reply("Usage: `/afindex start end chat_id`")
    
    try:
        temp.CANCEL = False
        chat_id = int(cmd[3])
        start_id = int(cmd[1])
        end_id = int(cmd[2])
        
        status = await message.reply(f"🚀 **Starting quick indexing...**\nChat: `{chat_id}`\nRange: `{start_id}` → `{end_id}`")
        await run_indexer_engine(bot, chat_id, status, start_id, end_id)
    except Exception as e:
        await message.reply(f"❌ Error: {e}")

# ==================== CALLBACK FUNCTIONS ====================

async def handle_approve_index(client, query, data):
    parts = data.split('_')
    if len(parts) >= 3:
        user_id = int(parts[2])
        await query.answer("✅ Request approved!", show_alert=True)
        await query.edit_message_text(f"✅ Approved. User {user_id} can now start indexing.")
        try:
            await client.send_message(user_id, "🎉 Your index request has been approved! Use `/index` command.")
        except:
            pass

async def handle_cancel_indexing(client, query):
    temp.CANCEL = True
    await query.answer("❌ Indexing cancelled!", show_alert=True)
    try:
        await query.message.edit_text("❌ **Indexing cancelled.**")
    except:
        pass

__all__ = ['handle_approve_index', 'handle_cancel_indexing']
