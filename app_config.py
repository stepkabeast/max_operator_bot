# app_config.py
import os
from dotenv import load_dotenv
from loguru import logger

# Загружаем переменные окружения
load_dotenv()

# Обязательные переменные
BOT_TOKEN = os.getenv("MAX_BOT_TOKEN")
if not BOT_TOKEN:
    logger.error("MAX_BOT_TOKEN not set in environment")
    raise ValueError("MAX_BOT_TOKEN is required")

OPERATOR_SECRET = os.getenv("OPERATOR_SECRET")
if not OPERATOR_SECRET:
    logger.error("OPERATOR_SECRET not set in environment")
    raise ValueError("OPERATOR_SECRET is required")

GROUP_CHAT_ID = os.getenv("GROUP_CHAT_ID")
if not GROUP_CHAT_ID:
    logger.error("GROUP_CHAT_ID not set in environment")
    raise ValueError("GROUP_CHAT_ID is required")
try:
    GROUP_CHAT_ID = int(GROUP_CHAT_ID)
except ValueError:
    logger.error("GROUP_CHAT_ID must be an integer")
    raise ValueError("GROUP_CHAT_ID must be an integer")

WEBHOOK_BASE_URL = os.getenv("WEBHOOK_BASE_URL")
if not WEBHOOK_BASE_URL:
    logger.error("WEBHOOK_BASE_URL not set in environment")
    raise ValueError("WEBHOOK_BASE_URL is required")

# Опциональные переменные с значениями по умолчанию
PORT = int(os.getenv("PORT", "8080"))
HOST = os.getenv("HOST", "0.0.0.0")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
WEBHOOK_PATH = "/webhook"

# Проверка корректности URL
if not WEBHOOK_BASE_URL.startswith(("http://", "https://")):
    logger.warning(f"WEBHOOK_BASE_URL should start with http:// or https://, got {WEBHOOK_BASE_URL}")

logger.info("Configuration loaded successfully")
logger.debug(f"BOT_TOKEN: {'*' * len(BOT_TOKEN)}")
logger.debug(f"GROUP_CHAT_ID: {GROUP_CHAT_ID}")
logger.debug(f"WEBHOOK_BASE_URL: {WEBHOOK_BASE_URL}")
logger.debug(f"PORT: {PORT}")
logger.debug(f"LOG_LEVEL: {LOG_LEVEL}")