import asyncio
import os
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command

# === НАСТРОЙКИ ===
BOT_TOKEN = os.getenv("BOT_TOKEN", "ТВОЙ_ТОКЕН_БОТА")
ADMIN_ID = int(os.getenv("ADMIN_ID", "123456789"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "super_secret_123")
WEB_PORT = int(os.getenv("PORT", "10000"))

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# Очередь команд, которые должен выполнить Minecraft-сервер
command_queue: list[str] = []


def get_anketa_keyboard(nickname: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Одобрить", callback_data=f"anketa_ok:{nickname}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"anketa_no:{nickname}")
        ]
    ])


@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer("Привет! Бот приёма анкет Лисявки работает 🦊")


@dp.callback_query(F.data.startswith("anketa_ok:"))
async def on_approve(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа!", show_alert=True)
        return

    nickname = callback.data.split(":", 1)[1]
    command_queue.append(f"anketa-approve {nickname}")
    await callback.message.edit_text(
        callback.message.text + "\n\n✅ <b>ОДОБРЕНО</b> (команда поставлена в очередь)",
        parse_mode="HTML"
    )
    await callback.answer(f"Игрок {nickname} одобрен!")


@dp.callback_query(F.data.startswith("anketa_no:"))
async def on_deny(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа!", show_alert=True)
        return

    nickname = callback.data.split(":", 1)[1]
    command_queue.append(f"anketa-deny {nickname}")
    await callback.message.edit_text(
        callback.message.text + "\n\n❌ <b>ОТКЛОНЕНО</b> (команда поставлена в очередь)",
        parse_mode="HTML"
    )
    await callback.answer(f"Заявка {nickname} отклонена.")


async def handle_new_anketa(request: web.Request) -> web.Response:
    secret = request.headers.get("X-Secret", "")
    if secret != WEBHOOK_SECRET:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)

    data = await request.json()
    nickname = data.get("nickname", "Unknown")
    title = data.get("title", "Без названия")
    text = data.get("text", "Пусто")

    msg_text = (
        f"📜 <b>Новая анкета на Лисявку!</b>\n\n"
        f"👤 <b>Ник:</b> <code>{nickname}</code>\n"
        f"🏷 <b>Заголовок:</b> {title}\n"
        f"📝 <b>Текст анкеты:</b>\n{text}"
    )

    await bot.send_message(
        chat_id=ADMIN_ID,
        text=msg_text,
        parse_mode="HTML",
        reply_markup=get_anketa_keyboard(nickname)
    )
    return web.json_response({"ok": True})


async def handle_poll_commands(request: web.Request) -> web.Response:
    secret = request.headers.get("X-Secret", "")
    if secret != WEBHOOK_SECRET:
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)

    global command_queue
    cmds = list(command_queue)
    command_queue.clear()
    return web.json_response({"ok": True, "commands": cmds})


async def handle_health(request: web.Request) -> web.Response:
    return web.Response(text="OK")


async def main():
    app = web.Application()
    app.router.add_get("/", handle_health)
    app.router.add_post("/anketa", handle_new_anketa)
    app.router.add_get("/commands", handle_poll_commands)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", WEB_PORT)
    await site.start()

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
