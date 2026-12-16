"""Kleine Webseite zum Anrufen des Agents im Browser: http://localhost:8000

Liefert web/index.html aus und unter /token einen LiveKit-Token für den Raum.
Wird von start.sh mitgestartet.
"""

import os
import secrets
from pathlib import Path

from aiohttp import web
from dotenv import load_dotenv
from livekit import api

_here = Path(__file__).resolve().parent
load_dotenv(_here / ".env")
load_dotenv(_here / ".env.local", override=True)

PORT = int(os.getenv("WEB_PORT", "8000"))


async def index(_: web.Request) -> web.FileResponse:
    return web.FileResponse(_here / "web" / "index.html")


async def token(_: web.Request) -> web.Response:
    room = f"hotline-{secrets.token_hex(3)}"
    jwt = (
        api.AccessToken(os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"])
        .with_identity(f"anrufer-{secrets.token_hex(3)}")
        .with_name("Anrufer")
        .with_grants(api.VideoGrants(room_join=True, room=room))
        .to_jwt()
    )
    return web.json_response({"url": os.environ["LIVEKIT_URL"], "token": jwt, "room": room})


app = web.Application()
app.router.add_get("/", index)
app.router.add_get("/token", token)

if __name__ == "__main__":
    print(f"Anruf-Seite: http://localhost:{PORT}")
    web.run_app(app, host="127.0.0.1", port=PORT, print=None)
