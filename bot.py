import os
import asyncio
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from mc_rcon import send_mc_command

# Берём из переменных окружения Render (или впиши свои значения)
BOT_TOKEN = os.getenv("BOT_TOKEN", "ВСТАВЬ_СЮДА_ТОКЕН_БОТА")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))  # Твой Telegram ID

# Разные ключи для разных сервисов (можешь добавлять сколько угодно)
SERVICE_KEYS = {
    "minecraft_secret_123": "Minecraft Сервер",
    "site_secret_456": "Сайт / Анкеты",
    "other_secret_789": "Другой сервис",
}

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


# --- КОМАНДЫ В TELEGRAM ---
@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        f"Привет! Я единый бот **Marten's Den**.\n"
        f"Твой ID: `{message.from_user.id}`",
        parse_mode="Markdown"
    )


@dp.message(Command("mc"))
async def cmd_mc(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    command = message.text.removeprefix("/mc").strip()
    if not command:
        await message.answer("Напиши команду, например: `/mc list`", parse_mode="Markdown")
        return
    res = await send_mc_command(command)
    await message.answer(f"Ответ сервера:\n`{res or 'OK'}`", parse_mode="Markdown")


# --- НАЖАТИЕ КНОПОК АДМИНОМ (ВАЙТЛИСТ / АНКЕТЫ) ---
@dp.callback_query(F.data.startswith("approve:"))
async def on_approve(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Не для тебя!", show_alert=True)
        return

    _, action, nick = callback.data.split(":", 2)
    if action == "wl":
        await send_mc_command(f"wl-approve {nick}")
    elif action == "anketa":
        await send_mc_command(f"anketa-approve {nick}")

    await callback.message.edit_text(f"{callback.message.text}\n\n✅ **Одобрено** ({nick})", parse_mode="Markdown")
    await callback.answer("Выполнено!")


@dp.callback_query(F.data.startswith("deny:"))
async def on_deny(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Не для тебя!", show_alert=True)
        return

    _, action, nick = callback.data.split(":", 2)
    if action == "anketa":
        await send_mc_command(f"anketa-deny {nick}")

    await callback.message.edit_text(f"{callback.message.text}\n\n❌ **Отклонено** ({nick})", parse_mode="Markdown")
    await callback.answer("Отклонено")


# --- ЕДИНЫЙ API-ВХОД ДЛЯ ВСЕХ СЕРВИСОВ ---
async def handle_api_send(request: web.Request):
    api_key = request.headers.get("X-Api-Key", "")
    service_name = SERVICE_KEYS.get(api_key)
    if not service_name:
        return web.json_response({"ok": False, "error": "Invalid X-Api-Key"}, status=401)

    data = await request.json()
    event_type = data.get("type", "message")  # message | wl | anketa
    nick = data.get("nick", "Без ника")
    text = data.get("text", "")
    chat_id = data.get("chat_id", ADMIN_ID)

    if event_type in ("wl", "anketa"):
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Одобрить", callback_data=f"approve:{event_type}:{nick}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"deny:{event_type}:{nick}"),
        ]])
        msg = f"📩 **Заявка ({service_name})**\nИгрок: `{nick}`\n{text}"
        await bot.send_message(chat_id, msg, reply_markup=kb, parse_mode="Markdown")
    else:
        msg = f"🔔 **[{service_name}]**\n{text}"
        await bot.send_message(chat_id, msg, parse_mode="Markdown")

    return web.json_response({"ok": True})


async def handle_health(request: web.Request):
    return web.Response(text="Bot is alive!")


# --- ЗАПУСК ВЕБ-СЕРВЕРА + БОТА ВМЕСТЕ ---
async def main():
    app = web.Application()
    app.router.add_get("/", handle_health)
    app.router.add_post("/api/send", handle_api_send)

    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"API запущен на порту {port}")

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
