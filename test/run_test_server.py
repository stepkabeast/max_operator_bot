import json
import pprint
import time
import asyncio
from contextlib import asynccontextmanager
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI, Request, Form, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from maxapi import Bot, Dispatcher
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates
from bot.handlers import handle_message
from loguru import logger
import sqlite3
from starlette.websockets import WebSocketState
from pydantic import BaseModel  # ADDED
import os  # ADDED

# ADDED: Secret for operator replies
OPERATOR_SECRET = os.getenv("OPERATOR_SECRET", "your-secret-here")  # CHANGE THIS IN PRODUCTION

class ReplyRequest(BaseModel):
    reply_to_message_id: str
    text: str

# config
dp = Dispatcher()
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "database/chats_db.db"
bot_token = "f9LHodD0cOLKCuyz2cYhO6dId7th-pGyF-hF9dqcLPQtTJDpy4TP_o7N4dLQRMKt-eORf-cifHG5Gy18RG1W"
bot = Bot(bot_token)
WEBHOOK_URL = "https://dauntlessly-improved-whiting.cloudpub.ru/webhook"
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

#dp.message_created()(lambda event: handle_message(event, dp))

logger.info("Вебхук установлен")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Устанавливаю вебхук...")
    await bot.subscribe_webhook(url=WEBHOOK_URL)
    logger.info(f"Вебхук установлен на {WEBHOOK_URL}")

    # Инициализация базы данных
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Создаём таблицу chats, если её нет
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chats (
                chat_id INTEGER PRIMARY KEY,
                chat_type TEXT,
                chat_title TEXT
            )
        """)

        # Создаём таблицу messages с базовыми колонками (если не существует)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                message_id VARCHAR(255) PRIMARY KEY,
                chat_id BIGINT NOT NULL,
                from_user VARCHAR(255) NOT NULL,
                text TEXT NOT NULL,
                timestamp_ms BIGINT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                name TEXT,
                FOREIGN KEY (chat_id) REFERENCES chats(chat_id) ON DELETE CASCADE
            )
        """)

        # Добавляем недостающие колонки в messages
        cursor.execute("PRAGMA table_info(messages)")
        existing_columns = [col[1] for col in cursor.fetchall()]

        columns_to_add = [
            ('is_read', 'BOOLEAN DEFAULT FALSE'),
            ('reply_to_message_id', 'TEXT'),
            ('chat_type', 'TEXT'),
            ('chat_title', 'TEXT'),
            ('sender_id', 'TEXT'),
            ('sender_name', 'TEXT')
        ]

        for col_name, col_def in columns_to_add:
            if col_name not in existing_columns:
                logger.info(f"Добавляем колонку {col_name} в таблицу messages")
                cursor.execute(f"ALTER TABLE messages ADD COLUMN {col_name} {col_def}")
                conn.commit()
                logger.success(f"Колонка {col_name} успешно добавлена")

        # Добавляем колонки в chats (если нужно)
        cursor.execute("PRAGMA table_info(chats)")
        chat_columns = [col[1] for col in cursor.fetchall()]
        if 'chat_type' not in chat_columns:
            cursor.execute("ALTER TABLE chats ADD COLUMN chat_type TEXT")
            conn.commit()
        if 'chat_title' not in chat_columns:
            cursor.execute("ALTER TABLE chats ADD COLUMN chat_title TEXT")
            conn.commit()

    except Exception as e:
        logger.error("Ошибка при инициализации БД: {}", e)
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
        conn = db_connect()
        try:
            unread_count = conn.execute("""
                SELECT COUNT(*) as count
                FROM messages
                WHERE chat_id = ? AND from_user != 'operator' AND is_read = FALSE
            """, (chat_id,)).fetchone()['count']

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
    for queue in chats_sse_connections[:]:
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
            data = await websocket.receive_text()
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
            "X-Accel-Buffering": "no"
        }
    )


templates = Jinja2Templates(directory=TEMPLATES_DIR)


