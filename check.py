"""Prüft, ob .env.local stimmt und die SpreeAir-Schnittstelle erreichbar ist. Ändert nichts.

    uv run check.py
"""

import asyncio
from pathlib import Path

from dotenv import load_dotenv

from spreeair import SpreeAir

_here = Path(__file__).resolve().parent
load_dotenv(_here / ".env")
load_dotenv(_here / ".env.local", override=True)


async def main() -> None:
    api = SpreeAir()
    try:
        for path in ("/regeln", "/lage"):
            result = await api.get(path)
            ok = "ok    " if result["status"] == 200 else "FEHLER"
            print(f"{ok} GET {path}: {result['status']}")
            if result["status"] != 200:
                print(f"       {result['body']}")
    finally:
        await api.close()


asyncio.run(main())
