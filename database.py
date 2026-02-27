import aiosqlite
from loguru import logger
from datetime import datetime

DATABASE = "messages.db"

async def init_db():
    """Инициализация базы данных, создание таблиц"""
    async with aiosqlite.connect(DATABASE) as db:
        # Таблица для входящих сообщений
        await db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id TEXT UNIQUE,
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                user_name TEXT,
                text TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                is_reply BOOLEAN DEFAULT 0,
                reply_to_message_id TEXT,
                reply_text TEXT
            )
        """)

        # Таблица для хранения имен чатов
        await db.execute("""
            CREATE TABLE IF NOT EXISTS chat_names (
                chat_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await db.commit()

    logger.info("Database initialized successfully")

async def save_message(msg_data: dict):
    """Сохранение входящего сообщения"""
    async with aiosqlite.connect(DATABASE) as db:
        # Сохраняем сообщение
        await db.execute("""
            INSERT OR IGNORE INTO messages 
            (message_id, chat_id, user_id, user_name, text, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            msg_data["message_id"],  # теперь это строка
            msg_data["chat_id"],
            msg_data["user_id"],
            msg_data["user_name"],
            msg_data["text"],
            msg_data["timestamp"]
        ))
        
        # Сохраняем или обновляем название чата
        chat_name = msg_data.get("chat_name", f"Чат {msg_data['chat_id']}")
        if chat_name is None:
            chat_name = f"Чат {msg_data['chat_id']}"
            
        await db.execute("""
            INSERT OR REPLACE INTO chat_names 
            (chat_id, name)
            VALUES (?, ?)
        """, (
            msg_data["chat_id"],
            chat_name
        ))
        
        await db.commit()
        logger.debug(f"Saved message {msg_data['message_id']} from {msg_data['user_name']} in chat {msg_data.get('chat_name', msg_data['chat_id'])}")

async def save_reply_message(original_message_id: str, reply_message_id: str, reply_text: str):
    """Сохранение информации об ответе бота"""
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute("""
            UPDATE messages 
            SET is_reply = 1, 
                reply_to_message_id = ?,
                reply_text = ?
            WHERE message_id = ?
        """, (reply_message_id, reply_text, original_message_id))
        await db.commit()
        logger.debug(f"Saved reply info for message {original_message_id}")


async def get_recent_messages(limit: int = 50):
    async with aiosqlite.connect(DATABASE) as db:
        cursor = await db.execute("""
            SELECT m.message_id, m.chat_id, m.user_name, m.text, m.timestamp, coalesce(cn.name, 'Чат ' || m.chat_id) as chat_name, m.is_reply
            FROM messages m
            LEFT JOIN chat_names cn ON m.chat_id = cn.chat_id
            WHERE m.is_reply = 0
            ORDER BY m.timestamp DESC
        """,)

        rows = await cursor.fetchall()
        return [
            {
                "id": row[0],
                "chat_id": row[1],
                "user_name": row[2],
                "text": row[3],
                "timestamp": row[4],
                "chat_name": row[5],
                "is_reply": row[6]
            }
            for row in rows
        ]

async def get_all_chats():
     async with aiosqlite.connect(DATABASE) as db:
        # Получаем все уникальные чаты с их именами
        cursor = await db.execute("""
            SELECT DISTINCT m.chat_id, COALESCE(cn.name, 'Чат ' || m.chat_id) as chat_name
            FROM messages m
            LEFT JOIN chat_names cn ON m.chat_id = cn.chat_id
            ORDER BY m.chat_id
        """)
        rows = await cursor.fetchall()
        return [
            {
                "chat_id": row[0],
                "chat_name": row[1]
            }
            for row in rows
        ]

async def get_message_by_id(message_id: str):
    """Получение информации о сообщении по его ID (теперь строка)"""
    async with aiosqlite.connect(DATABASE) as db:
        cursor = await db.execute(
            "SELECT chat_id, user_id, user_name, text FROM messages WHERE message_id = ?",
            (message_id,)
        )
        row = await cursor.fetchone()

        if row:
            return {
                "chat_id": row[0],
                "user_id": row[1],
                "user_name": row[2],
                "text": row[3]
            }
        return None
