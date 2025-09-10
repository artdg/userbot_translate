import os
import json
import re
import asyncio
import logging
from logging.handlers import TimedRotatingFileHandler

from telethon import TelegramClient, events, errors
from deep_translator import GoogleTranslator

# КОНФИГ
with open('config.json', 'r', encoding='utf-8') as f:
    cfg = json.load(f)

API_ID = int(cfg['api_id'])
API_HASH = cfg['api_hash']
BOT_TOKEN = cfg['bot_token']

SOURCE = cfg['source_channel']
targets = cfg['targets']

# ШАБЛОН "1 MIN BUY/SELL"
SIGNAL_RE = re.compile(r'^\s*\d+\s*MIN\s+(BUY|SELL)\s*$', re.IGNORECASE)

# ЛОГИРОВАНИЕ
os.makedirs('logs', exist_ok=True)

logger = logging.getLogger('signal_bot')
logger.setLevel(logging.INFO)

# ХРАНЕНИЕ ЛОГОВ
file_handler = TimedRotatingFileHandler(
    filename='logs/bot.log', when='midnight', backupCount=7, encoding='utf-8'
)
file_handler.setFormatter(logging.Formatter(
    '%(asctime)s | %(levelname)s | %(message)s'
))

console_handler = logging.StreamHandler()
console_handler.setFormatter(logging.Formatter(
    '%(asctime)s | %(levelname)s | %(message)s'
))

logger.addHandler(file_handler)
logger.addHandler(console_handler)

# TELETHON
client = TelegramClient('bot_session', API_ID, API_HASH).start(bot_token=BOT_TOKEN)

# ХЕЛПЕРЫ
def _translate_sync(text: str, target_lang: str) -> str:
    return GoogleTranslator(source='auto', target=target_lang).translate(text)

async def translate_async(text: str, target_lang: str) -> str:
    return await asyncio.to_thread(_translate_sync, text, target_lang)

async def safe_send_file(chat_id, photo, caption: str, lang_tag: str, msg_id: int) -> bool:
    try:
        await client.send_file(chat_id, photo, caption=caption)
        logger.info(f'ОТПРАВЛЕН | to={chat_id} | lang={lang_tag} | msg_id={msg_id} | caption="{caption}"')
        return True

    except errors.ChatAdminRequiredError:
        logger.warning(f'ОШИБКА ПРАВ | to={chat_id} | msg_id={msg_id} | нужны админ-права для бота')

    except errors.FloodWaitError as e:
        logger.warning(f'ФЛУД | to={chat_id} | msg_id={msg_id} | wait={e.seconds}s')

    except (ValueError, errors.ChannelInvalidError, errors.ChannelPrivateError):
        logger.warning(f'ОШИБКА КАНАЛА | to={chat_id} | msg_id={msg_id} | канал недоступен или бот не состоит в нём')

    except Exception as e:
        logger.exception(f'ОШИБКА ОБРАБОТЧИКА | to={chat_id} | msg_id={msg_id} | {e}')

    return False

# ОБРАБОТЧИК
@client.on(events.NewMessage(chats=SOURCE))
async def handler(event):
    try:
        if not event.photo:
            return

        caption = (getattr(event.message, 'message', None) or event.raw_text or '').strip()
        if not caption:
            logger.debug(f'ПРОПУСК | no caption | chat_id={event.chat_id} | msg_id={event.id}')
            return

        if not SIGNAL_RE.match(caption):
            logger.debug(f'ПРОПУСК | not a signal | chat_id={event.chat_id} | msg_id={event.id} | caption="{caption}"')
            return

        logger.info(f'ПОЛУЧЕН | src={event.chat_id} | msg_id={event.id} | caption="{caption}"')

        tasks = []
        for target in cfg['targets']:
            ch_id = target['channel']
            lang = target['lang']

            if lang == 'orig':
                await safe_send_file(ch_id, event.photo, caption, lang, event.id)
            else:
                translated_text = await translate_async(caption, lang)
                await safe_send_file(ch_id, event.photo, translated_text, lang, event.id)

    except Exception as e:
        logger.exception(f'HANDLER ERR | src={event.chat_id} | msg_id={getattr(event, "id", None)} | {e}')

# ЗАПУСК
if __name__ == '__main__':
    logger.info('Бот запущен. Читает сигналы...')
    try:
        client.run_until_disconnected()
    except KeyboardInterrupt:
        logger.info('Бот остановлен пользователем.')
    except Exception as e:
        logger.exception(f'FATAL ERR | {e}')