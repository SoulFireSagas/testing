# database/ia_filterdb.py - Complete fixed version

import logging
from struct import pack
import re
import base64
import asyncio
import time
import PTN
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import TEXT, ASCENDING
from pymongo.errors import DuplicateKeyError, OperationFailure
from pyrogram.file_id import FileId
from database.users_chats_db import data_db
from info import USE_CAPTION_FILTER, FILES_DATABASE_URL, SECOND_FILES_DATABASE_URL, DATABASE_NAME, COLLECTION_NAME, MAX_BTN, MAX_SEARCH_RESULTS
from utils import send_update

logger = logging.getLogger(__name__)

# Database setup
client = AsyncIOMotorClient(FILES_DATABASE_URL)
db = client[DATABASE_NAME]
collection = db[COLLECTION_NAME]

second_client = None
second_db = None
second_collection = None

if SECOND_FILES_DATABASE_URL:
    second_client = AsyncIOMotorClient(SECOND_FILES_DATABASE_URL)
    second_db = second_client[DATABASE_NAME]
    second_collection = second_db[COLLECTION_NAME]

updates_collection = data_db['notified_media']


async def init_indexes():
    try:
        await updates_collection.create_index([("title", ASCENDING), ("year", ASCENDING)], unique=True, name="title_year_unique")
        logger.info("✅ Updates collection indexes created/verified.")
    except OperationFailure as e:
        if e.code == 85:
            logger.warning("⚠️ Updates index conflict detected. Dropping and recreating...")
            await updates_collection.drop_indexes()
            await updates_collection.create_index([("title", ASCENDING), ("year", ASCENDING)],unique=True,name="title_year_unique")
            logger.info("✅ Updates collection indexes recreated successfully.")
        else:
            logger.exception(e)
            logger.warning("Updates collection setup failed, but bot will continue.")

    try:
        await collection.create_index([("file_name", TEXT), ("caption", TEXT)], name="file_name_caption_text")
        await collection.create_index([("created_at", ASCENDING)])
        await collection.create_index([("created_at", -1)])
        logger.info("✅ Primary database indexes created successfully")
    except OperationFailure as e:
        if 'quota' in str(e).lower():
            if not SECOND_FILES_DATABASE_URL:
                logger.error('❌ Your FILES_DATABASE_URL quota is full, add SECOND_FILES_DATABASE_URL')
            else:
                logger.info('⚠️ FILES_DATABASE_URL quota is full, using SECOND_FILES_DATABASE_URL')
        elif e.code == 85:  # IndexOptionsConflict
            logger.warning("⚠️ Index conflict detected. Dropping and recreating indexes...")
            try:
                await collection.drop_indexes()
                await collection.create_index([("file_name", TEXT), ("caption", TEXT)], name="file_name_caption_text")
                await collection.create_index([("created_at", ASCENDING)])
                await collection.create_index([("created_at", -1)])
                logger.info("✅ Indexes recreated successfully")
            except Exception as ex:
                logger.error(f"Failed to recreate indexes: {ex}")
        else:
            logger.exception(e)

    # Initialize second database indexes
    if SECOND_FILES_DATABASE_URL and second_collection is not None:
        try:
            await second_collection.create_index(
                [("file_name", TEXT), ("caption", TEXT)], 
                name="file_name_caption_text"
            )
            await second_collection.create_index([("created_at", ASCENDING)])
            await second_collection.create_index([("created_at", -1)])
            logger.info("✅ Secondary database indexes created successfully")
        except OperationFailure as e:
            if e.code == 85:
                logger.warning("⚠️ Secondary DB index conflict. Recreating...")
                try:
                    await second_collection.drop_indexes()
                    await second_collection.create_index([("file_name", TEXT), ("caption", TEXT)], name="file_name_caption_text")
                    await second_collection.create_index([("created_at", ASCENDING)])
                    await second_collection.create_index([("created_at", -1)])
                    logger.info("✅ Secondary database indexes recreated successfully")
                except Exception as ex:
                    logger.error(f"Failed to recreate secondary indexes: {ex}")
            else:
                logger.exception(e)


