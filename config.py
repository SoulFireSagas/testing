import re
from os import environ
import os
from Script import script
import logging

logger = logging.getLogger(__name__)

def is_enabled(type, value):
    data = environ.get(type, str(value))
    if data.lower() in ["true", "yes", "1", "enable", "y"]:
        return True
    elif data.lower() in ["false", "no", "0", "disable", "n"]:
        return False
    else:
        logger.error(f'{type} is invalid, exiting now')
        exit()

def is_valid_ip(ip):
    ip_pattern = r'\b(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b'
    return re.match(ip_pattern, ip) is not None

# Bot information
API_ID = environ.get('API_ID', '')
if len(API_ID) == 0:
    logger.error('API_ID is missing, exiting now')
    exit()
else:
    API_ID = int(API_ID)
API_HASH = environ.get('API_HASH', '')
if len(API_HASH) == 0:
    logger.error('API_HASH is missing, exiting now')
    exit()
BOT_TOKEN = environ.get('BOT_TOKEN', '')
if len(BOT_TOKEN) == 0:
    logger.error('BOT_TOKEN is missing, exiting now')
    exit()
BOT_ID = BOT_TOKEN.split(":")[0]
PORT = int(environ.get('PORT', '8080'))

# Bot Admins
ADMINS = environ.get('ADMINS', '')
if len(ADMINS) == 0:
    logger.error('ADMINS is missing, exiting now')
    exit()
else:
    ADMINS = [int(admins) for admins in ADMINS.split()]

# Channels
INDEX_CHANNELS = [int(index_channels) if index_channels.startswith("-") else index_channels for index_channels in environ.get('INDEX_CHANNELS', '').split()]
if len(INDEX_CHANNELS) == 0:
    logger.info('INDEX_CHANNELS is empty')
LOG_CHANNEL = environ.get('LOG_CHANNEL', '')
if len(LOG_CHANNEL) == 0:
    logger.error('LOG_CHANNEL is missing, exiting now')
    exit()
else:
    LOG_CHANNEL = int(LOG_CHANNEL)
    
#update send to the channel
UPDATES_SEND_CHANNELS = environ.get('UPDATES_SEND_CHANNELS', '')
if len(UPDATES_SEND_CHANNELS) == 0:
    logger.info('UPDATES_SEND_CHANNELS is missing, updates will not be sent')
    UPDATES_SEND_CHANNELS = []
else:
    UPDATES_SEND_CHANNELS = [int(ch.strip()) for ch in UPDATES_SEND_CHANNELS.split() if ch.strip()]
    logger.info(f'Updates will be sent to {len(UPDATES_SEND_CHANNELS)} channel(s)')
    
# support group
SUPPORT_GROUP = environ.get('SUPPORT_GROUP', '')
if len(SUPPORT_GROUP) == 0:
    logger.error('SUPPORT_GROUP is missing, exiting now')
    exit()
else:
    SUPPORT_GROUP = int(SUPPORT_GROUP)

# MongoDB information
DATA_DATABASE_URL = environ.get('DATA_DATABASE_URL', "")
if len(DATA_DATABASE_URL) == 0:
    logger.error('DATA_DATABASE_URL is missing, exiting now')
    exit()
FILES_DATABASE_URL = environ.get('FILES_DATABASE_URL', "")
if len(FILES_DATABASE_URL) == 0:
    logger.error('FILES_DATABASE_URL is missing, exiting now')
    exit()
SECOND_FILES_DATABASE_URL = environ.get('SECOND_FILES_DATABASE_URL', "")
if len(SECOND_FILES_DATABASE_URL) == 0:
    logger.info('SECOND_FILES_DATABASE_URL is empty')
DATABASE_NAME = environ.get('DATABASE_NAME', "")
COLLECTION_NAME = environ.get('COLLECTION_NAME', 'Movie-Collection')

# Links
SUPPORT_LINK = environ.get('SUPPORT_LINK', '')
UPDATES_LINK = environ.get('UPDATES_LINK', '')
FILMS_LINK = environ.get('FILMS_LINK', '')
TUTORIAL = environ.get("TUTORIAL", "")
VERIFY_TUTORIAL = environ.get("VERIFY_TUTORIAL", "")
PLAN_LINK = environ.get('PLAN_LINK', '')
UPDATE_CHANNEL_URL = environ.get('UPDATE_CHANNEL_URL', '')

