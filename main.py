import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from loguru import logger
from maxapi import Bot, Dispatcher

import app_config  # переименуем импорт
from database import init_db
from web.app import app as web_app
from web.routes import get_bot as get_bot_dependency

dp = Dispatcher()

# Настройка логирования
logger.remove()
logger.add(sys.stderr, format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>", level=app_config.LOG_LEVEL)
logger.add("logs/file.log", rotation="10 MB", retention="1 month", compression="zip", format="{time} | {level} | {name}:{function} - {message}", level="INFO")

Path("logs").mkdir(exist_ok=True)

# Создаем глобальные объекты
bot = Bot(token=app_config.BOT_TOKEN)
logger.debug('Bot created')

# Регистрируем обработчики
from bot.handlers import handle_message

dp.message_created()(lambda event: handle_message(event, dp))


# Переопределяем зависимость get_bot
async def get_bot_override():
    return bot

web_app.dependency_overrides[get_bot_dependency] = get_bot_override

@asynccontextmanager
async def lifespan(app):
    # Startup
    logger.info("Starting up...")
    await init_db()
    await bot.delete_webhook()
    logger.info("Webhook deleted")
    yield
    # Shutdown
    logger.info("Shutting down...")

# Добавляем lifespan в приложение
web_app.router.lifespan_context = lifespan

async def run_fastapi():
    """Запуск FastAPI с uvicorn в асинхронном режиме"""
    uvicorn_config = uvicorn.Config(  # переименовали локальную переменную
        web_app,
        host=app_config.HOST,
        port=app_config.PORT,
        log_level=app_config.LOG_LEVEL.lower()
    )
    server = uvicorn.Server(uvicorn_config)
    await server.serve()

async def run_bot():
    """Запуск бота"""
    logger.info(f"Starting MAX bot for group {app_config.GROUP_CHAT_ID} in polling mode")
    await dp.start_polling(bot)

async def main():
    # Запускаем FastAPI и бота одновременно
    await asyncio.gather(
        run_fastapi(),
        run_bot()
    )

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Stopped by user")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        sys.exit(1)