async def setup_database():
    """Setup database connections and indexes"""
    logger.info("🚀 Setting up database...")
    await init_indexes()
    logger.info("✅ Database setup complete!")


async def second_db_count_documents():
    """Get total documents in secondary database"""
    if second_collection is None:
        return 0
    return await second_collection.count_documents({})


async def db_count_documents():
    """Get total documents in primary database"""
    return await collection.count_documents({})


async def trigger_update_if_new(title, year, filename=None):
    """Check if movie is new and send notification"""
    if not title:
        return
    
    normalized_title = str(title).strip().lower()
    try:
        # Check if already exists
        existing = await updates_collection.find_one({
            "title": normalized_title,
            "year": year
        })
        
        if existing:
            return
        
        # Insert new record
        await updates_collection.insert_one({
            "title": normalized_title,
            "year": year
        })
        
        await send_update(title, year, filename)
        
    except DuplicateKeyError:
        logger.warning(f"⚠️ DuplicateKeyError for: {title} ({year})")
        pass
    except Exception as e:
        logger.error(f"❌ Error in trigger_update_if_new: {e}")
        import traceback
        traceback.print_exc()


async def save_file(media):
    """Save file to database with parsing for notifications"""
    file_id = unpack_new_file_id(media.file_id)
    file_name = re.sub(r"@\w+|(_|\-|\.|\+)", " ", str(media.file_name))
    file_caption = re.sub(r"@\w+|(_|\-|\.|\+)", " ", str(media.caption)) if media.caption else ""
    
    document = {
        '_id': file_id,
        'file_name': file_name,
        'file_size': media.file_size,
        'caption': file_caption,
        'created_at': time.time()
    }
    
    # Parse title and year from filename using PTN
    data = PTN.parse(file_name)
    title = data.get('title')
    year = data.get('year')
    
    logger.info(f"📊 PTN parsed: title='{title}', year='{year}' from '{file_name[:50]}'")
    
    try:
        await collection.insert_one(document)
        logger.info(f'✅ Saved - {file_name[:50]}...')
        
        # Pass file_name to trigger_update_if_new for series detection
        await trigger_update_if_new(title, year, file_name)
        
        return True, 0  # Success
        
    except DuplicateKeyError:
        logger.warning(f'⚠️ Already Saved - {file_name[:50]}...')
        return False, 0  # Duplicate
        
    except OperationFailure as e:
        if SECOND_FILES_DATABASE_URL and second_collection is not None:
            try:
                await second_collection.insert_one(document)
                logger.info(f'✅ Saved to 2nd db - {file_name[:50]}...')
                await trigger_update_if_new(title, year, file_name)
                return True, 0  # Success
            except DuplicateKeyError:
                logger.warning(f'⚠️ Already Saved in 2nd db - {file_name[:50]}...')
                return False, 0  # Duplicate
        else:
            logger.error(f'❌ Failed to save - {file_name[:50]}... Error: {e}')
            return False, 1  # Error


