import asyncio
import os
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiomcrcon import Client as RconClient

# === НАСТРОЙКИ (заполни или укажи в Variables на Sliplane) ===
BOT_TOKEN = os.getenv("BOT_TOKEN", "ТВОЙ_ТОКЕН_БОТА")
ADMIN_ID = int(os.getenv("ADMIN_ID", "123456789"))  # Твой Telegram ID

MC_HOST = os.getenv("MC_HOST", "ip_твоего_сервера")
MC_RCON_PORT = int(os.getenv("MC_RCON_PORT", "25575"))
MC_RCON_PASS = os.getenv("MC_RCON_PASS", "пароль_rcon")

WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "super_secret_123")  # Секретный ключ от спама
WEB_PORT = int(os.getenv("PORT", "8080"))

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


async def send_rcon_command(command: str) -> str:
    """Отправляет команду на Minecraft-сервер через RCON."""
    client = RconClient(MC_HOST, MC_RCON_PORT, MC_RCON_PASS)
    try:
        await client.connect()
        response, _ = await client.send_cmd(command)
        return response
    finally:
        await client.close()


def get_anketa_keyboard(nickname: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Одобрить", callback_data=f"anketa_ok:{nickname}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"anketa_no:{nickname}")
        ]
    ])


# === TELEGRAM КОМАНДЫ И КНОПКИ ===

@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer("Привет! Бот приёма анкет Лисявки работает 🦊")


@dp.message(Command("rcon"))
async def cmd_rcon_test(message: Message):
    """Проверка связи с сервером: /rcon list"""
    if message.from_user.id != ADMIN_ID:
        return
    cmd = message.text.removeprefix("/rcon").strip() or "list"
    try:
        res = await send_rcon_command(cmd)
        await message.answer(f"Ответ сервера:\n<code>{res or 'OK'}</code>", parse_mode="HTML")
    except Exception as e:
        await message.answer(f"Ошибка RCON: <code>{e}</code>", parse_mode="HTML")


@dp.callback_query(F.data.startswith("anketa_ok:"))
async def on_approve(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа!", show_alert=True)
        return

    nickname = callback.data.split(":", 1)[1]
    try:
        await send_rcon_command(f"anketa-approve {nickname}")
        await callback.message.edit_text(
            callback.message.text + f"\n\n✅ <b>ОДОБРЕНО</b> администратором",
            parse_mode="HTML"
        )
        await callback.answer(f"Игрок {nickname} одобрен!")
    except Exception as e:
        await callback.answer(f"Ошибка RCON: {e}", show_alert=True)


@dp.callback_query(F.data.startswith("anketa_no:"))
async def on_deny(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа!", show_alert=True)
        return

    nickname = callback.data.split(":", 1)[1]
    try:
        await send_rcon_command(f"anketa-deny {nickname}")
        await callback.message.edit_text(
            callback.message.text + f"\n\n❌ <b>ОТКЛОНЕНО</b> администратором",
            parse_mode="HTML"
        )
        await callback.answer(f"Заявка {nickname} отклонена.")
    except Exception as e:
        await callback.answer(f"Ошибка RCON: {e}", show_alert=True)


# === HTTP-ЭНДПОИНТ ДЛЯ ПРИЁМА АНКЕТЫ С СЕРВЕРА ===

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


async def handle_health(request: web.Request) -> web.Response:
    return web.Response(text="OK")


async def main():
    # Запускаем веб-сервер для приёма анкет от Minecraft
    app = web.Application()
    app.router.add_get("/", handle_health)
    app.router.add_post("/anketa", handle_new_anketa)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", WEB_PORT)
    await site.start()

    # Запускаем поллинг Telegram-бота
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
