import asyncio
import os
import struct
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command

# === НАСТРОЙКИ ===
BOT_TOKEN = os.getenv("BOT_TOKEN", "ТВОЙ_ТОКЕН_БОТА")
ADMIN_ID = int(os.getenv("ADMIN_ID", "123456789"))

MC_HOST = os.getenv("MC_HOST", "ip_твоего_сервера")
MC_RCON_PORT = int(os.getenv("MC_RCON_PORT", "25575"))
MC_RCON_PASS = os.getenv("MC_RCON_PASS", "пароль_rcon")

WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "super_secret_123")
WEB_PORT = int(os.getenv("PORT", "8080"))

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


async def _send_packet(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, req_id: int, pkt_type: int, payload: str):
    data = payload.encode("utf-8") + b"\x00\x00"
    length = 4 + 4 + len(data)
    packet = struct.pack("<iii", length, req_id, pkt_type) + data
    writer.write(packet)
    await writer.drain()


async def _read_packet(reader: asyncio.StreamReader):
    raw_len = await reader.readexactly(4)
    (length,) = struct.unpack("<i", raw_len)
    body = await reader.readexactly(length)
    req_id, pkt_type = struct.unpack("<ii", body[:8])
    payload = body[8:-2].decode("utf-8", errors="replace")
    return req_id, pkt_type, payload


async def send_rcon_command(command: str) -> str:
    """Отправляет команду на Minecraft-сервер по протоколу RCON."""
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(MC_HOST, MC_RCON_PORT),
        timeout=10
    )
    try:
        # Авторизация (SERVERDATA_AUTH = 3)
        await _send_packet(reader, writer, 1, 3, MC_RCON_PASS)
        auth_id, _, _ = await _read_packet(reader)
        if auth_id == -1:
            raise PermissionError("Неверный пароль RCON (rcon.password)")

        # Отправка команды (SERVERDATA_EXECCOMMAND = 2)
        await _send_packet(reader, writer, 2, 2, command)
        _, _, response = await _read_packet(reader)
        return response.strip()
    finally:
        writer.close()
        await writer.wait_closed()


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


@dp.message(Command("rcon"))
async def cmd_rcon_test(message: Message):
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
            callback.message.text + "\n\n✅ <b>ОДОБРЕНО</b> администратором",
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
            callback.message.text + "\n\n❌ <b>ОТКЛОНЕНО</b> администратором",
            parse_mode="HTML"
        )
        await callback.answer(f"Заявка {nickname} отклонена.")
    except Exception as e:
        await callback.answer(f"Ошибка RCON: {e}", show_alert=True)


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
    app = web.Application()
    app.router.add_get("/", handle_health)
    app.router.add_post("/anketa", handle_new_anketa)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", WEB_PORT)
    await site.start()

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
