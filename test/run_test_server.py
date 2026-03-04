import json
import pprint
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Form
from fastapi.responses import FileResponse, JSONResponse
from maxapi import Bot, Dispatcher
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates
from fastapi import WebSocket, WebSocketDisconnect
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
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Храним WebSocket-соединения по chat_id
active_connections: dict[int, list[WebSocket]] = {}


async def broadcast_message(chat_id: int, message: dict):
    """Отправить сообщение всем подключённым клиентам чата"""
    if chat_id in active_connections:
        dead_connections = []
        for ws in active_connections[chat_id]:
            try:
                await ws.send_json(message)
            except Exception:
                dead_connections.append(ws)  # Соединение разорвано

        # Удаляем мёртвые соединения
        for ws in dead_connections:
            active_connections[chat_id].remove(ws)
        if not active_connections[chat_id]:
            del active_connections[chat_id]


@app.websocket("/ws/{chat_id}")
async def websocket_endpoint(websocket: WebSocket, chat_id: int):
    await websocket.accept()

    if chat_id not in active_connections:
        active_connections[chat_id] = []
    active_connections[chat_id].append(websocket)

    logger.info("Клиент подключился к чату {} (всего: {})", chat_id, len(active_connections[chat_id]))

    try:
        while True:
            # Держим соединение открытым
            await websocket.receive_text()
    except WebSocketDisconnect:
        if chat_id in active_connections and websocket in active_connections[chat_id]:
            active_connections[chat_id].remove(websocket)
            logger.info("Клиент отключился от чата {}", chat_id)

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
        # Получаем последнее сообщение ОТ КЛИЕНТА для каждого чата
        chats = conn.execute("""
            SELECT 
                c.chat_id,
                m.name,
                MAX(m.timestamp_ms) as last_msg_time
            FROM chats c
            LEFT JOIN messages m ON c.chat_id = m.chat_id
            WHERE m.from_user != 'operator'  -- Только клиенты
              AND m.timestamp_ms = (
                SELECT MAX(timestamp_ms) 
                FROM messages m2 
                WHERE m2.chat_id = c.chat_id 
                  AND m2.from_user != 'operator'
              )
            GROUP BY c.chat_id, m.name
            ORDER BY last_msg_time DESC NULLS LAST
        """).fetchall()

        result = []
        for row in chats:
            result.append({
                "chat_id": row["chat_id"],
                "user_name": row["name"] or f"Клиент {row['chat_id']}",
                "last_msg_time": row["last_msg_time"]
            })

        # Добавляем чаты без сообщений от клиентов
        all_chat_ids = {row["chat_id"] for row in chats}
        existing_ids = set(row["chat_id"] for row in chats)

        # Если есть чаты без клиентских сообщений — добавим с заглушкой
        # (например, если только оператор писал)
        if len(existing_ids) < len(all_chat_ids):
            cursor = conn.cursor()
            fallback_chats = cursor.execute("""
                SELECT chat_id FROM chats 
                WHERE chat_id NOT IN ({})
            """.format(','.join('?' * len(existing_ids))), tuple(existing_ids)).fetchall()
            for ch in fallback_chats:
                result.append({
                    "chat_id": ch["chat_id"],
                    "user_name": f"Клиент {ch['chat_id']}",
                    "last_msg_time": 0
                })

        # Сортируем по времени (на сервере или фронте)
        result.sort(key=lambda x: x["last_msg_time"] or 0, reverse=True)

        return {"status": "ok", "chats": result}
    except Exception as e:
        logger.error("Ошибка при загрузке чатов: {}", e)
        return {"status": "error", "message": str(e)}
    finally:
        conn.close()

@app.post("/send")
async def send_message(
    chat_id: int = Form(...),
    text: str = Form(...),
    from_user: str = Form("operator"),
    user_name: str = Form("Оператор")
):
    try:
        import time
        message_id = f"operator_{int(time.time() * 1000)}"
        timestamp_ms = int(time.time() * 1000)

        # Отправляем через MAX API
        await bot.send_message(chat_id=chat_id, text=text)
        logger.info("Оператор отправил: {} -> {}", chat_id, text)

        # Сохраняем в БД
        conn = db_connect()
        try:
            conn.execute("INSERT OR IGNORE INTO chats (chat_id) VALUES (?)", (chat_id,))
            conn.execute("""
                INSERT OR REPLACE INTO messages 
                (message_id, chat_id, from_user, name, text, timestamp_ms) 
                VALUES (?, ?, ?, ?, ?, ?)
            """, (message_id, chat_id, from_user, user_name, text, timestamp_ms))
            conn.commit()
        except Exception as e:
            logger.error("Ошибка при сохранении в БД: {}", e)
        finally:
            conn.close()

        # === Рассылаем через WebSocket ===
        await broadcast_message(chat_id, {
            "type": "new_message",
            "from_user": from_user,
            "name": user_name,
            "text": text,
            "timestamp_ms": timestamp_ms
        })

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

            await broadcast_message(chat_id, {
                "type": "new_message",
                "from_user": from_user,
                "name": user_name,
                "text": text,
                "timestamp_ms": timestamp_ms
            })
            logger.success("Сообщение сохранено: {} -> {}", chat_id, text)
        except Exception as e:
            logger.error("Ошибка записи в БД: {}", e)
        finally:
            conn.close()

        return JSONResponse({"status": "ok"})

    except Exception as e:
        logger.error("Ошибка обработки вебхука: {}", e)
        return JSONResponse({"status": "error", "message": str(e)}, status_code=400)


# @app.get("/static/{path}")
# async def static_files(path: str):
#     return FileResponse(STATIC_DIR / path)