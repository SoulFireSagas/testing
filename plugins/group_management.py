from pyrogram import Client, filters
from utils import is_check_admin
from pyrogram.types import ChatPermissions, InlineKeyboardMarkup, InlineKeyboardButton
from datetime import datetime, timedelta

@Client.on_message(filters.command('manage') & filters.group)
async def members_management(client, message):
    if not await is_check_admin(client, message.chat.id, message.from_user.id):
        return await message.reply('You not admin in this group.')
    btn = [[
        InlineKeyboardButton('Unmute All', callback_data='unmute_all_members'),
        InlineKeyboardButton('Unban All', callback_data='unban_all_members')
    ],[
        InlineKeyboardButton('Kick Muted Users', callback_data='kick_muted_members'),
        InlineKeyboardButton('Kick Deleted Accounts', callback_data='kick_deleted_accounts_members')
    ]]
    await message.reply("Select one of function to manage members.", reply_markup=InlineKeyboardMarkup(btn))
  
  
@Client.on_message(filters.command('ban') & filters.group)
async def ban_chat_user(client, message):
    if not await is_check_admin(client, message.chat.id, message.from_user.id):
        return await message.reply('You not admin in this group.')
    if message.reply_to_message and message.reply_to_message.from_user:
        user_id = message.reply_to_message.from_user.username or message.reply_to_message.from_user.id
    else:
        try:
            user_id = message.text.split(" ", 1)[1]
        except IndexError:
            return await message.reply("Reply to any user message or give user id, username")
    try:
        user_id = int(user_id)
    except ValueError:
        pass
    try:
        user = (await client.get_chat_member(message.chat.id, user_id)).user
    except:
        return await message.reply("Can't find you given user in this group")
    try:
        await client.ban_chat_member(message.from_user.id, user_id)
    except:
        return await message.reply("I don't have access to ban user")
    await message.reply(f'Successfully banned {user.mention} from {message.chat.title}')


@Client.on_message(filters.command('mute') & filters.group)
async def mute_chat_user(client, message):
    if not await is_check_admin(client, message.chat.id, message.from_user.id):
        return await message.reply('You not admin in this group.')
    if message.reply_to_message and message.reply_to_message.from_user:
        user_id = message.reply_to_message.from_user.username or message.reply_to_message.from_user.id
    else:
        try:
            user_id = message.text.split(" ", 1)[1]
        except IndexError:
            return await message.reply("Reply to any user message or give user id, username")
    try:
        user_id = int(user_id)
    except ValueError:
        pass
    try:
        user = (await client.get_chat_member(message.chat.id, user_id)).user
    except:
        return await message.reply("Can't find you given user in this group")
    try:
        await client.restrict_chat_member(message.chat.id, user_id, ChatPermissions())
    except:
        return await message.reply("I don't have access to mute user")
    await message.reply(f'Successfully muted {user.mention} from {message.chat.title}')


@Client.on_message(filters.command(["unban", "unmute"]) & filters.group)
async def unban_chat_user(client, message):
    if not await is_check_admin(client, message.chat.id, message.from_user.id):
        return await message.reply('You not admin in this group.')
    if message.reply_to_message and message.reply_to_message.from_user:
        user_id = message.reply_to_message.from_user.username or message.reply_to_message.from_user.id
    else:
        try:
            user_id = message.text.split(" ", 1)[1]
        except IndexError:
            return await message.reply("Reply to any user message or give user id, username")
    try:
        user_id = int(user_id)
    except ValueError:
        pass
    try:
        user = (await client.get_chat_member(message.chat.id, user_id)).user
    except:
        return await message.reply("Can't find you given user in this group")
    try:
        await client.unban_chat_member(message.chat.id, user_id)
    except:
        return await message.reply(f"I don't have access to {message.command[0]} user")
    await message.reply(f'Successfully {message.command[0]} {user.mention} from {message.chat.title}')

async def handle_unmute_all(client, query):
    """Handle unmute all members callback"""
    if not await is_check_admin(client, query.message.chat.id, query.from_user.id):
        return await query.answer("You are not admin!", show_alert=True)
    users_id = []
    await query.message.edit("Unmute all started...")
    try:
        async for member in client.get_chat_members(query.message.chat.id, filter=enums.ChatMembersFilter.RESTRICTED):
            users_id.append(member.user.id)
        for user_id in users_id:
            await client.unban_chat_member(query.message.chat.id, user_id)
    except Exception as e:
        await query.message.delete()
        await query.message.reply(f'Error: {e}')
        return
    await query.message.delete()
    await query.message.reply(f"Unmuted {len(users_id)} users." if users_id else "No muted users.")


async def handle_unban_all(client, query):
    """Handle unban all members callback"""
    if not await is_check_admin(client, query.message.chat.id, query.from_user.id):
        return await query.answer("You are not admin!", show_alert=True)
    users_id = []
    await query.message.edit("Unban all started...")
    try:
        async for member in client.get_chat_members(query.message.chat.id, filter=enums.ChatMembersFilter.BANNED):
            users_id.append(member.user.id)
        for user_id in users_id:
            await client.unban_chat_member(query.message.chat.id, user_id)
    except Exception as e:
        await query.message.delete()
        await query.message.reply(f'Error: {e}')
        return
    await query.message.delete()
    await query.message.reply(f"Unbanned {len(users_id)} users." if users_id else "No banned users.")


async def handle_kick_muted(client, query):
    """Handle kick muted members callback"""
    if not await is_check_admin(client, query.message.chat.id, query.from_user.id):
        return await query.answer("You are not admin!", show_alert=True)
    users_id = []
    await query.message.edit("Kicking muted users...")
    try:
        async for member in client.get_chat_members(query.message.chat.id, filter=enums.ChatMembersFilter.RESTRICTED):
            users_id.append(member.user.id)
        for user_id in users_id:
            await client.ban_chat_member(query.message.chat.id, user_id, datetime.now() + timedelta(seconds=30))
    except Exception as e:
        await query.message.delete()
        await query.message.reply(f'Error: {e}')
        return
    await query.message.delete()
    await query.message.reply(f"Kicked {len(users_id)} muted users." if users_id else "No muted users.")


async def handle_kick_deleted(client, query):
    """Handle kick deleted accounts callback"""
    if not await is_check_admin(client, query.message.chat.id, query.from_user.id):
        return await query.answer("You are not admin!", show_alert=True)
    users_id = []
    await query.message.edit("Kicking deleted accounts...")
    try:
        async for member in client.get_chat_members(query.message.chat.id):
            if member.user.is_deleted:
                users_id.append(member.user.id)
        for user_id in users_id:
            await client.ban_chat_member(query.message.chat.id, user_id, datetime.now() + timedelta(seconds=30))
    except Exception as e:
        await query.message.delete()
        await query.message.reply(f'Error: {e}')
        return
    await query.message.delete()
    await query.message.reply(f"Kicked {len(users_id)} deleted accounts." if users_id else "No deleted accounts.")


# Export for callback.py
__all__ = [
    'handle_unmute_all',
    'handle_unban_all',
    'handle_kick_muted',
    'handle_kick_deleted'
]
