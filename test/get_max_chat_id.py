import asyncio
from maxapi import Bot, Dispatcher
from maxapi.types import MessageCreated, Command

# Токен от бота для ФКР чата в MAX
# BOT_TOKEN = "f9LHodD0cOLKCuyz2cYhO6dId7th-pGyF-hF9dqcLPQtTJDpy4TP_o7N4dLQRMKt-eORf-cifHG5Gy18RG1W"
BOT_TOKEN="f9LHodD0cOLKCuyz2cYhO6dId7th-pGyF-hF9dqcLPQtTJDpy4TP_o7N4dLQRMKt-eORf-cifHG5Gy18RG1W"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

@dp.message_created(Command('chatid'))
async def handle_command(event: MessageCreated):
    chat_id = event.message.recipient.chat_id
    await event.message.answer(f"Chat ID: {chat_id}")
    print(f"Ответил на команду /chatid: {chat_id}")

async def main():
    await bot.delete_webhook()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())