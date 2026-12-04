from motor.motor_asyncio import AsyncIOMotorClient
from info import (
    BOT_ID, ADMINS, DATABASE_NAME, DATA_DATABASE_URL, FILES_DATABASE_URL, 
    SECOND_FILES_DATABASE_URL, WELCOME_TEXT, LINK_MODE, TUTORIAL, 
    SHORTLINK_URL, SHORTLINK_API, SHORTLINK, FILE_CAPTION, WELCOME, 
    SPELL_CHECK, PROTECT_CONTENT, AUTO_DELETE, VERIFY_EXPIRE
)
import time
from datetime import datetime

# ============ MODULE LEVEL DATABASE CONNECTIONS ============
# These are used by ia_filterdb.py
data_db_client = AsyncIOMotorClient(DATA_DATABASE_URL)
data_db = data_db_client[DATABASE_NAME]

files_db_client = AsyncIOMotorClient(FILES_DATABASE_URL)
files_db = files_db_client[DATABASE_NAME]

second_files_db = None
if SECOND_FILES_DATABASE_URL:
    second_files_db_client = AsyncIOMotorClient(SECOND_FILES_DATABASE_URL)
    second_files_db = second_files_db_client[DATABASE_NAME]
# ===========================================================

class Database:
    default_setgs = {
        'file_secure': PROTECT_CONTENT,
        'spell_check': SPELL_CHECK,
        'auto_delete': AUTO_DELETE,
        'caption': FILE_CAPTION,
        'url': SHORTLINK_URL,
        'api': SHORTLINK_API,
        'shortlink': SHORTLINK,
        'tutorial': TUTORIAL,
        'links': LINK_MODE,
        'is_verify': False,
        'verify_type': 'normal',
        'force_sub_channels': [],
        'request_force_sub_channels': []
    }

    default_verify = {
        'is_verified': False,
        'verified_time': 0,
        'verify_token': "",
        'link': "",
        'expire_time': 0
    }
    
    default_prm = {
        'expire': '',
        'trial': False,
        'plan': '',
        'premium': False
    }

    def __init__(self):
        # Use module-level database connections
        self.data_db = data_db
        self.files_db = files_db
        
        # Collection pointers
        self.col = self.data_db.Users
        self.grp = self.data_db.Groups
        self.prm = self.data_db.Premiums
        self.req = self.data_db.Requests
        self.stg = self.data_db.Settings
        self.saved_channels = self.data_db.SavedChannels

        if SECOND_FILES_DATABASE_URL and second_files_db is not None:
            self.sec_files_db = second_files_db
        else:
            self.sec_files_db = None

    def new_user(self, id, name):
        return dict(
            id = id,
            name = name,
            ban_status=dict(
                is_banned=False,
                ban_reason="",
            ),
            verify_status=self.default_verify
        )

    def new_group(self, id, title):
        return dict(
            id = id,
            title = title,
            chat_status=dict(
                is_disabled=False,
                reason="",
            ),
            auto_filter=True
        )
    
    async def add_user(self, id, name):
        user = self.new_user(id, name)
        await self.col.insert_one(user)
    
    async def is_user_exist(self, id):
        user = await self.col.find_one({'id': int(id)})
        return bool(user)
    
    async def total_users_count(self):
        return await self.col.count_documents({})
    
    async def remove_ban(self, id):
        ban_status = dict(is_banned=False, ban_reason='')
        await self.col.update_one({'id': id}, {'$set': {'ban_status': ban_status}})
    
    async def ban_user(self, user_id, ban_reason="No Reason"):
        ban_status = dict(is_banned=True, ban_reason=ban_reason)
        await self.col.update_one({'id': user_id}, {'$set': {'ban_status': ban_status}})

    async def get_ban_status(self, id):
        default = dict(is_banned=False, ban_reason='')
        user = await self.col.find_one({'id': int(id)})
        if not user:
            return default
        return user.get('ban_status', default)

    async def get_all_users(self):
        return self.col.find({})
    
    async def delete_user(self, user_id):
        await self.col.delete_many({'id': int(user_id)})

    async def delete_chat(self, grp_id):
        await self.grp.delete_many({'id': int(grp_id)})

    async def find_join_req(self, id):
        return bool(await self.req.find_one({'id': id}))

    async def add_join_req(self, id):
        await self.req.insert_one({'id': id})

    async def del_join_req(self):
        await self.req.drop()

    async def get_banned(self):
        users = self.col.find({'ban_status.is_banned': True})
        chats = self.grp.find({'chat_status.is_disabled': True})
        b_chats = [chat['id'] async for chat in chats]
        b_users = [user['id'] async for user in users]
        return b_users, b_chats
    
    async def add_chat(self, chat, title):
        chat_obj = self.new_group(chat, title)
        await self.grp.insert_one(chat_obj)

    async def get_chat(self, chat):
        return await self.grp.find_one({'id': int(chat)})
    
    async def re_enable_chat(self, id):
        chat_status = dict(is_disabled=False, reason="")
        await self.grp.update_one({'id': int(id)}, {'$set': {'chat_status': chat_status}})
        
    async def update_settings(self, settings):
        await self.stg.update_one({'id': BOT_ID}, {'$set': {'settings': settings}}, upsert=True)      
    
    async def get_settings(self):
        res = await self.stg.find_one({'id': BOT_ID})
        if res and 'settings' in res:
            return res['settings']
        return self.default_setgs
    
    async def disable_chat(self, chat, reason="No Reason"):
        chat_status = dict(is_disabled=True, reason=reason)
        await self.grp.update_one({'id': int(chat)}, {'$set': {'chat_status': chat_status}})
    
    async def get_verify_status(self, user_id):
        user = await self.col.find_one({'id': int(user_id)})
        if user:
            info = user.get('verify_status', self.default_verify)
            if 'expire_time' not in info:
                expire_time = info.get('verified_time', 0) + VERIFY_EXPIRE
                info['expire_time'] = expire_time
            return info
        return self.default_verify
        
    async def update_verify_status(self, user_id, verify):
        await self.col.update_one({'id': int(user_id)}, {'$set': {'verify_status': verify}})
    
    async def total_chat_count(self):
        return await self.grp.count_documents({})
    
    async def get_all_chats(self):
        return self.grp.find({})
    
    async def get_files_db_size(self):
        res = await self.files_db.command("dbstats")
        return res['dataSize']
   
    async def get_second_files_db_size(self):
        if self.sec_files_db is not None:
            try:
                res = await self.sec_files_db.command("dbstats")
                return res['dataSize']
            except:
                return 0
        return 0
    
    async def get_data_db_size(self):
        res = await self.data_db.command("dbstats")
        return res['dataSize']
    
    async def get_all_chats_count(self):
        return await self.grp.count_documents({})
    
    async def get_plan(self, id):
        st = await self.prm.find_one({'id': id})
        if st:
            return st['status']
        return self.default_prm
    
    async def update_plan(self, id, data):
        if not await self.prm.find_one({'id': id}):
            await self.prm.insert_one({'id': id, 'status': data})
        else:
            await self.prm.update_one({'id': id}, {'$set': {'status': data}})

    async def get_premium_count(self):
        return await self.prm.count_documents({'status.premium': True})
    
    async def get_premium_users(self):
        return self.prm.find({})
    
    async def update_bot_sttgs(self, var, val):
        await self.stg.update_one({'id': BOT_ID}, {'$set': {var: val}}, upsert=True)

    async def get_bot_sttgs(self):
        res = await self.stg.find_one({'id': BOT_ID})
        return res if res else {}
    
    async def update_group_filter(self, chat_id, status):
        await self.grp.update_one({'id': int(chat_id)}, {'$set': {'auto_filter': status}})

    async def add_saved_channel(self, chat_id: int, title: str):
        """Add a channel to saved send list"""
        existing = await self.saved_channels.find_one({'chat_id': chat_id})
        if not existing:
            await self.saved_channels.insert_one({
                'chat_id': chat_id,
                'title': title,
                'added_at': datetime.now()
            })
            return True
        return False
    
    async def remove_saved_channel(self, chat_id: int):
        """Remove a channel from saved send list"""
        result = await self.saved_channels.delete_one({'chat_id': chat_id})
        return result.deleted_count > 0
    
    async def get_all_saved_channels(self):
        """Get all saved channels"""
        cursor = self.saved_channels.find({}).sort('added_at', -1)
        return await cursor.to_list(length=None)
    
    async def get_saved_channel(self, chat_id: int):
        """Get a specific saved channel"""
        return await self.saved_channels.find_one({'chat_id': chat_id})
    
    async def channel_exists(self, chat_id: int):
        """Check if channel exists in saved list"""
        return await self.saved_channels.find_one({'chat_id': chat_id}) is not None
    
    async def clear_all_saved_channels(self):
        """Clear all saved channels (admin use)"""
        result = await self.saved_channels.delete_many({})
        return result.deleted_count

    async def get_force_sub_channels(self):
        """Get list of force subscribe channel IDs"""
        stg = await self.get_bot_sttgs()
        channels = stg.get('force_sub_channels', [])
        if isinstance(channels, str):
            channels = channels.split() if channels else []
        return channels
    
    async def add_force_sub_chat(self, chat_id, chat_title, chat_type="channel"):
        """Add a chat to force subscribe list"""
        channels = await self.get_force_sub_channels()
        if chat_id not in channels:
            channels.append(chat_id)
            await self.update_bot_sttgs('force_sub_channels', channels)
            
            force_chats = await self.get_bot_sttgs()
            force_info = force_chats.get('force_sub_info', {})
            force_info[str(chat_id)] = {'title': chat_title, 'type': chat_type}
            await self.update_bot_sttgs('force_sub_info', force_info)
            return True
        return False
    
    async def remove_force_sub_chat(self, chat_id):
        """Remove a chat from force subscribe list"""
        channels = await self.get_force_sub_channels()
        if chat_id in channels:
            channels.remove(chat_id)
            await self.update_bot_sttgs('force_sub_channels', channels)
            
            force_chats = await self.get_bot_sttgs()
            force_info = force_chats.get('force_sub_info', {})
            force_info.pop(str(chat_id), None)
            await self.update_bot_sttgs('force_sub_info', force_info)
            return True
        return False
    
    async def get_request_force_sub_channels(self):
        """Get list of request force subscribe channel IDs"""
        stg = await self.get_bot_sttgs()
        channels = stg.get('request_force_sub_channels', [])
        if isinstance(channels, str):
            channels = channels.split() if channels else []
        return channels
    
    async def add_request_force_sub_chat(self, chat_id, chat_title, chat_type="channel"):
        """Add a chat to request force subscribe list"""
        channels = await self.get_request_force_sub_channels()
        if chat_id not in channels:
            channels.append(chat_id)
            await self.update_bot_sttgs('request_force_sub_channels', channels)
            
            force_chats = await self.get_bot_sttgs()
            req_info = force_chats.get('request_force_sub_info', {})
            req_info[str(chat_id)] = {'title': chat_title, 'type': chat_type}
            await self.update_bot_sttgs('request_force_sub_info', req_info)
            return True
        return False
    
    async def remove_request_force_sub_chat(self, chat_id):
        """Remove a chat from request force subscribe list"""
        channels = await self.get_request_force_sub_channels()
        if chat_id in channels:
            channels.remove(chat_id)
            await self.update_bot_sttgs('request_force_sub_channels', channels)
            
            force_chats = await self.get_bot_sttgs()
            req_info = force_chats.get('request_force_sub_info', {})
            req_info.pop(str(chat_id), None)
            await self.update_bot_sttgs('request_force_sub_info', req_info)
            return True
        return False

# Simple instantiation
db = Database()
