import json
import pprint
import time
import asyncio
from contextlib import asynccontextmanager
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI, Request, Form, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from maxapi import Bot, Dispatcher
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates
from bot.handlers import handle_message
from loguru import logger
import sqlite3
from starlette.websockets import WebSocketState

# config
dp = Dispatcher()
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "database/chats_db.db"
bot_token = "f9LHodD0cOLKCuyz2cYhO6dId7th-pGyF-hF9dqcLPQtTJDpy4TP_o7N4dLQRMKt-eORf-cifHG5Gy18RG1W"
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

    # Проверяем и добавляем колонку is_read если её нет
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        # Проверяем существование колонки is_read
        cursor.execute("PRAGMA table_info(messages)")
        columns = [column[1] for column in cursor.fetchall()]
        if 'is_read' not in columns:
            logger.info("Добавляем колонку is_read в таблицу messages")
            cursor.execute("ALTER TABLE messages ADD COLUMN is_read BOOLEAN DEFAULT FALSE")
            conn.commit()
            logger.success("Колонка is_read успешно добавлена")
    except Exception as e:
        logger.error("Ошибка при проверке/добавлении колонки is_read: {}", e)
    finally:
        conn.close()

    yield
    logger.info("Приложение остановлено.")


app = FastAPI(lifespan=lifespan)

# Настройка CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Храним WebSocket-соединения по chat_id
active_connections: dict[int, list[WebSocket]] = {}

# Хранилище для SSE соединений списка чатов
chats_sse_connections: list[asyncio.Queue] = []


async def broadcast_message(chat_id: int, message: dict):
    """Отправить сообщение всем подключённым клиентам чата через WebSocket"""
    if chat_id in active_connections:
        dead_connections = []
        for ws in active_connections[chat_id]:
            try:
                if ws.client_state == WebSocketState.CONNECTED:
                    await ws.send_json(message)
                else:
                    dead_connections.append(ws)
            except Exception:
                dead_connections.append(ws)

        # Удаляем мёртвые соединения
        for ws in dead_connections:
            if ws in active_connections[chat_id]:
                active_connections[chat_id].remove(ws)
        if chat_id in active_connections and not active_connections[chat_id]:
            del active_connections[chat_id]

    # Если это новое сообщение от клиента, обновляем список чатов у всех через SSE
    if message.get("type") == "new_message" and message.get("from_user") != "operator":
        # Получаем актуальное количество непрочитанных для этого чата
        conn = db_connect()
        try:
            unread_count = conn.execute("""
                                        SELECT COUNT(*) as count
                                        FROM messages
                                        WHERE chat_id = ? AND from_user != 'operator' AND is_read = FALSE
                                        """, (chat_id,)).fetchone()['count']

            # Отправляем обновление всем подключенным SSE клиентам
            await broadcast_chats_sse({
                "type": "update_unread",
                "chat_id": chat_id,
                "unread_count": unread_count
            })
        except Exception as e:
            logger.error("Ошибка при получении количества непрочитанных: {}", e)
        finally:
            conn.close()


async def broadcast_chats_sse(message: dict):
    """Отправить обновление всем подключенным SSE клиентам"""
    dead_connections = []
    for queue in chats_sse_connections[:]:  # Копируем список для безопасности
        try:
            await queue.put(message)
        except Exception:
            dead_connections.append(queue)

    for queue in dead_connections:
        if queue in chats_sse_connections:
            chats_sse_connections.remove(queue)


@app.websocket("/ws/{chat_id}")
async def websocket_endpoint(websocket: WebSocket, chat_id: int):
    """WebSocket endpoint для конкретного чата"""
    await websocket.accept()
    logger.info(f"WebSocket принят для чата {chat_id}")

    if chat_id not in active_connections:
        active_connections[chat_id] = []
    active_connections[chat_id].append(websocket)

    logger.info(f"Клиент подключился к чату {chat_id} (всего: {len(active_connections[chat_id])})")

    try:
        while True:
            # Держим соединение открытым, ожидаем сообщения
            data = await websocket.receive_text()
            # Обрабатываем пинг-понг сообщения
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        logger.info(f"Клиент отключился от чата {chat_id}")
    except Exception as e:
        logger.error(f"Ошибка WebSocket для чата {chat_id}: {e}")
    finally:
        if chat_id in active_connections and websocket in active_connections[chat_id]:
            active_connections[chat_id].remove(websocket)
            if not active_connections[chat_id]:
                del active_connections[chat_id]


