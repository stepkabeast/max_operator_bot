from fastapi import APIRouter, Request, HTTPException, Depends
from fastapi.responses import JSONResponse
from loguru import logger

import app_config
from models import ReplyRequest
from database import get_recent_messages, get_message_by_id, save_reply_message, get_all_chats

router = APIRouter()

async def get_bot():
    raise NotImplementedError("Bot dependency not set")

@router.get("/")
async def index(request: Request):
    templates = request.app.state.templates
    chats = await get_all_chats()
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "group_chat_id": app_config.GROUP_CHAT_ID,
            "chats": chats
        }
    )

@router.get("/api/messages")
async def get_messages(chat_id: int = None, limit: int = 50):
    try:
        all_messages = await get_recent_messages(1000)  # Получаем больше сообщений для фильтрации
        
        # Фильтрация по chat_id, если он задан
        filtered_messages = all_messages
        if chat_id is not None:
            filtered_messages = [msg for msg in all_messages if msg['chat_id'] == chat_id]
            
        return JSONResponse(content=filtered_messages[:limit])
    except Exception as e:
        logger.error(f"Error fetching messages: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/api/reply")
async def reply_message(
        reply: ReplyRequest,
        request: Request,
        bot_instance=Depends(get_bot)
):
    logger.info(f"Replying to message {reply.text}")
    secret = request.headers.get("X-Operator-Secret")
    if not secret or secret != app_config.OPERATOR_SECRET:
        raise HTTPException(status_code=403, detail="Invalid or missing secret")

    try:
        original_data = await get_message_by_id(reply.reply_to_message_id)
        if not original_data:
            raise HTTPException(status_code=404, detail="Message not found")

        logger.info(f"Replying to message {reply.reply_to_message_id}")

        # Получаем реальный объект сообщения
        original_message = await bot_instance.get_message(reply.reply_to_message_id)

        # Пробуем разные методы для ответа
        sent_message = None

        # Сначала пробуем reply (специально для ответов)
        if hasattr(original_message, 'reply'):
            logger.info("Using reply method")
            sent_message = await original_message.reply(reply.text)
        # Затем пробуем answer с параметром reply_to
        elif hasattr(original_message, 'answer'):
            logger.info("Using answer method")
            # Проверим, принимает ли answer параметр reply_to
            try:
                sent_message = await original_message.answer(
                    reply.text,
                    reply_to=reply.reply_to_message_id
                )
            except:
                # Если нет параметра, пробуем без него
                sent_message = await original_message.answer(reply.text)
        else:
            # Запасной вариант
            sent_message = await bot_instance.send_message(
                chat_id=original_data["chat_id"],
                text=reply.text
            )

        message_id = None

        if hasattr(sent_message, 'message_id'):
            message_id = sent_message.message_id
        elif hasattr(sent_message, 'id'):
            message_id = sent_message.id
        elif hasattr(sent_message, 'mid'):
            message_id = sent_message.mid

        await save_reply_message(
            original_message_id=reply.reply_to_message_id,
            reply_message_id=message_id,
            reply_text=reply.text
        )

        logger.info(f"Reply sent successfully to message {reply.reply_to_message_id}")

        return JSONResponse(
            content={
                "status": "success",
                "message_id": message_id,
                "text": reply.text
            }
        )

    except Exception as e:
        logger.error(f"Failed to send reply: {e}")
        raise HTTPException(status_code=500, detail=str(e))
@router.get("/api/health")
async def health_check():
    return JSONResponse(
        content={
            "status": "healthy",
            "service": "MAX Bot Operator Panel",
            "group_chat_id": app_config.GROUP_CHAT_ID
        }
    )


@router.get("/api/chats")
async def get_chats():
    try:
        chats = await get_all_chats()
        return JSONResponse(content=chats)
    except Exception as e:
        logger.error(f"Error fetching chats: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")