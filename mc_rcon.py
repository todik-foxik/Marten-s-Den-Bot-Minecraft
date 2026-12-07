import asyncio
from mcrcon import MCRcon

RCON_HOST = "103.252.89.58"
RCON_PORT = 25613
RCON_PASS = "NI3trFbVzI"


def _run_rcon_sync(command: str) -> str:
    mcr = MCRcon(RCON_HOST, RCON_PASS, port=RCON_PORT, tlsmode=0)
    mcr.connect()
    try:
        return mcr.command(command)
    finally:
        mcr.disconnect()


async def send_mc_command(command: str) -> str:
    try:
        return await asyncio.to_thread(_run_rcon_sync, command)
    except Exception as e:
        print(f"[RCON ERROR] {e}")
        return f"ERROR: {e}"
