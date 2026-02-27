from loguru import logger
from datetime import datetime

from database import save_message
from models import IncomingMessage
from maxapi import Bot
import app_config

# dp будет передан через main.py

async def handle_message(event, dp):
    """
    Обработчик входящих сообщений для MAX.
    Извлекает данные из правильной структуры объекта.
    """
    # Получаем ID чата из recipient.chat_id
    chat_id = event.message.recipient.chat_id

    # Данные отправителя
    user_id = event.from_user.user_id
    user_name = event.from_user.first_name
    user_surname = event.from_user.last_name

    # Получаем название чата
    try:
        chat = await dp.bot.get_chat_by_id(chat_id)
        chat_name = chat.title
        if chat_name is None or chat_name.strip() == "":
            chat_name = f"{user_name} {user_surname}"
    except Exception as e:
        logger.error(f"Не удалось получить название чата {chat_id}: {e}")
        chat_name = f"{user_name} {user_surname}"

    # Получаем ID сообщения из body.mid (это строка)
    message_id = event.message.body.mid

    # Данные отправителя
    user_id = event.from_user.user_id
    user_name = event.from_user.first_name

    # Текст сообщения
    text = event.message.body.text or ""
    timestamp = datetime.now()

    # Логируем для проверки
    logger.info(f"Получено сообщение: chat={chat_id} ({chat_name}), user={user_name}, text={text}, msg_id={message_id}")

    # Создаем модель данных (теперь message_id - строка)
    msg_data = IncomingMessage(
        message_id=message_id,
        chat_id=chat_id,
        user_id=user_id,
        user_name=user_name,
        text=text,
        timestamp=timestamp
    )
    # Добавляем название чата в данные сообщения
    msg_data_dict = msg_data.dict()
    msg_data_dict['chat_name'] = chat_name

    # Сохраняем в БД
    await save_message(msg_data_dict)
    logger.info(f"Сохранено сообщение {message_id} от {user_name} в чат {chat_name} ({chat_id})")
