import os
import sqlite3

from fastapi import FastAPI, WebSocket
from pydantic import BaseModel

app = FastAPI(title="Искусство войны: проверка среды")


class Health(BaseModel):
    status: str
    sqlite: str


@app.get("/api/health", response_model=Health)
def health() -> Health:
    database = os.environ.get("SQLITE_PATH", ":memory:")
    with sqlite3.connect(database) as connection:
        (version,) = connection.execute("SELECT sqlite_version()").fetchone()
    return Health(status="ok", sqlite=version)


@app.websocket("/api/ws")
async def websocket_smoke(ws: WebSocket) -> None:
    await ws.accept()
    await ws.send_json({"type": "ready", "stage": "environment-smoke"})
    await ws.close()