def db_connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ADDED: Synchronous helper to get message by ID
def _get_message_by_id_sync(message_id: str) -> dict | None:
    conn = db_connect()
    try:
        row = conn.execute(
            "SELECT * FROM messages WHERE message_id = ?",
            (message_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


# ADDED: Asynchronous wrapper for get_message_by_id
async def get_message_by_id(message_id: str) -> dict | None:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _get_message_by_id_sync, message_id)


@app.get("/messages/{chat_id}")
def get_messages(chat_id: int):
    conn = db_connect()
    try:
        rows = conn.execute("""
            SELECT message_id, from_user, text, timestamp_ms, name, is_read, 
                   reply_to_message_id, chat_type, chat_title, sender_id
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
            SELECT 
                c.chat_id,
                COALESCE(c.chat_title, 
                    (SELECT name FROM messages WHERE chat_id = c.chat_id AND name IS NOT NULL ORDER BY timestamp_ms ASC LIMIT 1),
                    'Чат ' || c.chat_id
                ) as chat_name,
                MAX(m.timestamp_ms) as last_msg_time,
                (SELECT COUNT(*)
                 FROM messages
                 WHERE chat_id = c.chat_id
                   AND from_user != 'operator'
                   AND is_read = FALSE
                ) as unread_count,
                c.chat_type
            FROM chats c
            LEFT JOIN messages m ON c.chat_id = m.chat_id
            GROUP BY c.chat_id
            ORDER BY last_msg_time DESC NULLS LAST
        """).fetchall()

        result = []
        for row in chats:
            result.append({
                "chat_id": row["chat_id"],
                "chat_name": row["chat_name"],
                "last_msg_time": row["last_msg_time"] or 0,
                "unread_count": row["unread_count"] or 0,
                "chat_type": row["chat_type"] or "dialog"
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
    """Отправить сообщение от оператора (обычное, не ответ)"""
    try:
        # 1. Отправляем через MAX API и получаем объект сообщения
        sent_message = await bot.send_message(chat_id=chat_id, text=text)
        logger.info(f"send_message: ответ от MAX API = {sent_message}, тип = {type(sent_message)}")

        # 2. Извлекаем реальный message_id из ответа MAX API
        real_message_id = None

        # Проверяем различные места, где может лежать ID
        if hasattr(sent_message, 'mid'):
            real_message_id = sent_message.mid
            logger.info(f"Использую sent_message.mid = {real_message_id}")
        elif hasattr(sent_message, 'message_id'):
            real_message_id = sent_message.message_id
            logger.info(f"Использую sent_message.message_id = {real_message_id}")
        elif hasattr(sent_message, 'id'):
            real_message_id = sent_message.id
            logger.info(f"Использую sent_message.id = {real_message_id}")
        elif hasattr(sent_message, 'message') and hasattr(sent_message.message, 'body') and hasattr(sent_message.message.body, 'mid'):
            real_message_id = sent_message.message.body.mid
            logger.info(f"Использую sent_message.message.body.mid = {real_message_id}")
        elif isinstance(sent_message, dict):
            # Если вдруг вернулся словарь
            if 'mid' in sent_message:
                real_message_id = sent_message['mid']
                logger.info(f"Использую sent_message['mid'] = {real_message_id}")
            elif 'message_id' in sent_message:
                real_message_id = sent_message['message_id']
                logger.info(f"Использую sent_message['message_id'] = {real_message_id}")
            elif 'id' in sent_message:
                real_message_id = sent_message['id']
                logger.info(f"Использую sent_message['id'] = {real_message_id}")
            elif 'message' in sent_message and isinstance(sent_message['message'], dict):
                msg = sent_message['message']
                if 'body' in msg and isinstance(msg['body'], dict) and 'mid' in msg['body']:
                    real_message_id = msg['body']['mid']
                    logger.info(f"Использую sent_message['message']['body']['mid'] = {real_message_id}")

        if not real_message_id:
            # Запасной вариант, если ID не найден
            real_message_id = f"operator_{int(time.time() * 1000)}"
            logger.warning(f"Не удалось получить реальный message_id, использую локальный: {real_message_id}")

        timestamp_ms = int(time.time() * 1000)

        # 3. Сохраняем в БД с реальным message_id
        conn = db_connect()
        try:
            conn.execute("INSERT OR IGNORE INTO chats (chat_id) VALUES (?)", (chat_id,))
            conn.execute("""
                INSERT OR REPLACE INTO messages 
                (message_id, chat_id, from_user, name, text, timestamp_ms, is_read) 
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (real_message_id, chat_id, from_user, user_name, text, timestamp_ms, is_read))
            conn.commit()
        except Exception as e:
            logger.error("Ошибка при сохранении в БД: {}", e)
        finally:
            conn.close()

        # 4. Рассылаем через WebSocket с реальным message_id
        await broadcast_message(chat_id, {
            "type": "new_message",
            "chat_id": chat_id,
            "message_id": real_message_id,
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

        # Извлечение основных полей
        message_id = data["message"]["body"]["mid"]

        # Информация о получателе (чат)
        recipient = data["message"]["recipient"]
        chat_id = recipient["chat_id"]
        chat_type = recipient.get("chat_type", "dialog")  # dialog, group, channel

        # Информация об отправителе
        sender = data["message"]["sender"]
        from_user = str(sender["user_id"])  # ID отправителя
        user_name = sender.get("name", "Пользователь")

        # Пытаемся получить название чата из данных вебхука
        chat_title = None
        if chat_type != "dialog" and "chat_title" in data["message"]:
            chat_title = data["message"]["chat_title"]
        elif "title" in recipient:
            chat_title = recipient.get("title")

        # Если это групповой чат и название не получено, запрашиваем через API
        if chat_type != "dialog" and not chat_title:
            try:
                chat_info = await bot.get_chat_by_id(chat_id)
                if chat_info and hasattr(chat_info, 'title'):
                    chat_title = chat_info.title
                    logger.info(f"Получено название группы через API: {chat_title}")
            except Exception as e:
                logger.error(f"Не удалось получить название чата {chat_id} через API: {e}")

        text = data["message"]["body"]["text"]
        timestamp_ms = data["timestamp"]

        if not all([message_id, chat_id, from_user, text, timestamp_ms, user_name]):
            logger.warning("Неполные данные в вебхуке: {}", data)
            return JSONResponse({"status": "error", "message": "Missing required fields"}, status_code=400)

        conn = db_connect()
        try:
            # Вставляем информацию о чате
            conn.execute("""
                INSERT OR IGNORE INTO chats (chat_id) VALUES (?)
            """, (chat_id,))

            # Обновляем тип и название чата
            conn.execute("""
                UPDATE chats
                SET chat_type = ?, chat_title = ?
                WHERE chat_id = ?
            """, (chat_type, chat_title, chat_id))

            # Сохраняем сообщение
            conn.execute("""
                INSERT OR REPLACE INTO messages 
                (message_id, chat_id, from_user, text, timestamp_ms, name, is_read, chat_type, chat_title, sender_id) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                message_id,
                chat_id,
                from_user,
                text,
                timestamp_ms,
                user_name,
                False,
                chat_type,
                chat_title,
                from_user
            ))

            conn.commit()

            # Отправляем через WebSocket
            await broadcast_message(chat_id, {
                "type": "new_message",
                "chat_id": chat_id,
                "message_id": message_id,
                "from_user": from_user,
                "name": user_name,
                "text": text,
                "timestamp_ms": timestamp_ms,
                "is_read": False,
                "chat_type": chat_type,
                "chat_title": chat_title
            })

            logger.success(f"Сообщение сохранено: чат {chat_id} ({chat_type}) от {user_name}: {text}")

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
                return {"status": "ok", "message": "No messages to mark"}
        else:
            conn.execute("""
                UPDATE messages
                SET is_read = TRUE
                WHERE chat_id = ?
                  AND from_user != 'operator'
            """, (chat_id,))

        conn.commit()

        unread_count = conn.execute("""
            SELECT COUNT(*) as count
            FROM messages
            WHERE chat_id = ? AND from_user != 'operator' AND is_read = FALSE
        """, (chat_id,)).fetchone()['count']

        await broadcast_message(chat_id, {
            "type": "messages_read",
            "chat_id": chat_id,
            "timestamp_ms": int(time.time() * 1000),
            "unread_count": unread_count
        })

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


@app.post("/api/replyMessage")
async def reply_message(reply: ReplyRequest, request: Request):
    logger.info(f"Получен запрос на ответ: {reply}")

    try:
        # 1. Получаем оригинальное сообщение из БД
        original_db_message = await get_message_by_id(reply.reply_to_message_id)
        if not original_db_message:
            raise HTTPException(status_code=404, detail="Message not found")

        logger.info(f"Отвечаем на сообщение {reply.reply_to_message_id}")

        # 2. Получаем объект сообщения из библиотеки MAX
        original_max_message = await bot.get_message(reply.reply_to_message_id)

        # 3. Пробуем разные методы для ответа
        sent_message = None
        if hasattr(original_max_message, 'reply'):
            logger.info("Using reply method")
            sent_message = await original_max_message.reply(reply.text)
        elif hasattr(original_max_message, 'answer'):
            logger.info("Using answer method")
            try:
                sent_message = await original_max_message.answer(
                    reply.text,
                    reply_to=reply.reply_to_message_id
                )
            except:
                sent_message = await original_max_message.answer(reply.text)
        else:
            sent_message = await bot.send_message(
                chat_id=original_db_message["chat_id"],
                text=reply.text
            )

        logger.info(f"sent_message: {sent_message}, type: {type(sent_message)}")

        # 4. Извлекаем реальный message_id отправленного сообщения
        message_id = None
        if hasattr(sent_message, 'message_id'):
            message_id = sent_message.message_id
            logger.info(f"Got message_id from attribute: {message_id}")
        elif hasattr(sent_message, 'id'):
            message_id = sent_message.id
            logger.info(f"Got id from attribute: {message_id}")
        elif hasattr(sent_message, 'mid'):
            message_id = sent_message.mid
            logger.info(f"Got mid from attribute: {message_id}")
        elif hasattr(sent_message, 'message') and hasattr(sent_message.message, 'body') and hasattr(sent_message.message.body, 'mid'):
            message_id = sent_message.message.body.mid
            logger.info(f"Got message.body.mid: {message_id}")
        elif isinstance(sent_message, dict):
            if 'mid' in sent_message:
                message_id = sent_message['mid']
                logger.info(f"Got dict['mid']: {message_id}")
            elif 'message_id' in sent_message:
                message_id = sent_message['message_id']
                logger.info(f"Got dict['message_id']: {message_id}")
            elif 'id' in sent_message:
                message_id = sent_message['id']
                logger.info(f"Got dict['id']: {message_id}")
            elif 'message' in sent_message and isinstance(sent_message['message'], dict):
                msg = sent_message['message']
                if 'body' in msg and isinstance(msg['body'], dict) and 'mid' in msg['body']:
                    message_id = msg['body']['mid']
                    logger.info(f"Got dict['message']['body']['mid']: {message_id}")

        if not message_id:
            logger.error("Не удалось извлечь message_id из ответа!")
            raise HTTPException(status_code=500, detail="Failed to extract message_id from sent message")

        # 5. Сохраняем ответ в БД с указанием reply_to_message_id
        conn = db_connect()
        try:
            conn.execute("INSERT OR IGNORE INTO chats (chat_id) VALUES (?)", (original_db_message["chat_id"],))
            conn.execute("""
                INSERT OR REPLACE INTO messages 
                (message_id, chat_id, from_user, name, text, timestamp_ms, is_read, reply_to_message_id) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                message_id,
                original_db_message["chat_id"],
                "operator",
                "Оператор",
                reply.text,
                int(time.time() * 1000),
                True,
                reply.reply_to_message_id
            ))
            conn.commit()
            logger.info(f"Ответ сохранён в БД с message_id={message_id}")
        except Exception as e:
            logger.error(f"Ошибка при сохранении ответа в БД: {e}")
            raise HTTPException(status_code=500, detail="Database error")
        finally:
            conn.close()

        # 6. Рассылаем через WebSocket с полем message_id и reply_to_message_id
        await broadcast_message(original_db_message["chat_id"], {
            "type": "new_message",
            "chat_id": original_db_message["chat_id"],
            "message_id": message_id,
            "from_user": "operator",
            "name": "Оператор",
            "text": reply.text,
            "timestamp_ms": int(time.time() * 1000),
            "is_read": True,
            "reply_to_message_id": reply.reply_to_message_id
        })

        logger.info(f"Ответ успешно отправлен на сообщение {reply.reply_to_message_id}")

        return JSONResponse({
            "status": "success",
            "message_id": message_id,
            "text": reply.text
        })

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Ошибка при отправке ответа: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/chat_info/{chat_id}")
def get_chat_info(chat_id: int):
    """Получить информацию о чате"""
    conn = db_connect()
    try:
        row = conn.execute("""
                           SELECT chat_id, chat_type, chat_title
                           FROM chats
                           WHERE chat_id = ?
                           """, (chat_id,)).fetchone()

        if row:
            return {"status": "ok", "chat_info": dict(row)}
        else:
            return {"status": "ok", "chat_info": {"chat_id": chat_id, "chat_type": "unknown"}}
    except Exception as e:
        logger.error("Ошибка при получении информации о чате: {}", e)
        return {"status": "error", "message": str(e)}
    finally:
        conn.close()
