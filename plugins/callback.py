# plugins/callback.py - MASTER CALLBACK HANDLER
import re
import math
import time
import asyncio
from datetime import datetime, timedelta
from time import time as time_now
from pyrogram import Client, filters, enums
from pyrogram.errors import MessageNotModified
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from utils import is_check_admin, get_wish, temp, save_settings, get_settings, get_size, get_readable_time, is_premium, is_subscribed, get_shortlink, get_verify_status, update_verify_status
from database.users_chats_db import db
from database.ia_filterdb import delete_files, get_file_details, get_search_results, get_all_search_results
from Script import script
from info import UPDATES_LINK, SUPPORT_LINK, TUTORIAL, SHORTLINK_API, SHORTLINK_URL, PLAN_LINK, VERIFY_TUTORIAL, VERIFY_EXPIRE, DELETE_TIME, MAX_BTN, LANGUAGES, QUALITY, FILMS_LINK, LOG_CHANNEL

# Import callback functions from other files
from plugins.commands import (
    handle_toggle_auto_filter,
    handle_bool_settings,
    handle_shortlink_settings,
    handle_caption_settings,
    handle_tutorial_settings,
    handle_vtype_settings,
    get_global_settings_btn,
    get_group_settings_btn
)

from plugins.index import handle_approve_index, handle_cancel_indexing

from plugins.broadcast import handle_broadcast_cancel

from plugins.group_management import (
    handle_unmute_all,
    handle_unban_all,
    handle_kick_muted,
    handle_kick_deleted
)

# Import from pm_filter.py - these are the new functions for dynamic filters
from plugins.pm_filter import (
    BUTTONS, CAP, ALL_FILES, FILTERED_FILES, SELECT, SEARCH_TIME,
    handle_pm_next_page, handle_pm_languages, handle_pm_lang_search,
    handle_pm_quality, handle_pm_qual_search, build_pagination_buttons,
    build_file_links, handle_pagination, get_available_languages,
    get_available_qualities, apply_filters, build_result_message,
    spell_search_callback, send_request_callback, not_there_callback, auto_filter
)


# ================ MASTER CALLBACK HANDLER ================

@Client.on_callback_query()
async def master_callback(client: Client, query: CallbackQuery):
    """Master callback handler - handles ALL button presses"""
    data = query.data
    #print(f"🔔 MASTER CALLBACK: {data}")
    
    # ========== CLOSE / PAGE BUTTONS ==========
    if data == "close_data" or data == "c":
        try:
            await query.message.delete()
        except:
            pass
        await query.answer("Closed!")
        return
    
    if data == "p" or data == "pages":
        await query.answer("📄 Page info", show_alert=False)
        return
    
    # ========== PM_FILTER BUTTONS (Next, Languages, Quality) ==========
    if data.startswith("next|"):
        parts = data.split("|")
        if len(parts) >= 4:
            await handle_pm_next_page(client, query, parts)
        return
    
    # Languages menu button: languages|key|req|offset
    if data.startswith("languages|"):
        parts = data.split("|")
        if len(parts) >= 4:
            await handle_pm_languages(client, query, parts)
        return
    
    # Quality menu button: quality|key|req|offset
    if data.startswith("quality|"):
        parts = data.split("|")
        if len(parts) >= 4:
            await handle_pm_quality(client, query, parts)
        return
    
    # Pick language button: pick_lang|lang|key|req
    if data.startswith("pick_lang|"):
        parts = data.split("|")
        if len(parts) >= 4:
            await handle_pm_lang_search(client, query, parts)
        return
    
    # Pick quality button: pick_qual|qual|key|req
    if data.startswith("pick_qual|"):
        parts = data.split("|")
        if len(parts) >= 4:
            await handle_pm_qual_search(client, query, parts)
        return
    
    # Spell check suggestion handler
    if data.startswith("spell|"):
        parts = data.split("|")
        if len(parts) >= 2:
            await spell_search_callback(client, query, parts)
        return
    
    # Send request handler
    if data.startswith("send_request|"):
        parts = data.split("|")
        if len(parts) >= 2:
            await send_request_callback(client, query, parts)
        return
    
    # Not there handler
    if data.startswith("not_there|"):
        parts = data.split("|")
        if len(parts) >= 2:
            await not_there_callback(client, query, parts)
        return
    
    # ========== COMMANDS.PY CALLBACKS ==========
    if data.startswith("toggle_auto_filter#"):
        await handle_toggle_auto_filter(client, query, data)
        return
    
    if data.startswith("delete_"):
        await handle_delete_files(client, query, data)
        return
    
    if data == "activate_trial":
        await handle_activate_trial(client, query)
        return
    
    if data.startswith("bool_setgs"):
        await handle_bool_settings(client, query, data)
        return
    
    if data == "shortlink_setgs":
        await handle_shortlink_settings(client, query)
        return
    
    if data == "caption_setgs":
        await handle_caption_settings(client, query)
        return
    
    if data == "tutorial_setgs":
        await handle_tutorial_settings(client, query)
        return
    
    if data.startswith("vtype_setgs"):
        await handle_vtype_settings(client, query, data)
        return
    
    # ========== ORIGINAL CALLBACK.PY CALLBACKS ==========
    if data == "help":
        await handle_help(client, query)
        return
    
    if data == "about":
        await handle_about(client, query)
        return
    
    if data == "start":
        await handle_start(client, query)
        return
    
    if data == "cmds1":
        await handle_cmds1(client, query)
        return
    
    if data == "cmds2":
        await handle_cmds2(client, query)
        return
    
    if data.startswith("checksub#"):
        await handle_checksub(client, query, data)
        return
    
    if data.startswith("file#"):
        await handle_file(client, query, data)
        return
    
    if data == "buttons":
        await query.answer()
        return
    
    # ========== INDEX.PY CALLBACKS ==========
    if data.startswith("approve_index_"):
        await handle_approve_index(client, query, data)
        return
    
    if data == "cancel_indexing":
        await handle_cancel_indexing(client, query)
        return
    
    # ========== BROADCAST.PY CALLBACKS ==========
    if data.startswith("broadcast_cancel"):
        await handle_broadcast_cancel(client, query, data)
        return
    
    # ========== GROUP MANAGEMENT CALLBACKS ==========
    if data == "unmute_all_members":
        await handle_unmute_all(client, query)
        return
    
    if data == "unban_all_members":
        await handle_unban_all(client, query)
        return
    
    if data == "kick_muted_members":
        await handle_kick_muted(client, query)
        return
    
    if data == "kick_deleted_accounts_members":
        await handle_kick_deleted(client, query)
        return

    if data == "cancel_notification":
        await cancel_notification_callback(client, query)
        return
        
    # If nothing matched
    await query.answer("Processing...", show_alert=False)


