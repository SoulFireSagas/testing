# plugins/channel.py
import asyncio
import logging

from pyrogram import Client, filters
from pyrogram.types import Message

import config
from database.forward_db import forward_db
from database.ia_filterdb import DUPLICATE, SAVED, filedb
from utils import get_media, should_index, temp

logger = logging.getLogger(__name__)
_live_lock = asyncio.Lock()


def _is_monitored_channel(message: Message) -> bool:
    if not message.chat:
        return False
    return int(message.chat.id) in set(temp.CHANNELS)


@Client.on_message(filters.channel & (filters.video | filters.document | filters.audio))
async def live_channel_index(client: Client, message: Message):
    if not _is_monitored_channel(message):
        return
    chat_id = int(message.chat.id)
    msg_id = int(message.id)

    live = await forward_db.get_live_job(chat_id)
    last_saved = int(live.get("last_message_id", 0)) if live else 0
    index_doc = await forward_db.get_index_job(chat_id, "top_to_bottom")
    index_last = int(index_doc.get("current_id") or 0) if index_doc else 0
    known_good = max(last_saved, index_last)
    gap = msg_id - known_good
    if gap > config.LIVE_GAP_WARN:
        try:
            await client.send_message(
                config.OWNER,
                f"⚠️ Live gap on `{chat_id}`: known-good `{known_good}`, new msg `{msg_id}` "
                f"(gap `{gap}` > {config.LIVE_GAP_WARN}).\n"
                f"Use `/aindex {chat_id} {known_good + 1} {msg_id - 1}` to fill. "
                f"Live indexing continues."
            )
        except Exception:
            pass

    media = get_media(message)
    if not should_index(media):
        return
    async with _live_lock:
        try:
            _, status = await filedb.save_file(media)
            await forward_db.save_live_job(chat_id, msg_id)
            if status == SAVED:
                logger.info(f"Live indexed {chat_id} msg={msg_id}")
            elif status == DUPLICATE:
                logger.debug(f"Live duplicate {chat_id} msg={msg_id}")
        except Exception as e:
            logger.error(f"Live index error {chat_id} msg={msg_id}: {e}")
