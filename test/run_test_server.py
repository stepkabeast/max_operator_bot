import json
import pprint
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Form
from fastapi.responses import FileResponse, JSONResponse
from maxapi import Bot, Dispatcher
from pathlib import Path

from starlette.templating import Jinja2Templates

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
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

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

templates = Jinja2Templates(directory=TEMPLATES_DIR)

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

@app.get("/chats")
def get_chats():
    conn = db_connect()
    try:
        chats = conn.execute("""
            SELECT c.chat_id, MAX(m.timestamp_ms) as last_msg_time
            FROM chats c
            LEFT JOIN messages m ON c.chat_id = m.chat_id
            GROUP BY c.chat_id
            ORDER BY last_msg_time DESC NULLS LAST
        """).fetchall()
        return {"status": "ok", "chats": [dict(row) for row in chats]}
    except Exception as e:
        logger.error("Ошибка при загрузке чатов: {}", e)
        return {"status": "error", "message": str(e)}
    finally:
        conn.close()


@app.post("/send")
async def send_message(chat_id: int = Form(...), text: str = Form(...)):
    try:
        # Генерируем уникальный ID для исходящего сообщения
        import time
        message_id = f"operator_{int(time.time() * 1000)}"

        # Отправляем через MAX API
        await bot.send_message(chat_id=chat_id, text=text)
        logger.info("Оператор отправил: {} -> {}", chat_id, text)

        # === Сохраняем в БД как исходящее сообщение ===
        conn = db_connect()
        try:
            # Убедимся, что чат существует
            conn.execute("INSERT OR IGNORE INTO chats (chat_id) VALUES (?)", (chat_id,))

            # Сохраняем сообщение
            # from_user — можно указать "operator", name — имя оператора (или "Вы")
            conn.execute("""
                INSERT OR REPLACE INTO messages 
                (message_id, chat_id, from_user, name, text, timestamp_ms) 
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                message_id,
                chat_id,
                "operator",           # внутренний ID
                "Оператор",           # отображаемое имя
                text,
                int(time.time() * 1000)  # текущее время в ms
            ))
            conn.commit()
            logger.success("Сообщение оператора сохранено в БД: {}", text)
        except Exception as e:
            logger.error("Ошибка сохранения исходящего сообщения: {}", e)
        finally:
            conn.close()

        return JSONResponse({"status": "ok"})
    except Exception as e:
        logger.error("Ошибка отправки: {}", e)
        return JSONResponse({"status": "error", "message": str(e)}, status_code=500)

@app.get("/")
def root(request: Request):
    #path = BASE_DIR / "templates/index.html"
    #return FileResponse(path)
    return templates.TemplateResponse("index.html", {"request": request})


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


@app.get("/static/{path}")
async def static_files(path: str):
    return FileResponse(STATIC_DIR / path)