@app.get("/sse/chats")
async def sse_chats_endpoint(request: Request):
    """Server-Sent Events endpoint для обновлений списка чатов"""

    async def event_generator():
        queue = asyncio.Queue()
        chats_sse_connections.append(queue)
        logger.info(f"Клиент подключился к SSE чатов (всего: {len(chats_sse_connections)})")

        try:
            while True:
                # Ждем сообщения от сервера
                message = await queue.get()
                yield f"data: {json.dumps(message)}\n\n"
        except asyncio.CancelledError:
            if queue in chats_sse_connections:
                chats_sse_connections.remove(queue)
            logger.info(f"Клиент отключился от SSE чатов (осталось: {len(chats_sse_connections)})")
            raise

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",
            "X-Accel-Buffering": "no"  # Отключаем буферизацию для nginx
        }
    )


templates = Jinja2Templates(directory=TEMPLATES_DIR)


def db_connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@app.get("/messages/{chat_id}")
def get_messages(chat_id: int):
    """Получить все сообщения чата"""
    conn = db_connect()
    try:
        rows = conn.execute("""
                            SELECT from_user, text, timestamp_ms, name, is_read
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
    """Получить список всех чатов с количеством непрочитанных"""
    conn = db_connect()
    try:
        chats = conn.execute("""
                             SELECT c.chat_id,
                                    COALESCE(
                                            (SELECT name FROM messages WHERE chat_id = c.chat_id AND name IS NOT NULL
                                            LIMIT 1),
                    'Клиент ' || c.chat_id
                )                                       as user_name,
                                    MAX(m.timestamp_ms) as last_msg_time,
                                    (SELECT COUNT(*)
                                     FROM messages
                                     WHERE chat_id = c.chat_id
                                       AND from_user != 'operator'
                                 AND is_read = FALSE
                                 ) as unread_count
                             FROM chats c
                                 LEFT JOIN messages m
                             ON c.chat_id = m.chat_id
                             GROUP BY c.chat_id
                             ORDER BY last_msg_time DESC NULLS LAST
                             """).fetchall()

        result = []
        for row in chats:
            result.append({
                "chat_id": row["chat_id"],
                "user_name": row["user_name"],
                "last_msg_time": row["last_msg_time"] or 0,
                "unread_count": row["unread_count"] or 0
            })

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
        user_name: str = Form("Оператор"),
        is_read: bool = Form(True),
):
    """Отправить сообщение от оператора"""
    try:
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
                (message_id, chat_id, from_user, name, text, timestamp_ms, is_read) 
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (message_id, chat_id, from_user, user_name, text, timestamp_ms, is_read))
            conn.commit()
        except Exception as e:
            logger.error("Ошибка при сохранении в БД: {}", e)
        finally:
            conn.close()

        # Рассылаем через WebSocket
        await broadcast_message(chat_id, {
            "type": "new_message",
            "chat_id": chat_id,  # Добавьте эту строку
            "from_user": from_user,
            "name": user_name,
            "text": text,
            "timestamp_ms": timestamp_ms,
            "is_read": is_read,
        })

        return JSONResponse({"status": "ok"})
    except Exception as e:
        logger.error("Ошибка отправки: {}", e)
        return JSONResponse({"status": "error", "message": str(e)}, status_code=500)


@app.get("/")
def root(request: Request):
    """Главная страница"""
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/webhook")
async def webhook_handler(request: Request):
    """Webhook для получения сообщений от MAX API"""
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

            # Сохраняем сообщение с is_read = False (непрочитано)
            conn.execute("""
                INSERT OR REPLACE INTO messages 
                (message_id, chat_id, from_user, text, timestamp_ms, name, is_read) 
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (message_id, chat_id, from_user, text, timestamp_ms, user_name, False))

            conn.commit()

            # Рассылаем через WebSocket с is_read = False
            await broadcast_message(chat_id, {
                "type": "new_message",
                "chat_id": chat_id,  # Добавьте эту строку
                "from_user": from_user,
                "name": user_name,
                "text": text,
                "timestamp_ms": timestamp_ms,
                "is_read": False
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


@app.post("/mark_read/{chat_id}")
async def mark_messages_read(chat_id: int, request: Request = None):
    """Отметить сообщения в чате как прочитанные"""
    conn = db_connect()
    try:
        # Если передан список конкретных сообщений
        if request and request.headers.get('content-type') == 'application/json':
            data = await request.json()
            timestamps = data.get('timestamps', [])
            if timestamps:
                placeholders = ','.join(['?' for _ in timestamps])
                conn.execute(f"""
                    UPDATE messages
                    SET is_read = TRUE
                    WHERE chat_id = ? 
                      AND from_user != 'operator'
                      AND timestamp_ms IN ({placeholders})
                """, (chat_id, *timestamps))
            else:
                # Если список пустой - ничего не делаем
                return {"status": "ok", "message": "No messages to mark"}
        else:
            # Отмечаем все сообщения от клиента как прочитанные
            conn.execute("""
                         UPDATE messages
                         SET is_read = TRUE
                         WHERE chat_id = ?
                           AND from_user != 'operator'
                         """, (chat_id,))

        conn.commit()

        # Получаем обновленную статистику
        unread_count = conn.execute("""
                                    SELECT COUNT(*) as count
                                    FROM messages
                                    WHERE chat_id = ? AND from_user != 'operator' AND is_read = FALSE
                                    """, (chat_id,)).fetchone()['count']

        # Уведомляем через WebSocket конкретного чата
        await broadcast_message(chat_id, {
            "type": "messages_read",
            "chat_id": chat_id,
            "timestamp_ms": int(time.time() * 1000),
            "unread_count": unread_count
        })

        # Уведомляем всех через SSE
        await broadcast_chats_sse({
            "type": "update_unread",
            "chat_id": chat_id,
            "unread_count": unread_count
        })

        return {"status": "ok", "unread_count": unread_count}
    except Exception as e:
        logger.error("Ошибка при отметке прочитанных: {}", e)
        return {"status": "error", "message": str(e)}
    finally:
        conn.close()


@app.get("/unread_count/{chat_id}")
def get_unread_count(chat_id: int):
    """Получить количество непрочитанных сообщений в конкретном чате"""
    conn = db_connect()
    try:
        count = conn.execute("""
                             SELECT COUNT(*) as unread_count
                             FROM messages
                             WHERE chat_id = ?
                               AND from_user != 'operator' AND is_read = FALSE
                             """, (chat_id,)).fetchone()

        return {"status": "ok", "unread_count": count["unread_count"] if count else 0}
    except Exception as e:
        logger.error("Ошибка при получении количества непрочитанных: {}", e)
        return {"status": "error", "message": str(e)}
    finally:
        conn.close()


@app.get("/unread_total")
def get_total_unread():
    """Получить общее количество непрочитанных сообщений по всем чатам"""
    conn = db_connect()
    try:
        rows = conn.execute("""
                            SELECT chat_id, COUNT(*) as unread_count
                            FROM messages
                            WHERE from_user != 'operator' AND is_read = FALSE
                            GROUP BY chat_id
                            """).fetchall()

        result = {row["chat_id"]: row["unread_count"] for row in rows}
        return {"status": "ok", "unread_counts": result}
    except Exception as e:
        logger.error("Ошибка при получении общего количества непрочитанных: {}", e)
        return {"status": "error", "message": str(e)}
    finally:
        conn.close()

@app.get("/ping")
async def ping():
    """Эндпоинт для проверки соединения"""
    return {"status": "ok", "timestamp": time.time()}