async def get_search_results(query, max_results=MAX_BTN, offset=0, lang=None, qual=None, 
                            episode=None, season=None, fast=False, return_time=False):
    """
    Get paginated search results - CLEAN VERSION without aliases
    """
    started_at = time.perf_counter()
    query = str(query).strip()
    offset = max(int(offset or 0), 0)
    max_results = max(int(max_results or 0), 0)
    
    if max_results == 0:
        return [], '', 0

    # Build regex pattern
    modified_query = re.sub(r'[\(\[](\d{4})[\)\]]', r'\1', query)
    
    if not modified_query:
        raw_pattern = '.'
    elif ' ' not in modified_query:
        raw_pattern = r'(\b|[\.\+\-_])' + re.escape(modified_query) + r'(\b|[\.\+\-_])'
    else:
        raw_pattern = modified_query.replace(' ', r'.*[\s\.\+\-_]')
    
    try:
        regex = re.compile(raw_pattern, flags=re.IGNORECASE)
    except:
        regex = modified_query

    # Build filter conditions
    conditions = []
    
    if USE_CAPTION_FILTER:
        conditions.append({'$or': [{'file_name': regex}, {'caption': regex}]})
    else:
        conditions.append({'file_name': regex})

    # SIMPLE Language filter - NO ALIASES needed!
    if lang and lang != "All":
        lang_pattern = re.compile(r'\b' + re.escape(lang.lower()) + r'\b', flags=re.IGNORECASE)
        conditions.append({'file_name': lang_pattern})
    
    # SIMPLE Quality filter
    if qual and qual != "All":
        qual_pattern = re.compile(qual.lower(), flags=re.IGNORECASE)
        if USE_CAPTION_FILTER:
            conditions.append({'$or': [{'file_name': qual_pattern}, {'caption': qual_pattern}]})
        else:
            conditions.append({'file_name': qual_pattern})
    
    # Combine conditions
    if len(conditions) > 1:
        filter_query = {'$and': conditions}
    elif len(conditions) == 1:
        filter_query = conditions[0]
    else:
        filter_query = {}

    # Get total count
    total_results = await collection.count_documents(filter_query)
    if SECOND_FILES_DATABASE_URL and second_collection is not None:
        total_results += await second_collection.count_documents(filter_query)
    
    # Get results for current page
    cursor = collection.find(filter_query).sort('created_at', -1).skip(offset).limit(max_results)
    results = await cursor.to_list(length=max_results)
    
    # Get results from second database if needed
    if SECOND_FILES_DATABASE_URL and second_collection is not None:
        if len(results) < max_results:
            remaining = max_results - len(results)
            first_db_count = await collection.count_documents(filter_query)
            
            if offset >= first_db_count:
                sec_offset = offset - first_db_count
                cursor2 = second_collection.find(filter_query).sort('created_at', -1).skip(sec_offset).limit(remaining)
                results2 = await cursor2.to_list(length=remaining)
                results.extend(results2)
            else:
                cursor2 = second_collection.find(filter_query).sort('created_at', -1).limit(remaining)
                results2 = await cursor2.to_list(length=remaining)
                results.extend(results2)
    
    # Calculate next offset
    next_offset = offset + max_results
    if next_offset >= total_results:
        next_offset = ''
    
    return results, next_offset, total_results


