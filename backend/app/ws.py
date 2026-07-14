"""WebSocket status hub: pushes every channel's status to all connected UIs
whenever something changes (takes, overlays, outputs, start/stop) and every
2s as a heartbeat."""

import asyncio
import json
import logging

from fastapi import WebSocket, WebSocketDisconnect

from .engine.channel import registry

log = logging.getLogger("ws")


class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def install(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        registry.set_notifier(self.notify_threadsafe)

    def notify_threadsafe(self):
        """Callable from any thread (the engines run in threads)."""
        if self.loop and not self.loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.broadcast(), self.loop)

    async def broadcast(self):
        if not self.clients:
            return
        msg = json.dumps({"type": "status",
                          "channels": await asyncio.to_thread(registry.statuses)})
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(msg)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def handle(self, ws: WebSocket):
        await ws.accept()
        self.clients.add(ws)
        try:
            await ws.send_text(json.dumps(
                {"type": "status",
                 "channels": await asyncio.to_thread(registry.statuses)}))
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            self.clients.discard(ws)

    async def heartbeat(self):
        while True:
            await asyncio.sleep(2)
            await self.broadcast()


hub = Hub()
