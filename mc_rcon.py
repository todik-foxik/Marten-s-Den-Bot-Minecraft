import asyncio
import socket
import struct

RCON_HOST = "fra32.joinserver.xyz:25852"
RCON_PORT = 25613
RCON_PASS = "NI3trFbVzI"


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
    raw_len = _read_exact(sock, 4)
    (pkt_len,) = struct.unpack("<i", raw_len)
    raw_body = _read_exact(sock, pkt_len)
    req_id, pkt_type = struct.unpack("<ii", raw_body[:8])
    text = raw_body[8:-2].decode("utf-8", errors="replace")
    return req_id, pkt_type, text


def _run_rcon_sync(command: str) -> str:
    with socket.create_connection((RCON_HOST, RCON_PORT), timeout=5) as sock:
        sock.settimeout(5)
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
        print(f"[RCON ERROR] {e}")
        return f"ERROR: {e}"
