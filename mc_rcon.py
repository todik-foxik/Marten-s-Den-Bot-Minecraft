import asyncio
import os
import socket
import struct

RCON_HOST = os.getenv("RCON_HOST", "127.0.0.1")
RCON_PORT = int(os.getenv("RCON_PORT", "25835"))
RCON_PASS = os.getenv("RCON_PASS", "")
RCON_TIMEOUT = 5


def _pack(req_id: int, pkt_type: int, payload: str) -> bytes:
    body = payload.encode("utf-8") + b"\x00\x00"
    return struct.pack("<iii", len(body) + 8, req_id, pkt_type) + body


def _read_exact(sock: socket.socket, n: int) -> bytes:
    data = bytearray()
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("RCON соединение закрыто сервером")
        data.extend(chunk)
    return bytes(data)


def _read_packet(sock: socket.socket) -> tuple[int, int, str]:
    (pkt_len,) = struct.unpack("<i", _read_exact(sock, 4))
    raw_body = _read_exact(sock, pkt_len)
    req_id, pkt_type = struct.unpack("<ii", raw_body[:8])
    text = raw_body[8:-2].decode("utf-8", errors="replace")
    return req_id, pkt_type, text


def _run_rcon_sync(command: str) -> str:
    if not RCON_PASS:
        return "ERROR: RCON_PASS не задан"
    with socket.create_connection((RCON_HOST, RCON_PORT), timeout=RCON_TIMEOUT) as sock:
        sock.settimeout(RCON_TIMEOUT)
        sock.sendall(_pack(1, 3, RCON_PASS))
        auth_id, _, _ = _read_packet(sock)
        if auth_id == -1:
            return "ERROR: Неверный пароль RCON"
        sock.sendall(_pack(2, 2, command))
        _, _, response = _read_packet(sock)
        return response


async def send_mc_command(command: str) -> str:
    try:
        return await asyncio.to_thread(_run_rcon_sync, command)
    except Exception as e:
        print(f"[RCON ERROR] {type(e).__name__}")  # без деталей, чтобы не светить адрес в логах
        return "ERROR: RCON недоступен"
