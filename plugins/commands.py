import os
import random
import string
import asyncio
import logging  # ← Add this
from time import time as time_now
from time import monotonic
from Script import script
from pyrogram import Client, filters, enums
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, WebAppInfo
from pyrogram.errors import MessageNotModified
from database.ia_filterdb import db_count_documents, second_db_count_documents, get_file_details, delete_files, updates_collection, get_all_search_results  # ← Add updates_collection
from database.users_chats_db import db
from datetime import datetime, timedelta
from info import IS_PREMIUM, SECOND_FILES_DATABASE_URL, INDEX_CHANNELS, ADMINS, IS_VERIFY, VERIFY_TUTORIAL, VERIFY_EXPIRE, SHORTLINK_API, SHORTLINK_URL, DELETE_TIME, SUPPORT_LINK, UPDATES_LINK, LOG_CHANNEL, PM_FILE_DELETE_TIME
from utils import get_poster, is_premium, get_settings, get_size, is_subscribed, is_check_admin, get_shortlink, get_verify_status, update_verify_status, temp, get_readable_time, get_wish, send_update
import PTN
import re

logger = logging.getLogger(__name__)  # ← Add this

# ==================== COMMAND HANDLERS ====================

@Client.on_message(filters.command("help") & filters.incoming)
async def help_cmd(client, message):
    buttons = [[InlineKeyboardButton("◀️ Back", callback_data="start")]]
    reply_markup = InlineKeyboardMarkup(buttons)
    await message.reply(
        text=script.SEARCH_TXT.format(message.from_user.mention), 
        parse_mode=enums.ParseMode.HTML, 
        reply_markup=reply_markup
    )


@Client.on_message(filters.command("about") & filters.incoming)
async def about_cmd(client, message):
    buttons = [[InlineKeyboardButton("◀️ Back", callback_data="start")]]
    reply_markup = InlineKeyboardMarkup(buttons)
    await message.reply(
        text=script.MY_ABOUT_TXT, 
        parse_mode=enums.ParseMode.HTML, 
        reply_markup=reply_markup
    )


@Client.on_message(filters.command("request") & filters.incoming)
async def request_content(client, message):
    if len(message.command) < 2:
        await message.reply("⚠️ Please provide content name\n\nExample: `/request Marco 2024`")
        return
    
    content = " ".join(message.command[1:])
    user = message.from_user
    if user.username:
        user_identifier = f"@{user.username}"
    else:
        user_identifier = user.first_name
    request_text = f"""#Request

Requester: {user_identifier}
Content: {content}

User ID: <code>{user.id}</code>"""
    
    await client.send_message(LOG_CHANNEL, request_text)
    await message.reply(f"✅ Your request for <b>'{content}'</b> has been sent to admins")


