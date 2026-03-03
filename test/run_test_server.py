import json
import pprint
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from maxapi import Bot, Dispatcher
from pathlib import Path
from bot.handlers import handle_message
from loguru import logger
import sqlite3

#config
dp = Dispatcher()
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "database/chats_db.db"
bot_token="f9LHodD0cOLKCuyz2cYhO6dId7th-pGyF-hF9dqcLPQtTJDpy4TP_o7N4dLQRMKt-eORf-cifHG5Gy18RG1W"
bot = Bot(bot_token)
WEBHOOK_URL = "https://dauntlessly-improved-whiting.cloudpub.ru/webhook"

dp.message_created()(lambda event: handle_message(event, dp))

logger.info("Вебхук установлен")

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Устанавливаю вебхук...")
    await bot.subscribe_webhook(url=WEBHOOK_URL)
    logger.info(f"Вебхук установлен на {WEBHOOK_URL}")
    yield
    logger.info("Приложение остановлено.")

app = FastAPI(lifespan=lifespan)

def db_connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # позволяет обращаться к колонкам по имени
    return conn


@app.get("/messages/{chat_id}")
def get_messages(chat_id: int):
    conn = db_connect()
    try:
        # Получаем сообщения для чата
        rows = conn.execute("""
                            SELECT from_user, text, timestamp_ms, name
                            FROM messages
                            WHERE chat_id = ?
                            ORDER BY timestamp_ms ASC
                            """, (chat_id,)).fetchall()

        messages = [dict(row) for row in rows]
        return {"status": "ok", "messages": messages}
    except Exception as e:
        logger.error("Ошибка при чтении из БД: {}", e)
        return {"status": "error", "message": str(e)}
    finally:
        conn.close()
@app.get("/")
def root():
    path = BASE_DIR / "public/index.html"
    return FileResponse(path)


@app.post("/webhook")
async def webhook_handler(request: Request):
    try:
        data = await request.json()
        logger.info("Получено сообщение:")
        pprint.pprint(data)

        # Извлечение полей
        message_id = data["message"]["body"]["mid"]
        chat_id = data["message"]["recipient"]["chat_id"]
        from_user = data["message"]["recipient"]["user_id"]
        user_name = data["message"]["sender"]["name"]
        text = data["message"]["body"]["text"]
        timestamp_ms = data["timestamp"]

        if not all([message_id, chat_id, from_user, text, timestamp_ms, user_name]):
            logger.warning("Неполные данные в вебхуке: {}", data)
            return JSONResponse({"status": "error", "message": "Missing required fields"}, status_code=400)

        conn = db_connect()
        try:
            # Вставляем или игнорируем, если сообщение уже есть
            conn.execute("INSERT OR IGNORE INTO chats (chat_id) VALUES (?)", (chat_id,))

            conn.execute("""
                INSERT OR REPLACE INTO messages 
                (message_id, chat_id, from_user, text, timestamp_ms, name) 
                VALUES (?, ?, ?, ?, ?, ?)
            """, (message_id, chat_id, from_user, text, timestamp_ms, user_name))

            conn.commit()
            logger.success("Сообщение сохранено: {} -> {}", chat_id, text)
        except Exception as e:
            logger.error("Ошибка записи в БД: {}", e)
        finally:
            conn.close()

        return JSONResponse({"status": "ok"})

    except Exception as e:
        logger.error("Ошибка обработки вебхука: {}", e)
        return JSONResponse({"status": "error", "message": str(e)}, status_code=400)