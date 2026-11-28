import os
import socket
import json
import asyncio

MAIN_SOCK = "/tmp/keode_main.sock" if os.name != "nt" else "main"
APP_SOCK = "/tmp/keode_app.sock" if os.name != "nt" else "app"

TCP_HOST = "127.0.0.1"
PORTS = {"main": 19471, "app": 19472}
USE_UNIX = hasattr(socket, "AF_UNIX") and os.name != "nt"


def _addr(path):
    if USE_UNIX:
        return path
    return (TCP_HOST, PORTS.get(path, 19471))


def cleanup(path):
    if not USE_UNIX:
        return
    try:
        os.unlink(path)
    except Exception:
        pass


def encode(msg):
    return (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")


async def connect(path, timeout=3.0):
    if USE_UNIX:
        coro = asyncio.open_unix_connection(_addr(path))
    else:
        host, port = _addr(path)
        coro = asyncio.open_connection(host, port)
    return await asyncio.wait_for(coro, timeout=timeout)


async def write_msg(writer, msg):
    writer.write(encode(msg))
    await writer.drain()


async def read_msg(reader, timeout=10.0):
    try:
        line = await asyncio.wait_for(reader.readline(), timeout=timeout)
    except (asyncio.TimeoutError, ConnectionResetError, BrokenPipeError, OSError):
        return None
    if not line:
        return None
    try:
        return json.loads(line.decode("utf-8").strip())
    except Exception:
        return None


async def send(path, msg):
    try:
        reader, writer = await connect(path)
        await write_msg(writer, msg)
        writer.close()
        return True
    except Exception:
        return False


async def request(path, msg, timeout=10.0):
    try:
        reader, writer = await connect(path)
    except Exception:
        return None
    try:
        await write_msg(writer, msg)
        return await read_msg(reader, timeout=timeout)
    except Exception:
        return None
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def serve(path, handler, state):
    async def client_connected(reader, writer):
        state.setdefault("conns", set()).add(writer)
        try:
            while not state.get("stop"):
                msg = await read_msg(reader, timeout=180)
                if msg is None:
                    break
                mid = msg.get("id")
                try:
                    result = handler(msg)
                    if asyncio.iscoroutine(result):
                        result = await result
                except Exception as exc:
                    result = {"type": "error", "msg": str(exc), "id": mid}
                if result is None:
                    continue
                if isinstance(result, dict) and mid is not None:
                    result.setdefault("id", mid)
                try:
                    await write_msg(writer, result)
                except Exception:
                    break
        finally:
            state.get("conns", set()).discard(writer)
            try:
                writer.close()
            except Exception:
                pass

    if USE_UNIX:
        cleanup(path)
        server = await asyncio.start_unix_server(client_connected, path=_addr(path))
        try:
            os.chmod(path, 0o600)
        except Exception:
            pass
    else:
        host, port = _addr(path)
        server = await asyncio.start_server(client_connected, host, port)

    state["server"] = server
    return server


async def broadcast(writers, msg):
    for w in list(writers):
        try:
            await write_msg(w, msg)
        except Exception:
            writers.discard(w)