@Client.on_message(filters.command("start") & filters.incoming)
async def start(client, message):
    if not message.from_user:
        await message.reply(text=f"<b>Hey, I'm here... 👀</b>")
        await asyncio.sleep(30)
        await message.delete()
        return
    
    if message.chat.type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        if not await db.get_chat(message.chat.id):
            # FIX: get_chat_members_count doesn't exist, use alternative
            total = 0
            async for _ in client.get_chat_members(message.chat.id):
                total += 1
            username = f'@{message.chat.username}' if message.chat.username else 'Private'
            await client.send_message(LOG_CHANNEL, script.NEW_GROUP_TXT.format(message.chat.title, message.chat.id, username, total))       
            await db.add_chat(message.chat.id, message.chat.title)
        wish = get_wish()
        user = message.from_user.mention if message.from_user else "Dear"
        await message.reply(text=f"<b>Hey {user}, I'm here... 👀</b>")
        return 

    if not await db.is_user_exist(message.from_user.id):
        await db.add_user(message.from_user.id, message.from_user.first_name)
        await client.send_message(LOG_CHANNEL, script.NEW_USER_TXT.format(message.from_user.mention, message.from_user.id))

    verify_status = await get_verify_status(message.from_user.id)
    if verify_status['is_verified'] and datetime.now() > verify_status['expire_time']:
        await update_verify_status(message.from_user.id, is_verified=False)

    if (len(message.command) != 2) or (len(message.command) == 2 and message.command[1] == 'start'):
        buttons = [[
            InlineKeyboardButton("➕ Add me to your group ➕", url=f'http://t.me/{temp.U_NAME}?startgroup=start')
        ],[
            InlineKeyboardButton('ℹ️ Updates', url=UPDATES_LINK),
            InlineKeyboardButton('💬 Support', url=SUPPORT_LINK)
        ],[
            InlineKeyboardButton('❓ Help', callback_data='help'),
            InlineKeyboardButton('📋 About', callback_data='about')
        ]]
        reply_markup = InlineKeyboardMarkup(buttons)
        await message.reply(
            text=script.START_TXT.format(message.from_user.mention, get_wish(), temp.U_NAME),
            reply_markup=reply_markup,
            parse_mode=enums.ParseMode.HTML
        )
        return

    mc = message.command[1]
    if mc == 'premium':
        return await plan_cmd(client, message)
    
    settings = await get_settings()
    verify_status = await get_verify_status(message.from_user.id)
    
    if settings.get('is_verify') and not verify_status['is_verified'] and not await is_premium(message.from_user.id, client):
        if mc.startswith('verify'):
            _, token = mc.split("_", 1)
            if verify_status['verify_token'] != token:
                return await message.reply("Your verify token is invalid.")
            expiry_time = datetime.now() + timedelta(seconds=VERIFY_EXPIRE)
            await update_verify_status(message.from_user.id, is_verified=True, expire_time=expiry_time)
            if verify_status["link"] == "":
                reply_markup = None
            else:
                btn = [[
                    InlineKeyboardButton("📌 Get File 📌", url=f'https://t.me/{temp.U_NAME}?start={verify_status["link"]}')
                ]]
                reply_markup = InlineKeyboardMarkup(btn)
            await message.reply(f"✅ You successfully verified until: {get_readable_time(VERIFY_EXPIRE)}", reply_markup=reply_markup, protect_content=True)
            return

        token = ''.join(random.choices(string.ascii_letters + string.digits, k=10))
        await update_verify_status(message.from_user.id, verify_token=token, link=mc)
        link = await get_shortlink(settings['url'], settings['api'], f'https://t.me/{temp.U_NAME}?start=verify_{token}')
        btn = [[
            InlineKeyboardButton("🧿 Verify 🧿", url=link)
        ],[
            InlineKeyboardButton('🗳 Tutorial 🗳', url=settings.get('tutorial', VERIFY_TUTORIAL))
        ]]
        await message.reply("You not verified today! Kindly verify now. 🔐", reply_markup=InlineKeyboardMarkup(btn), protect_content=True)
        return

    btn = await is_subscribed(client, message)
    if btn:
        btn.append(
            [InlineKeyboardButton("🔁 Try Again 🔁", callback_data=f"checksub#{mc}")]
        )
        reply_markup = InlineKeyboardMarkup(btn)
        await message.reply(
            text=f"👋 Hello {message.from_user.mention},\n\nPlease join our updates channels and try again. 😇",
            reply_markup=reply_markup,
            parse_mode=enums.ParseMode.HTML
        )
        return 
        
    if mc.startswith('all'):
        _, grp_id, key = mc.split("_", 2)
        files = temp.FILES.get(key)
        if not files:
            return await message.reply('No Such All Files Exist!')
        file_ids = []
        total_files = await message.reply(f"<b><i>🗂 Total files - <code>{len(files)}</code></i></b>")
        for file in files:
            CAPTION = settings['caption']
            f_caption = CAPTION.format(
                file_name=file['file_name'],
                file_size=get_size(file['file_size']),
                file_caption=file['caption']
            )      
            btn = [[
                InlineKeyboardButton('⚡️ Updates', url=UPDATES_LINK),
                InlineKeyboardButton('💡 Support', url=SUPPORT_LINK)
            ]]
            msg = await client.send_cached_media(
                chat_id=message.from_user.id,
                file_id=file['_id'],
                caption=f_caption,
                protect_content=False,
                reply_markup=InlineKeyboardMarkup(btn)
            )
            file_ids.append(msg.id)

        time = get_readable_time(PM_FILE_DELETE_TIME)
        vp = await message.reply(f"<b>⚠️ This files will be deleted in {time} to avoid copyrights. Save the files to somewhere else</b>")
        await asyncio.sleep(PM_FILE_DELETE_TIME) 
        await client.delete_messages(
            chat_id=message.chat.id,
            message_ids=file_ids + [total_files.id]
        )
        return

    try:
        type_, grp_id, file_id = mc.split("_", 2)
    except:
        return await message.reply('Invalid Link!')
        
    files_ = await get_file_details(file_id)
    if not files_:
        return await message.reply('No Such File Exist!')
    files = files_
    
    if type_ != 'shortlink' and settings['shortlink'] and not await is_premium(message.from_user.id, client):
        link = await get_shortlink(settings['url'], settings['api'], f"https://t.me/{temp.U_NAME}?start=shortlink_{grp_id}_{file_id}")
        btn = [[
            InlineKeyboardButton("Get File", url=link),
        ],[
            InlineKeyboardButton("Tutorial", url=settings['tutorial']),
            InlineKeyboardButton('Buy Premium', url=PLAN_LINK)
        ]]
        await message.reply(f"[📁 {get_size(files['file_size'])}] {files['file_name']}\n\n⌯ Your link is ready, kindly click on get file button..", reply_markup=InlineKeyboardMarkup(btn), protect_content=True)
        return
            
    CAPTION = settings['caption']
    f_caption = CAPTION.format(
        file_name = files['file_name'],
        file_size = get_size(files['file_size']),
        file_caption=files['caption']
    )
    btn = [[
        InlineKeyboardButton('⚡️ Updates', url=UPDATES_LINK),
        InlineKeyboardButton('💡 Support', url=SUPPORT_LINK)
    ]]
    vp = await client.send_cached_media(
        chat_id=message.from_user.id,
        file_id=file_id,
        caption=f_caption,
        protect_content=False,
        reply_markup=InlineKeyboardMarkup(btn)
    )
    time = get_readable_time(PM_FILE_DELETE_TIME)
    msg = await vp.reply(f"<b>⚠️ This message will be deleted in {time} to avoid copyrights. Save the file to somewhere else</b>")
    await asyncio.sleep(PM_FILE_DELETE_TIME)
    await msg.delete()
    await vp.delete()


