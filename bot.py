import asyncio
import hmac
import json
import os
import re

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from mc_rcon import send_mc_command

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
PORT = int(os.getenv("PORT", "10000"))

# SERVICE_KEYS='{"Minecraft Сервер": "длинный_ключ", "Сайт / Анкеты": "другой_ключ"}'
_raw_keys = os.getenv("SERVICE_KEYS", "").strip() or "{}"
try:
    _service_map = json.loads(_raw_keys)
except json.JSONDecodeError as e:
    raise SystemExit(f"SERVICE_KEYS в Render не JSON: {e}. Пример: {{\"Minecraft Сервер\": \"ключ\"}}")
SERVICE_KEYS = {key: name for name, key in _service_map.items() if key}

NICK_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")
ALLOWED_ACTIONS = {"wl", "anketa"}

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


def _valid_nick(nick: str) -> bool:
    return bool(NICK_RE.fullmatch(nick))


def _find_service(api_key: str) -> str | None:
    for key, name in SERVICE_KEYS.items():
        if hmac.compare_digest(api_key.encode(), key.encode()):
            return name
    return None


@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(f"Привет! Я бот заявок Marten's Den.\nТвой ID: `{message.from_user.id}`", parse_mode="Markdown")


@dp.message(Command("mc"))
async def cmd_mc(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    command = (message.text or "").removeprefix("/mc").strip()
    if not command or len(command) > 200:
        await message.answer("Напиши команду, например: /mc list")
        return
    res = await send_mc_command(command)
    await message.answer(f"Ответ сервера:\n{res or 'OK'}")


@dp.callback_query(F.data.startswith("approve:"))
async def on_approve(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Не для тебя!", show_alert=True)
        return
    _, action, nick = callback.data.split(":", 2)
    if action not in ALLOWED_ACTIONS or not _valid_nick(nick):
        await callback.answer("Некорректные данные", show_alert=True)
        return
    if action == "wl":
        await send_mc_command(f"wl-approve {nick}")
    else:
        await send_mc_command(f"anketa-approve {nick}")
    await callback.message.edit_text(f"{callback.message.text}\n\n✅ Одобрено ({nick})")
    await callback.answer("Выполнено!")


@dp.callback_query(F.data.startswith("deny:"))
async def on_deny(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Не для тебя!", show_alert=True)
        return
    _, action, nick = callback.data.split(":", 2)
    if action not in ALLOWED_ACTIONS or not _valid_nick(nick):
        await callback.answer("Некорректные данные", show_alert=True)
        return
    if action == "anketa":
        await send_mc_command(f"anketa-deny {nick}")
    await callback.message.edit_text(f"{callback.message.text}\n\n❌ Отклонено ({nick})")
    await callback.answer("Отклонено")


async def handle_api_send(request: web.Request):
    service_name = _find_service(request.headers.get("X-Api-Key", ""))
    if not service_name:
        return web.json_response({"ok": False, "error": "Invalid X-Api-Key"}, status=401)

    data = await request.json()
    event_type = data.get("type", "message")
    nick = str(data.get("nick", ""))
    text = str(data.get("text", ""))[:3500]
    chat_id = data.get("chat_id", ADMIN_ID)

    if event_type in ALLOWED_ACTIONS:
        if not _valid_nick(nick):
            return web.json_response({"ok": False, "error": "Bad nick"}, status=400)
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Одобрить", callback_data=f"approve:{event_type}:{nick}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"deny:{event_type}:{nick}"),
        ]])
        await bot.send_message(chat_id, f"📩 Заявка ({service_name})\nИгрок: {nick}\n{text}", reply_markup=kb)
    else:
        await bot.send_message(chat_id, f"🔔 [{service_name}]\n{text}")
    return web.json_response({"ok": True})


async def handle_health(request: web.Request):
    return web.Response(text="Bot is alive!")


POLL_SECONDS = 60
_poll_task = None


async def poll_anketas():
    """Раз в минуту спрашивает у сервера список ожидающих анкет через RCON."""
    seen: set[str] = set()
    while True:
        try:
            res = await send_mc_command("anketa-list")
            current: set[str] = set()
            for line in res.splitlines():
                parts = line.strip().split("|", 3)
                if len(parts) < 2 or parts[0] != "ANKETA":
                    continue
                nick = parts[1]
                sent = parts[2] if len(parts) > 2 else ""
                title = parts[3] if len(parts) > 3 else ""
                if not _valid_nick(nick):
                    continue
                key = f"{nick}|{sent}"  # одна и та же заявка = один ник + время отправки
                current.add(key)
                if key in seen:
                    continue
                seen.add(key)
                kb = InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="✅ Одобрить", callback_data=f"approve:anketa:{nick}"),
                    InlineKeyboardButton(text="❌ Отклонить", callback_data=f"deny:anketa:{nick}"),
                ]])
                await bot.send_message(
                    ADMIN_ID,
                    f"📩 Заявка (анкета в игре)\nИгрок: {nick}\nТема: {title or '—'}",
                    reply_markup=kb,
                )
            print(f"[POLL] в ожидании: {len(current)}")
            # если заявка ушла с сервера (одобрена или отклонена), можно принять её снова
            seen &= current
        except Exception as e:
            print(f"[POLL ERROR] {type(e).__name__}")
        await asyncio.sleep(POLL_SECONDS)


async def main():
    app = web.Application()
    app.router.add_get("/", handle_health)
    app.router.add_post("/api/send", handle_api_send)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    print(f"API запущен на порту {PORT}")
    await bot.delete_webhook(drop_pending_updates=True)
    global _poll_task
    _poll_task = asyncio.create_task(poll_anketas())  # ссылку храним, иначе задачу может собрать GC
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
