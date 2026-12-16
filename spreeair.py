"""Kleiner Client für die SpreeAir Partner-Schnittstelle.

Doku: {SPREEAIR_BASE_URL ohne /api/v1}/docs
Jede Anfrage schickt den Header X-SpreeAir-Key mit eurem Team-Key.
"""

import asyncio
import json
import logging
import os
import time
from typing import Any

import httpx

# Wie lange auf eine Antwort gewartet wird, in Sekunden.
TIMEOUT_S = 30.0
# Bei 429 (ZU_VIELE_ANFRAGEN) so lange wiederholen, höchstens so viele Sekunden insgesamt warten.
# Bleibt unter der 30-Sekunden-Frist von async-tools.
RETRY_BUDGET_S = 20.0

logger = logging.getLogger("spreeair-api")


class SpreeAir:
    def __init__(self) -> None:
        base_url = os.getenv("SPREEAIR_BASE_URL", "").rstrip("/")
        key = os.getenv("SPREEAIR_KEY", "")
        if not base_url or not key:
            raise RuntimeError("SPREEAIR_BASE_URL und SPREEAIR_KEY in .env.local eintragen.")
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers={"X-SpreeAir-Key": key},
            timeout=TIMEOUT_S,
        )
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    async def get(
        self, path: str, params: dict[str, Any] | None = None, max_age: float = 0.0
    ) -> dict[str, Any]:
        """GET. Mit max_age > 0 wird eine erfolgreiche Antwort so viele Sekunden wiederverwendet.

        Die API sperrt schon bei wenigen schnellen Anfragen. Lesende Abfragen dürfen deshalb kurz gecacht werden,
        alles vor einer Buchung fragt mit max_age=0 live nach.
        """
        params = {k: v for k, v in (params or {}).items() if v not in (None, "")}
        key = path + "?" + json.dumps(params, sort_keys=True)
        cached = self._cache.get(key)
        if max_age > 0 and cached and time.monotonic() - cached[0] < max_age:
            return cached[1]
        result = await self._send("GET", path, params=params)
        if result["status"] == 200:
            self._cache[key] = (time.monotonic(), result)
        return result

    async def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return await self._send("POST", path, json=body)

    async def _send(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        """Wie _send_once, wiederholt aber bei 429 mit wachsender Pause, bis RETRY_BUDGET_S aufgebraucht ist."""
        waited, pause = 0.0, 2.0
        while True:
            result = await self._send_once(method, path, **kwargs)
            if result["status"] != 429 or waited + pause > RETRY_BUDGET_S:
                return result
            logger.warning("%s %s: 429, neuer Versuch in %.0f s", method, path, pause)
            await asyncio.sleep(pause)
            waited += pause
            pause = min(pause * 2, 8.0)

    async def _send_once(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        """Gibt immer {"status": <HTTP-Code>, "body": <Antwort>} zurück, auch bei Fehlern."""
        try:
            response = await self._http.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            return {"status": None, "body": {"error": f"{type(error).__name__}: {error}"}}
        try:
            body = response.json()
        except ValueError:
            body = response.text
        return {"status": response.status_code, "body": body}

    async def close(self) -> None:
        await self._http.aclose()


def as_text(result: dict[str, Any]) -> str:
    """Ergebnis als kompakter Text für das Modell."""
    return json.dumps(result, ensure_ascii=False)
