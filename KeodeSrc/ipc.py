import os
import json
import asyncio
from utils import setup_logger

logger = setup_logger("ipc")
SOCKET_FILE = "/tmp/keode_ipc.sock" if os.name != "nt" else "\\\\.\\pipe\\keode_ipc"
IPC_PORT = 19472

async def create_server(message_handler):
    async def handle_client(reader, writer):
        while True:
            line = await reader.readline()
            if not line:
                break
            try:
                data = json.loads(line.decode("utf-8").strip())
                response = await message_handler(data)
                writer.write((json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8"))
                await writer.drain()
            except Exception as e:
                logger.error(f"IPC Server error: {e}")
                err_resp = {"status": "error", "error": str(e)}
                writer.write((json.dumps(err_resp) + "\n").encode("utf-8"))
                await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(handle_client, "127.0.0.1", IPC_PORT)
    logger.info(f"IPC Server listening on port {IPC_PORT}")
    return server

async def send_command(payload, timeout=10):
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", IPC_PORT), timeout=3)
        msg = json.dumps(payload, ensure_ascii=False) + "\n"
        writer.write(msg.encode("utf-8"))
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), timeout=timeout)
        writer.close()
        await writer.wait_closed()
        if not line:
            return None
        return json.loads(line.decode("utf-8").strip())
    except Exception as e:
        logger.warning(f"IPC send_command error: {e}")
        return {"status": "error", "error": str(e)}