# ==================== PLAN COMMAND ====================

async def plan_cmd(client, message):
    """Premium plan command handler"""
    if not IS_PREMIUM:
        return await message.reply('Premium feature was disabled by admin')
    
    btn = [[
        InlineKeyboardButton('Activate Trial', callback_data='activate_trial'),
        InlineKeyboardButton('Activate Plan', url=PLAN_LINK)
    ]]
    await message.reply(
        "**Premium Plans**\n\n"
        "• No ads\n"
        "• No shortlinks\n"
        "• No verification\n"
        "• Fast downloads\n\n"
        "Contact admin for more details.",
        reply_markup=InlineKeyboardMarkup(btn)
    )


# ==================== STATS COMMAND ====================

@Client.on_message(filters.command('stats') & filters.user(ADMINS))
async def stats(bot, message):
    try:
        processing = await message.reply("📊 Fetching statistics...")
        files = await db_count_documents()
        users = await db.total_users_count()
        chats = await db.total_chat_count()
        prm = await db.get_premium_count()
        used_files_db_size = get_size(await db.get_files_db_size())
        used_data_db_size = get_size(await db.get_data_db_size())
        
        if SECOND_FILES_DATABASE_URL is not None and SECOND_FILES_DATABASE_URL != "":
            secnd_files_db_used_size = get_size(await db.get_second_files_db_size())
            secnd_files = await second_db_count_documents()
        else:
            secnd_files_db_used_size = '-'
            secnd_files = '-'
        
        uptime = get_readable_time(time_now() - temp.START_TIME)
        buttons = [[InlineKeyboardButton(text="❌ Close", callback_data="close_data")]]
        
        await processing.delete()
        await message.reply(
            script.STATUS_TXT.format(
                users, prm, chats, used_data_db_size, 
                files, used_files_db_size, 
                secnd_files, secnd_files_db_used_size, 
                uptime
            ),
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=enums.ParseMode.HTML
        )
    except Exception as e:
        await message.reply(f"❌ Error getting stats: {e}")


