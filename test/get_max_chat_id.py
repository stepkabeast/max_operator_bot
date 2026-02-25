import asyncio
from maxapi import Bot, Dispatcher
from maxapi.types import MessageCreated

BOT_TOKEN = "f9LHodD0cOLKCuyz2cYhO6dId7th-pGyF-hF9dqcLPQtTJDpy4TP_o7N4dLQRMKt-eORf-cifHG5Gy18RG1W"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

@dp.message_created()
async def handle_message(event: MessageCreated):
    # Собираем возможные источники ID чата
    sources = {}

    if hasattr(event, 'chat_id'):
        sources['event.chat_id'] = event.chat_id
    if hasattr(event, 'chat') and event.chat is not None:
        sources['event.chat.id'] = event.chat.id
    if hasattr(event.message, 'chat_id'):
        sources['event.message.chat_id'] = event.message.chat_id
    if hasattr(event.message, 'chat') and event.message.chat is not None:
        sources['event.message.chat.id'] = event.message.chat.id
    if hasattr(event.message, 'recipient'):
        sources['event.message.recipient'] = event.message.recipient
    if hasattr(event.message, 'sender'):
        sources['event.message.sender'] = event.message.sender

    # Формируем ответ
    if sources:
        lines = [f"{path}: {value}" for path, value in sources.items()]
        await event.message.answer("Найденные ID:\n" + "\n".join(lines))
        for line in lines:
            print(line)
    else:
        await event.message.answer("Не удалось найти ID чата")
        print("Ничего не найдено")

async def main():
    await bot.delete_webhook()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())