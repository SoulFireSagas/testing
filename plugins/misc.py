from pyrogram import Client, filters, enums
from datetime import datetime
import os
import time
import asyncio
import shutil
import psutil
from info import ADMINS
from utils import humanbytes

# If BOT_START_TIME not in info.py, define it here:
BOT_START_TIME = time.time()

@Client.on_message(filters.command('id'))
async def showid(client, message):
    chat_type = message.chat.type
    replied_to_msg = message.reply_to_message
    
    if replied_to_msg:
        chat = replied_to_msg.chat
        chat_title = chat.title if chat.title else "Private Chat"
        return await message.reply(f"The replied message from {chat_title}'s ID is: <code>{chat.id}</code>")
    
    if chat_type == enums.ChatType.PRIVATE:
        await message.reply(f'★ User ID: <code>{message.from_user.id}</code>')
    elif chat_type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        await message.reply(f'📝 <b>Group Name:</b> {message.chat.title}\n\n★ Group ID: <code>{message.chat.id}</code>\n★ User ID: <code>{message.from_user.id}</code>')
    elif chat_type == enums.ChatType.CHANNEL:
        await message.reply(f'📛 <b>Channel Name:</b> {message.forward_from_chat.title}\n\n★ Channel ID: <code>{message.chat.id}</code>\n★ User ID: <code>{message.from_user.id}</code>')


@Client.on_message(filters.command('ping'))
async def ping(client, message):
    if not message.from_user:
        return
    start_time = time.time()
    end_time = time.time()
    ping_time = round((end_time - start_time) * 1000, 3)
    m = await message.reply(f"🏓 <b>Pong!</b> : <code>{ping_time} ms</code>", quote=True, parse_mode=enums.ParseMode.HTML, disable_notification=True) 
    await asyncio.sleep(30)
    await message.delete()
    await m.delete()


@Client.on_message(filters.command("usage") & filters.user(ADMINS))          
async def stats(bot, update):
    currentTime = time.strftime("%Hh%Mm%Ss", time.gmtime(time.time() - BOT_START_TIME))
    total, used, free = shutil.disk_usage(".")
    total = humanbytes(total)
    used = humanbytes(used)
    free = humanbytes(free)
    cpu_usage = psutil.cpu_percent()
    ram_usage = psutil.virtual_memory().percent
    disk_usage = psutil.disk_usage('/').percent

    ms_g = f"""<b>⚙️ 𝖡𝗈𝗍 𝖲𝗍𝖺𝗍𝗎𝗌</b>

🕔 𝖴𝗉𝗍𝗂𝗆𝖾: <code>{currentTime}</code>
🛠 𝖢𝖯𝖴 𝖴𝗌𝖺𝗀𝖾: <code>{cpu_usage}%</code>
🗜 𝖱𝖠𝖬 𝖴𝗌𝖺𝗀𝖾: <code>{ram_usage}%</code>
🗂 𝖳𝗈𝗍𝖺𝗅 𝖣𝗂𝗌𝗄 𝖲𝗉𝖺𝖼𝖾: <code>{total}</code>
🗳 𝖴𝗌𝖾𝖽 𝖲𝗉𝖺𝖼𝖾: <code>{used} ({disk_usage}%)</code>
📝 𝖥𝗋𝖾𝖾 𝖲𝗉𝖺𝖼𝖾: <code>{free}</code> """

    msg = await bot.send_message(chat_id=update.chat.id, text="__𝖯𝗋𝗈𝖼𝖾𝗌𝗌𝗂𝗇𝗀...__", parse_mode=enums.ParseMode.MARKDOWN)         
    await msg.edit(text=ms_g, parse_mode=enums.ParseMode.HTML)