# ==================== OTHER COMMANDS ====================

@Client.on_message(filters.command('index_channels'))
async def channels_info(bot, message):
    user_id = message.from_user.id
    if user_id not in ADMINS:
        await message.delete()
        return
    ids = INDEX_CHANNELS
    if not ids:
        return await message.reply("Not set INDEX_CHANNELS")
    text = '**Indexed Channels:**\n\n'
    for id in ids:
        chat = await bot.get_chat(id)
        text += f'{chat.title}\n'
    text += f'\n**Total:** {len(ids)}'
    await message.reply(text)


@Client.on_message(filters.command('settings') & filters.incoming)
async def settings_cmd(client, message):
    user_id = message.from_user.id if message.from_user else 0
    
    # Admin PM - Global settings
    if user_id in ADMINS and message.chat.type == enums.ChatType.PRIVATE:
        btn = await get_global_settings_btn()
        await message.reply('<b>Bot Global Settings:</b>', reply_markup=InlineKeyboardMarkup(btn))
        return
    
    # Group - Group specific settings
    if message.chat.type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        if not await is_check_admin(client, message.chat.id, user_id):
            return await message.reply('You are not an admin in this group.')
        
        btn = await get_group_settings_btn(message.chat.id)
        await message.reply(f'<b>Change your settings for "{message.chat.title}" as your wish ✨</b>', reply_markup=InlineKeyboardMarkup(btn))
        return
    
    # Private but not admin
    if message.chat.type == enums.ChatType.PRIVATE and user_id not in ADMINS:
        await message.reply('Settings command is only available for admins in PM or group admins.')


@Client.on_message(filters.command('delete'))
async def delete_file(bot, message):
    user_id = message.from_user.id
    if user_id not in ADMINS:
        await message.delete()
        return
    try:
        query = message.text.split(" ", 1)[1]
    except:
        return await message.reply("Command Incomplete!\nUsage: /delete query")
    btn = [[
        InlineKeyboardButton("YES", callback_data=f"delete_{query}")
    ],[
        InlineKeyboardButton("CLOSE", callback_data="close_data")
    ]]
    await message.reply(f"Do you want to delete all: {query} ?", reply_markup=InlineKeyboardMarkup(btn))


@Client.on_message(filters.command('myplan') & filters.private)
async def myplan(client, message):
    if not IS_PREMIUM:
        return await message.reply('Premium feature was disabled by admin')
    mp = await db.get_plan(message.from_user.id)
    if not await is_premium(message.from_user.id, client):
        btn = [[
            InlineKeyboardButton('Activate Trial', callback_data='activate_trial'),
            InlineKeyboardButton('Activate Plan', url=PLAN_LINK)
        ]]
        return await message.reply('You dont have any premium plan, please Click Activate Plan', reply_markup=InlineKeyboardMarkup(btn))
    await message.reply(f"You activated {mp['plan']} plan\nExpire: {mp['expire'].strftime('%Y.%m.%d %H:%M:%S')}")


@Client.on_message(filters.command('add_prm') & filters.private & filters.user(ADMINS))
async def add_prm(bot, message):
    if not IS_PREMIUM:
        return await message.reply('Premium feature was disabled')
    try:
        _, user_id, d = message.text.split(' ')
    except:
        return await message.reply('Usage: /add_prm user_id 1d')
    try:
        d = int(d[:-1])
    except:
        return await message.reply('Not valid days, use: 1d, 7d, 30d, 365d, etc...')
    try:
        user = await bot.get_users(user_id)
    except Exception as e:
        return await message.reply(f'Error: {e}')
    if user.id in ADMINS:
        return await message.reply('ADMINS is already premium')
    if not await is_premium(user.id, bot):
        mp = await db.get_plan(user.id)
        ex = datetime.now() + timedelta(days=d)
        mp['expire'] = ex
        mp['plan'] = f'{d} days'
        mp['premium'] = True
        await db.update_plan(user.id, mp)
        await message.reply(f"Given premium to {user.mention}\nExpire: {ex.strftime('%Y.%m.%d %H:%M:%S')}")
        try:
            await bot.send_message(user.id, f"Your now premium user\nExpire: {ex.strftime('%Y.%m.%d %H:%M:%S')}")
        except:
            pass
    else:
        await message.reply(f"{user.mention} is already premium user")


