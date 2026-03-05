from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional

class IncomingMessage(BaseModel):
    """Модель входящего сообщения от MAX"""
    message_id: str  # Изменено с int на str
    chat_id: int
    user_id: int
    user_name: str
    text: str
    timestamp: datetime = Field(default_factory=datetime.now)
    chat_name: str

class ReplyRequest(BaseModel):
    """Модель запроса на отправку ответа от оператора"""
    reply_to_message_id: str  # ID сообщения (строка)
    text: str = Field(..., min_length=1, max_length=4096)

    def validate_text(cls, v):
        v = v.strip()
        if not v:
            raise ValueError('Text cannot be empty')
        return v

class MessageResponse(BaseModel):
    """Модель ответа API с информацией о сообщении"""
    id: str  # Изменено с int на str
    user_name: str
    text: str
    timestamp: str
    chat_name: str