# Bot settings
TIME_ZONE = environ.get('TIME_ZONE', 'Asia/Kolkata') # Replace your time zone
DELETE_TIME = int(environ.get('DELETE_TIME', 300)) # Add time in seconds
CACHE_TIME = int(environ.get('CACHE_TIME', 300))
MAX_SEARCH_RESULTS = int(environ.get('MAX_SEARCH_RESULTS', 500))
MAX_BTN = int(environ.get('MAX_BTN', 10))
LANGUAGES = [languages.capitalize() for languages in environ.get('LANGUAGES', 'Hindi English Telugu Tamil Kannada Malayalam Marathi Punjabi').split()]
QUALITY = [quality.lower() for quality in environ.get('QUALITY', '144p 360p 480p 720p 1080p 2160p').split()]
FILE_CAPTION = environ.get("FILE_CAPTION", script.FILE_CAPTION)
SHORTLINK_URL = environ.get("SHORTLINK_URL", "")
SHORTLINK_API = environ.get("SHORTLINK_API", "")
VERIFY_EXPIRE = int(environ.get('VERIFY_EXPIRE', 28800)) # Add time in seconds
WELCOME_TEXT = environ.get("WELCOME_TEXT", script.WELCOME_TEXT)
INDEX_EXTENSIONS = [extensions.lower() for extensions in environ.get('INDEX_EXTENSIONS', 'mp4 mkv').split()]
PM_FILE_DELETE_TIME = int(environ.get('PM_FILE_DELETE_TIME', '300'))
LONG_IMDB_DESCRIPTION = is_enabled("LONG_IMDB_DESCRIPTION", False)


FILE_URIS = ["mongodb+srv://...", "mongodb+srv://..."]
FILE_DB_NAME = "YourDBName"
FILE_COLLECTION_NAME = "YourCollection"
DB_SIZE_LIMIT_MB = 450
SIZE_CHECK_INTERVAL = 300
MAX_RESULTS = 500
LIVE_GAP_WARN = 50
MIN_FILE_SIZE_MB = 0
ALLOWED_EXTENSIONS = {
    "mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg",
    "ts", "m2ts", "3gp", "ogv", "vob", "divx", "rmvb",
}
BLOCKED_EXTENSIONS = {
    "aria2", "qb", "!qb", "html", "htm", "jpg", "jpeg", "png", "js", "txt",
    "srt", "nfo", "webp", "m4a", "exe", "iso", "rar", "zip", "inf", "mp3",
    "pdf", "url", "tiff", "tif", "dat", "bundle", "hash", "json", "xml",
    "bin", "ini", "dll", "config", "extension", "extenstion",
}

# boolean settings
USE_CAPTION_FILTER = is_enabled('USE_CAPTION_FILTER', True)
IS_VERIFY = is_enabled('IS_VERIFY', False)
AUTO_DELETE = is_enabled('AUTO_DELETE', True)
WELCOME = is_enabled('WELCOME', False)
PROTECT_CONTENT = is_enabled('PROTECT_CONTENT', False)
LONG_IMDB_DESCRIPTION = is_enabled("LONG_IMDB_DESCRIPTION", False)
LINK_MODE = is_enabled("LINK_MODE", True)
IMDB = is_enabled('IMDB', False)
SPELL_CHECK = is_enabled("SPELL_CHECK", True)
SHORTLINK = is_enabled('SHORTLINK', False)


# for Premium 
IS_PREMIUM = is_enabled('IS_PREMIUM', True)

# TMDB API setup
TMDB_API_KEY = environ.get("TMDB_API_KEY", "") # Get API key from here - https://www.themoviedb.org/settings/api
if not TMDB_API_KEY or TMDB_API_KEY == "":
    TMDB_API_KEY = None
    logger.info('⚠️ TMDB_API_KEY is missing - Spell check suggestions will not work')
else:
    logger.info('✅ TMDB_API_KEY loaded successfully')