@Client.on_message(filters.command('rm_prm') & filters.user(ADMINS))
async def rm_prm(bot, message):
    if not IS_PREMIUM:
        return await message.reply('Premium feature was disabled')
    try:
        _, user_id = message.text.split(' ')
    except:
        return await message.reply('Usage: /rm_prm user_id')
    try:
        user = await bot.get_users(user_id)
    except Exception as e:
        return await message.reply(f'Error: {e}')
    if user.id in ADMINS:
        return await message.reply('ADMINS is already premium')
    if not await is_premium(user.id, bot):
        await message.reply(f"{user.mention} is not premium user")
    else:
        mp = await db.get_plan(user.id)
        mp['expire'] = ''
        mp['plan'] = ''
        mp['premium'] = False
        await db.update_plan(user.id, mp)
        await message.reply(f"{user.mention} is no longer premium user")
        try:
            await bot.send_message(user.id, "Your premium plan was removed by admin")
        except:
            pass


@Client.on_message(filters.command('prm_list') & filters.private & filters.user(ADMINS))
async def prm_list(bot, message):
    if not IS_PREMIUM:
        return await message.reply('Premium feature was disabled')
    tx = await message.reply('Getting list of premium users')
    pr = [i['id'] async for i in await db.get_premium_users() if i['status']['premium']]
    t = 'premium users saved in database are:\n\n'
    for p in pr:
        try:
            u = await bot.get_users(p)
            t += f"{u.mention} : {p}\n"
        except:
            t += f"{p}\n"
    await tx.edit(t)

@Client.on_message(filters.command('add_fsub') & filters.user(ADMINS))
async def add_force_sub_chat(bot, message):
    """Add a channel/group to force subscribe list - /add_fsub -100xxxxx"""
    try:
        _, chat_id = message.text.split(' ', 1)
        chat_id = int(chat_id.strip())
        
        chat = await bot.get_chat(chat_id)
        chat_type = "group" if chat.type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP] else "channel"
        
        await db.add_force_sub_chat(chat_id, chat.title, chat_type)
        
        await message.reply(f"✅ Added **{chat.title}** ({chat_type}) to force subscribe list!")
        
    except Exception as e:
        await message.reply(f"❌ Error: {e}\nUsage: `/add_fsub -100xxxxx`")


@Client.on_message(filters.command('remove_fsub') & filters.user(ADMINS))
async def remove_force_sub_chat(bot, message):
    """Remove a channel/group from force subscribe list - /remove_fsub -100xxxxx"""
    try:
        _, chat_id = message.text.split(' ', 1)
        chat_id = int(chat_id.strip())
        
        await db.remove_force_sub_chat(chat_id)
        await message.reply(f"✅ Removed chat `{chat_id}` from force subscribe list!")
        
    except Exception as e:
        await message.reply(f"❌ Error: {e}\nUsage: `/remove_fsub -100xxxxx`")


@Client.on_message(filters.command('add_reqsub') & filters.user(ADMINS))
async def add_request_sub_chat(bot, message):
    """Add a channel/group to request force subscribe list - /add_reqsub -100xxxxx"""
    try:
        _, chat_id = message.text.split(' ', 1)
        chat_id = int(chat_id.strip())
        
        chat = await bot.get_chat(chat_id)
        chat_type = "group" if chat.type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP] else "channel"
        
        await db.add_request_force_sub_chat(chat_id, chat.title, chat_type)
        
        await message.reply(f"✅ Added **{chat.title}** ({chat_type}) to request force subscribe list!")
        
    except Exception as e:
        await message.reply(f"❌ Error: {e}\nUsage: `/add_reqsub -100xxxxx`")