async def get_all_search_results(query):
    """
    Get ALL matching files using TEXT INDEX for fast searching.
    Used by pm_filter.py for in-memory filtering (language/quality).
    This is 5-10x faster than regex search!
    """
    query = str(query).strip()
    
    if not query:
        # Return recent files if no query
        recent_limit = MAX_SEARCH_RESULTS
        results = []
        
        if recent_limit == 0:
            # Unlimited - get all
            cursor = collection.find({}).sort("created_at", -1)
            docs = await cursor.to_list(length=None)
            results.extend(docs)
        else:
            # Limited
            cursor = collection.find({}).sort("created_at", -1).limit(recent_limit)
            docs = await cursor.to_list(length=recent_limit)
            results.extend(docs)
        
        # Also handle second database similarly
        if SECOND_FILES_DATABASE_URL and second_collection is not None:
            if recent_limit == 0:
                cursor2 = second_collection.find({}).sort("created_at", -1)
                docs2 = await cursor2.to_list(length=None)
                results.extend(docs2)
            else:
                remaining = max(0, recent_limit - len(results))
                if remaining > 0:
                    cursor2 = second_collection.find({}).sort("created_at", -1).limit(remaining)
                    docs2 = await cursor2.to_list(length=remaining)
                    results.extend(docs2)
        
        return results

    # Clean query for text search (remove special characters)
    search_terms = re.sub(r'[^\w\s]', ' ', query).strip()
    
    try:
        # Use TEXT INDEX for fast searching
        cursor = collection.find(
            {"$text": {"$search": search_terms}},
            {"score": {"$meta": "textScore"}}
        ).sort([("score", {"$meta": "textScore"}), ("created_at", -1)])
        
        results = await cursor.to_list(length=None)
        
    except Exception as e:
        # Fallback to regex if text search fails
        logger.warning(f"⚠️ Text search failed, falling back to regex: {e}")
        
        # Build regex pattern
        if ' ' not in query:
            raw_pattern = r'(\b|[\.\+\-_])' + re.escape(query) + r'(\b|[\.\+\-_])'
        else:
            raw_pattern = query.replace(' ', r'.*[\s\.\+\-_]')
        
        try:
            regex = re.compile(raw_pattern, flags=re.IGNORECASE)
        except:
            regex = query
        
        cursor = collection.find({'file_name': regex}).sort('created_at', -1)
        results = await cursor.to_list(length=None)
    
    # Get results from second database
    if SECOND_FILES_DATABASE_URL and second_collection is not None:
        try:
            cursor2 = second_collection.find(
                {"$text": {"$search": search_terms}},
                {"score": {"$meta": "textScore"}}
            ).sort([("score", {"$meta": "textScore"}), ("created_at", -1)])
            results2 = await cursor2.to_list(length=None)
            results.extend(results2)
        except:
            # Fallback to regex for second DB
            if ' ' not in query:
                raw_pattern = r'(\b|[\.\+\-_])' + re.escape(query) + r'(\b|[\.\+\-_])'
            else:
                raw_pattern = query.replace(' ', r'.*[\s\.\+\-_]')
            
            try:
                regex = re.compile(raw_pattern, flags=re.IGNORECASE)
            except:
                regex = query
            
            cursor2 = second_collection.find({'file_name': regex}).sort('created_at', -1)
            results2 = await cursor2.to_list(length=None)
            results.extend(results2)
    
    return results


async def delete_files(query):
    """Delete files matching query from both databases"""
    query = query.strip()
    if not query:
        raw_pattern = '.'
    elif ' ' not in query:
        raw_pattern = r'(\b|[\.\+\-_])' + re.escape(query) + r'(\b|[\.\+\-_])'
    else:
        raw_pattern = query.replace(' ', r'.*[\s\.\+\-_]')
    
    try:
        regex = re.compile(raw_pattern, flags=re.IGNORECASE)
    except:
        regex = query
        
    filter_query = {'file_name': regex}
    
    result1 = await collection.delete_many(filter_query)
    total_deleted = result1.deleted_count
    
    if SECOND_FILES_DATABASE_URL and second_collection is not None:
        result2 = await second_collection.delete_many(filter_query)
        total_deleted += result2.deleted_count
    
    if total_deleted:
        logger.info(f"🗑️ Deleted {total_deleted} files matching: {query}")
    
    return total_deleted


async def get_file_details(file_id):
    """Get file details by ID from either database"""
    file_details = await collection.find_one({'_id': file_id})
    if not file_details and SECOND_FILES_DATABASE_URL and second_collection is not None:
        file_details = await second_collection.find_one({'_id': file_id})
    return file_details


def encode_file_id(s: bytes) -> str:
    """Encode file ID for storage"""
    r = b""
    n = 0
    for i in s + bytes([22]) + bytes([4]):
        if i == 0:
            n += 1
        else:
            if n:
                r += b"\x00" + bytes([n])
                n = 0
            r += bytes([i])
    return base64.urlsafe_b64encode(r).decode().rstrip("=")


def unpack_new_file_id(new_file_id):
    """Decode Telegram file ID to get actual file ID"""
    decoded = FileId.decode(new_file_id)
    file_id = encode_file_id(
        pack(
            "<iiqq",
            int(decoded.file_type),
            decoded.dc_id,
            decoded.media_id,
            decoded.access_hash
        )
    )
    return file_id


# Export for other modules
__all__ = [
    'setup_database',
    'save_file',
    'get_search_results',
    'get_all_search_results',
    'delete_files',
    'get_file_details',
    'db_count_documents',
    'second_db_count_documents',
    'init_indexes'
]
