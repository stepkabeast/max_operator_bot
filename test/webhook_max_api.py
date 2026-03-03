import asyncio
from fastapi import FastAPI, Request, HTTPException, Query
from maxapi import Bot, Dispatcher
from maxapi.types import MessageCreated, BotStarted
import uvicorn

# Настройки
BOT_TOKEN = "f9LHodD0cOLKCuyz2cYhO6dId7th-pGyF-hF9dqcLPQtTJDpy4TP_o7N4dLQRMKt-eORf-cifHG5Gy18RG1W"
WEBHOOK_URL = "https://dauntlessly-improved-whiting.cloudpub.ru/webhook"

# Инициализация
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
app = FastAPI()


# Обработчик сообщений
@dp.message_created()
async def handle_message(event: MessageCreated):
    print("\n" + "=" * 60)
    print("НОВОЕ СООБЩЕНИЕ В ЧАТЕ")
    print("=" * 60)

    chat_id = event.message.recipient.chat_id
    user_name = event.from_user.first_name
    text = event.message.body.text
    message_id = event.message.body.mid

    print(f"ID сообщения: {message_id}")
    print(f"Чат ID: {chat_id}")
    print(f"Отправитель: {user_name}")
    print(f"Текст: {text}")
    print(f"Тип чата: {event.message.recipient.chat_type}")
    print("=" * 60 + "\n")


# Эндпоинт для вебхуков
@app.post("/webhook")
async def webhook(request: Request):
    print("\n" + "-" * 40)
    print("ЗАПРОС НА /WEBHOOK")
    print("-" * 40)

    data = await request.json()
    print("Полученные данные:")
    print(data)

    update_type = data.get('update_type')

    try:
        if update_type == 'message_created':
            # Создаём объект события
            event = MessageCreated.model_validate(data)
            # Вызываем обработчик напрямую
            #await handle_message(event)
            print("✓ Сообщение обработано")
            await bot.get_messages(chat_id=209697422, count=50)
        elif update_type == 'bot_started':
            event = BotStarted.model_validate(data)
            # Здесь можно добавить обработку других событий
            print("✓ Событие bot_started получено")
        else:
            print(f"ℹ️ Неподдерживаемый тип события: {update_type}")

    except Exception as e:
        print(f"✗ Ошибка обработки: {e}")
        return {"ok": False, "error": str(e)}

    print("-" * 40 + "\n")
    return {"ok": True}


@app.get("/")
async def root():
    return {
        "status": "running",
        "bot": "active",
        "webhook": WEBHOOK_URL
    }


@app.on_event("startup")
async def startup():
    print("\n" + "#" * 50)
    print("ЗАПУСК СЕРВЕРА")
    print("#" * 50)

    # Удаляем старый вебхук
    try:
        await bot.delete_webhook()
        print("✓ Старый вебхук удален")
    except Exception as e:
        print(f"✗ Ошибка при удалении вебхука: {e}")

    # Устанавливаем новый
    try:
        await bot.subscribe_webhook(url=WEBHOOK_URL)
        print(f"✓ Вебхук установлен на {WEBHOOK_URL}")
    except Exception as e:
        print(f"✗ Ошибка при установке вебхука: {e}")

    print("#" * 50 + "\n")


@app.on_event("shutdown")
async def shutdown():
    print("\n" + "#" * 50)
    print("ОСТАНОВКА СЕРВЕРА")
    print("#" * 50)

    try:
        await bot.delete_webhook()
        print("✓ Вебхук удален")
    except Exception as e:
        print(f"✗ Ошибка при удалении вебхука: {e}")

    print("#" * 50 + "\n")


@app.get("/api/history")
async def get_chat_history(
    chat_id: int = Query(None, description="ID чата"),
    limit: int = Query(100, description="Количество сообщений (макс 100)", ge=1, le=100),
    from_time: int = Query(None, description="Начальный timestamp для пагинации (опционально)")
):
    if chat_id is None:
        chat_id = 209697422  # ваш ID чата

    try:
        # Если нужна пагинация для получения >100 сообщений
        if from_time:
            messages_obj = await bot.get_messages(
                chat_id=chat_id,
                count=limit,
                from_time=from_time
            )
        else:
            messages_obj = await bot.get_messages(
                chat_id=chat_id,
                count=limit
            )

        # Извлекаем сообщения
        if hasattr(messages_obj, 'messages'):
            messages_list = messages_obj.messages
        elif isinstance(messages_obj, (list, tuple)):
            messages_list = messages_obj[0] if messages_obj else []
        else:
            messages_list = []

        # Формируем ответ
        result = []
        for msg in messages_list:
            result.append({
                "id": msg.body.mid,
                "text": msg.body.text,
                "from_user": msg.sender.first_name if msg.sender else None,
                "timestamp": msg.timestamp,
                "chat_id": msg.recipient.chat_id
            })
        return result

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка получения истории: {str(e)}")


if __name__ == "__main__":
    print([method for method in dir(bot) if 'message' in method or 'history' in method or 'chat' in method])
    uvicorn.run(app, host="10.10.8.181", port=8087)