@Client.on_message(filters.command('remove_reqsub') & filters.user(ADMINS))
async def remove_request_sub_chat(bot, message):
    """Remove a channel/group from request force subscribe list - /remove_reqsub -100xxxxx"""
    try:
        _, chat_id = message.text.split(' ', 1)
        chat_id = int(chat_id.strip())
        
        await db.remove_request_force_sub_chat(chat_id)
        await message.reply(f"✅ Removed chat `{chat_id}` from request force subscribe list!")
        
    except Exception as e:
        await message.reply(f"❌ Error: {e}\nUsage: `/remove_reqsub -100xxxxx`")


@Client.on_message(filters.command('list_fsub') & filters.user(ADMINS))
async def list_force_sub_chats(bot, message):
    """List all force subscribe channels/groups"""
    f_channels = await db.get_force_sub_channels()
    r_channels = await db.get_request_force_sub_channels()
    
    # Get stored info
    stg = await db.get_bot_sttgs()
    f_info = stg.get('force_sub_info', {})
    r_info = stg.get('request_force_sub_info', {})
    
    text = "**📢 Force Subscribe Chats:**\n"
    if f_channels:
        for i, ch_id in enumerate(f_channels, 1):
            info = f_info.get(str(ch_id), {})
            title = info.get('title', 'Unknown')
            chat_type = info.get('type', 'channel')
            text += f"{i}. {title} (`{ch_id}`) - {chat_type}\n"
    else:
        text += "None\n"
    
    text += "\n**📢 Request Force Subscribe Chats:**\n"
    if r_channels:
        for i, ch_id in enumerate(r_channels, 1):
            info = r_info.get(str(ch_id), {})
            title = info.get('title', 'Unknown')
            chat_type = info.get('type', 'channel')
            text += f"{i}. {title} (`{ch_id}`) - {chat_type}\n"
    else:
        text += "None\n"
    
    await message.reply(text)


@Client.on_message(filters.command('clear_fsub') & filters.user(ADMINS))
async def clear_all_force_sub(bot, message):
    """Clear all force subscribe lists"""
    await db.update_bot_sttgs('force_sub_channels', [])
    await db.update_bot_sttgs('force_sub_info', {})
    await db.update_bot_sttgs('request_force_sub_channels', [])
    await db.update_bot_sttgs('request_force_sub_info', {})
    await message.reply("✅ Cleared all force subscribe lists!")

@Client.on_message(filters.command('off_auto_filter') & filters.group)
async def off_auto_filter(bot, message):
    if not await is_check_admin(bot, message.chat.id, message.from_user.id):
        return await message.reply('You not admin in this group.')
    await db.update_group_filter(message.chat.id, False)
    await message.reply('Successfully turned off auto filter for this group')


@Client.on_message(filters.command('on_auto_filter') & filters.group)
async def on_auto_filter(bot, message):
    if not await is_check_admin(bot, message.chat.id, message.from_user.id):
        return await message.reply('You not admin in this group.')
    await db.update_group_filter(message.chat.id, True)
    await message.reply('Successfully turned on auto filter for this group')


@Client.on_message(filters.command('off_pm_search') & filters.private & filters.user(ADMINS))
async def off_pm_search(bot, message):
    await db.update_bot_sttgs('PM_SEARCH', False)
    await message.reply('Successfully turned off pm search for all users')


@Client.on_message(filters.command('on_pm_search') & filters.private & filters.user(ADMINS))
async def on_pm_search(bot, message):
    await db.update_bot_sttgs('PM_SEARCH', True)
    await message.reply('Successfully turned on pm search for all users')


@Client.on_message(filters.command('cc') & filters.private & filters.user(ADMINS))
async def bot_commands(bot, message):
    buttons = [[InlineKeyboardButton(text="❌ Close", callback_data="close_data"), 
                InlineKeyboardButton('Next ⏭', callback_data='cmds2')]]
    reply_markup = InlineKeyboardMarkup(buttons)
    await message.reply(script.COMMAND_TXT1, reply_markup=reply_markup)