# ============ HELPER FUNCTIONS ============

async def handle_delete_files(client, query, data):
    _, query_str = data.split("_", 1)
    await query.message.edit('Deleting...')
    deleted = await delete_files(query_str)
    await query.message.edit(f'Deleted {deleted} files for query: {query_str}')

async def handle_activate_trial(client, query):
    mp = await db.get_plan(query.from_user.id)
    if mp['trial']:
        return await query.message.edit('You already used trial, use /plan to activate plan')
    ex = datetime.now() + timedelta(hours=1)
    mp['expire'] = ex
    mp['trial'] = True
    mp['plan'] = '1 hour'
    mp['premium'] = True
    await db.update_plan(query.from_user.id, mp)
    await query.message.edit(f"Congratulations! Your activated trial for 1 hour\nExpire: {ex.strftime('%Y.%m.%d %H:%M:%S')}")

async def handle_help(client, query):
    buttons = [[InlineKeyboardButton("◀️ Back", callback_data="start")]]
    try:
        await query.message.edit(
            text=script.SEARCH_TXT.format(query.from_user.mention),
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=enums.ParseMode.HTML
        )
        await query.answer()
    except MessageNotModified:
        await query.answer("Already on help menu!", show_alert=True)

async def handle_about(client, query):
    buttons = [[InlineKeyboardButton("◀️ Back", callback_data="start")]]
    try:
        await query.message.edit(
            text=script.MY_ABOUT_TXT,
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=enums.ParseMode.HTML
        )
        await query.answer()
    except MessageNotModified:
        await query.answer("Already on about menu!", show_alert=True)

async def handle_start(client, query):
    buttons = [[
        InlineKeyboardButton("➕ Add me to your group ➕", url=f'http://t.me/{temp.U_NAME}?startgroup=start')
    ],[
        InlineKeyboardButton('ℹ️ Updates', url=UPDATES_LINK),
        InlineKeyboardButton('💬 Support', url=SUPPORT_LINK)
    ],[
        InlineKeyboardButton('❓ Help', callback_data='help'),
        InlineKeyboardButton('📋 About', callback_data='about')
    ]]
    try:
        await query.message.edit(
            script.START_TXT.format(query.from_user.mention, get_wish(), temp.U_NAME),
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=enums.ParseMode.HTML
        )
        await query.answer()
    except MessageNotModified:
        await query.answer("Already on start menu!", show_alert=True)

async def handle_cmds1(client, query):
    buttons = [[InlineKeyboardButton(text="❌ Close", callback_data="close_data"), 
                InlineKeyboardButton('Next ⏭', callback_data='cmds2')]]
    try:
        await query.message.edit(
            script.COMMAND_TXT1, 
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        await query.answer()
    except MessageNotModified:
        await query.answer("Already on commands page!", show_alert=True)

async def handle_cmds2(client, query):
    buttons = [[InlineKeyboardButton('🔙 Back', callback_data='cmds1'), 
                InlineKeyboardButton(text="❌ Close", callback_data="close_data")]]
    try:
        await query.message.edit(
            script.COMMAND_TXT2, 
            reply_markup=InlineKeyboardMarkup(buttons)
        )
        await query.answer()
    except MessageNotModified:
        await query.answer("Already on commands page!", show_alert=True)

async def handle_checksub(client, query, data):
    parts = data.split("#")
    if len(parts) >= 2:
        mc = parts[1]
        btn = await is_subscribed(client, query)
        if btn:
            await query.answer(f"Please join all required channels!", show_alert=True)
            btn.append([InlineKeyboardButton("🔁 Try Again 🔁", callback_data=f"checksub#{mc}")])
            await query.edit_message_reply_markup(reply_markup=InlineKeyboardMarkup(btn))
            return
        await query.answer(url=f"https://t.me/{temp.U_NAME}?start={mc}")
        await query.message.delete()
    return

async def handle_file(client, query, data):
    ident, file_id = data.split("#")
    await query.answer(url=f"https://t.me/{temp.U_NAME}?start=file_{query.message.chat.id}_{file_id}")

CANCEL_NOTIFICATION = False
async def cancel_notification_callback(client, query):
    """Cancel the notification sending process"""
    global CANCEL_NOTIFICATION
    CANCEL_NOTIFICATION = True
    await query.answer("✅ Cancelling process...", show_alert=True)
    await query.message.edit_text(
        "⏳ Process is being cancelled...\n\n"
        "Please wait for the current operation to finish.",
        reply_markup=None
    )
