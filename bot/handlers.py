from loguru import logger
from datetime import datetime

from database import save_message
from models import IncomingMessage
import app_config

async def handle_message(event):
    """
    Обработчик входящих сообщений для MAX.
    Извлекает данные из правильной структуры объекта.
    """
    # Получаем ID чата из recipient.chat_id
    chat_id = event.message.recipient.chat_id

    # Получаем ID сообщения из body.mid (это строка)
    message_id = event.message.body.mid

    # Данные отправителя
    user_id = event.from_user.user_id
    user_name = event.from_user.first_name

    # Текст сообщения
    text = event.message.body.text or ""
    timestamp = datetime.now()

    # Логируем для проверки
    logger.info(f"Получено сообщение: chat={chat_id}, user={user_name}, text={text}, msg_id={message_id}")

    # Создаем модель данных (теперь message_id - строка)
    msg_data = IncomingMessage(
        message_id=message_id,
        chat_id=chat_id,
        user_id=user_id,
        user_name=user_name,
        text=text,
        timestamp=timestamp
    )

    # Сохраняем в БД
    await save_message(msg_data.dict())
    logger.info(f"Сохранено сообщение {message_id} от {user_name} в чат {chat_id}")