# ==================== CALLBACK FUNCTIONS (exported for callback.py) ====================

async def handle_toggle_auto_filter(client, query, data):
    """Handle toggle auto filter callback"""
    _, chat_id_str, current_status = data.split('#')
    chat_id = int(chat_id_str)
    current_status = current_status.lower() == 'true'
    
    if not await is_check_admin(client, chat_id, query.from_user.id):
        return await query.answer("You are not an admin of this group!", show_alert=True)
    
    new_status = not current_status
    await db.update_group_filter(chat_id, new_status)
    await query.answer(f"Auto filter {'enabled' if new_status else 'disabled'} for this group!", show_alert=True)
    
    btn = await get_group_settings_btn(chat_id)
    try:
        await query.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(btn))
    except:
        pass


async def handle_bool_settings(client, query, data):
    """Handle boolean settings toggle"""
    ident, set_type, status = data.split("#")
    if status == "True":
        await save_settings(set_type, False)
    else:
        await save_settings(set_type, True)
    btn = await get_global_settings_btn()
    await query.message.edit_reply_markup(InlineKeyboardMarkup(btn))


async def handle_shortlink_settings(client, query):
    """Handle shortlink settings"""
    await query.answer("Use /set_shortlink command in PM", show_alert=True)


async def handle_caption_settings(client, query):
    """Handle caption settings"""
    await query.answer("Use /set_caption command in PM", show_alert=True)


async def handle_tutorial_settings(client, query):
    """Handle tutorial settings"""
    await query.answer("Use /set_tutorial command in PM", show_alert=True)


async def handle_vtype_settings(client, query, data):
    """Handle verification type settings"""
    _, v_type = data.split("#")
    await save_settings('verify_type', v_type)
    btn = await get_global_settings_btn()
    await query.message.edit_reply_markup(InlineKeyboardMarkup(btn))


async def get_global_settings_btn():
    """Get global settings buttons"""
    settings = await get_settings()
    btn = [[
        InlineKeyboardButton('Edit Shortlink', callback_data='shortlink_setgs')
    ],[
        InlineKeyboardButton('Edit File Caption', callback_data='caption_setgs')
    ],[
        InlineKeyboardButton('Edit Tutorial Link', callback_data='tutorial_setgs')
    ],[
        InlineKeyboardButton(f'Spelling Check {"✅" if settings["spell_check"] else "❌"}', callback_data=f'bool_setgs#spell_check#{settings["spell_check"]}')
    ],[
        InlineKeyboardButton(f"Auto Delete - {get_readable_time(DELETE_TIME)}" if settings["auto_delete"] else "Auto Delete ❌", callback_data=f'bool_setgs#auto_delete#{settings["auto_delete"]}')
    ],[
        InlineKeyboardButton(f'Shortlink {"✅" if settings["shortlink"] else "❌"}', callback_data=f'bool_setgs#shortlink#{settings["shortlink"]}')
    ],[
        InlineKeyboardButton(f'Verification {"✅" if settings["is_verify"] else "❌"}', callback_data=f'bool_setgs#is_verify#{settings["is_verify"]}')
    ],[
        InlineKeyboardButton('❌ Close ❌', callback_data='close_data')
    ]]
    return btn


async def get_group_settings_btn(chat_id):
    """Get group settings buttons"""
    grp = await db.get_chat(chat_id)
    auto_filter_status = grp.get('auto_filter', True) if grp else True
    
    btn = [[
        InlineKeyboardButton(f'Auto Filter {"✅" if auto_filter_status else "❌"}', callback_data=f'toggle_auto_filter#{chat_id}#{auto_filter_status}')
    ],[
        InlineKeyboardButton('❌ Close ❌', callback_data='close_data')
    ]]
    return btn




# Export for callback.py
__all__ = [
    'handle_toggle_auto_filter',
    'handle_bool_settings',
    'handle_shortlink_settings',
    'handle_caption_settings',
    'handle_tutorial_settings',
    'handle_vtype_settings',
    'get_global_settings_btn',
    'get_group_settings_btn'
]
