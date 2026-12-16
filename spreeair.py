"""Kleiner Client für die SpreeAir Partner-Schnittstelle.

Doku: {SPREEAIR_BASE_URL ohne /api/v1}/docs
Jede Anfrage schickt den Header X-SpreeAir-Key mit eurem Team-Key.
"""

import json
import os
from typing import Any

import httpx

# Wie lange auf eine Antwort gewartet wird, in Sekunden.
TIMEOUT_S = 10.0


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

    async def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = {k: v for k, v in (params or {}).items() if v not in (None, "")}
        return await self._send("GET", path, params=params)

    async def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return await self._send("POST", path, json=body)

    async def _send(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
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
