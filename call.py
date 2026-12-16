"""Startet einen Testanruf: neuer Raum, Hotline und simulierter Anrufer treten bei.

    uv run call.py 1          # Persona 1 bis 5 aus CALLING_AGENTS.md
    uv run call.py --list     # Personas anzeigen

Voraussetzung: ./start.sh (Hotline) und uv run caller.py dev (Anrufer) laufen.
Zum Mithören: http://localhost:8000 zeigt nur neue Räume, also lieber `./token.sh <raum>` und dem Raum beitreten.
"""

import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

from dotenv import load_dotenv
from livekit import api

from caller import CALLER_AGENT_NAME, load_personas

_here = Path(__file__).resolve().parent
load_dotenv(_here / ".env")
load_dotenv(_here / ".env.local", override=True)


async def main(persona: str) -> None:
    room = f"testanruf-{persona}-{secrets.token_hex(3)}"
    lk = api.LiveKitAPI(os.environ["LIVEKIT_URL"], os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"])
    try:
        # Raum anlegen: die Hotline (ohne agent_name) wird automatisch dispatcht.
        await lk.room.create_room(api.CreateRoomRequest(name=room))
        await lk.agent_dispatch.create_dispatch(
            api.CreateAgentDispatchRequest(
                agent_name=CALLER_AGENT_NAME, room=room, metadata=json.dumps({"persona": persona})
            )
        )
    finally:
        await lk.aclose()
    print(f"Testanruf gestartet: Raum {room}, Persona {persona}")
    print("Gespräch im Log von caller.py, danach Audit-Log im Agent Desk prüfen.")


if __name__ == "__main__":
    personas = load_personas()
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg not in personas:
        for number, text in personas.items():
            print(f"{number}: {text.splitlines()[0].removeprefix('## ')}")
        sys.exit(0 if arg == "--list" else 1)
    asyncio.run(main(arg))
