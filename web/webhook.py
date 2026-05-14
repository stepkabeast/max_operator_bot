from fastapi import APIRouter, Request, HTTPException, Query
from loguru import logger
from maxapi.types import MessageCreated, BotStarted

# Создаем отдельный роутер для вебхука
webhook_router = APIRouter()

@webhook_router.post("/webhook")
async def webhook_handler(request: Request):
    """
    Обработчик вебхука для Telegram бота
    """
    try:
        # Получаем данные из запроса
        payload = await request.json()
        logger.debug(f"Webhook received payload: {payload}")
        
        # Получаем бота через зависимость
        bot = request.app.state.bot
        
        # Обрабатываем обновление через диспетчер
        await bot.dp.process_update(payload)
        
        # Дополнительная обработка сообщений
        update_type = payload.get('update_type')
        
        if update_type == 'message_created':
            event = MessageCreated.model_validate(payload)
            # Получаем последние сообщения из чата
            chat_id = event.message.recipient.chat_id
            messages_obj = await bot.get_messages(chat_id=chat_id, count=50)
            
            # Логируем получение сообщений
            if hasattr(messages_obj, 'messages'):
                logger.info(f"Получено {len(messages_obj.messages)} сообщений из чата {chat_id}")
            
        elif update_type == 'bot_started':
            event = BotStarted.model_validate(payload)
            logger.info(f"Бот запущен пользователем {event.from_user.first_name}")

        return {"status": "ok"}
        
    except Exception as e:
        logger.error(f"Error processing webhook: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")
