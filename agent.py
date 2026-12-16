"""SpreeAir Umbuchungs-Hotline: Voice Agent mit LiveKit und Deepslate.

Starten:
    ./start.sh                     # lokaler LiveKit-Server plus Agent
    uv run agent.py console        # direkt im Terminal sprechen, ohne Server
"""

import logging
import os
from pathlib import Path

import certifi

# Manche Python-Installationen (z. B. von python.org auf macOS) bringen keine Root-Zertifikate mit,
# dann scheitert die TLS-Verbindung zu Deepslate. certifi liefert sie mit. Ein eigenes SSL_CERT_FILE hat Vorrang.
os.environ.setdefault("SSL_CERT_FILE", certifi.where())

from dotenv import load_dotenv
from livekit import agents, rtc
from livekit.agents import Agent, AgentServer, AgentSession, RunContext, function_tool, room_io
from livekit.agents.job import DEFAULT_PARTICIPANT_KINDS

from deepslate.livekit import (
    ElevenLabsTtsConfig,
    HostedTtsConfig,
    HostedTtsMode,
    RealtimeModel,
)

from spreeair import SpreeAir, as_text

_here = Path(__file__).resolve().parent
load_dotenv(_here / ".env")
load_dotenv(_here / ".env.local", override=True)

logger = logging.getLogger("spreeair-agent")

# Hier beginnt eure Arbeit: Wie soll sich der Agent am Telefon verhalten?
INSTRUCTIONS = (
    "Du arbeitest an der Umbuchungs-Hotline der Airline SpreeAir. "
    "Am Flughafen BER wird gestreikt, viele Passagiere sind gestrandet. "
    "Antworte kurz, freundlich und auf Deutsch."
)


def tts_config():
    """Stimme aus der Umgebung wählen."""
    voice_id = os.getenv("DEEPSLATE_HOSTED_VOICE_ID")
    if voice_id:
        return HostedTtsConfig(voice_id=voice_id, mode=HostedTtsMode.HIGH_QUALITY)
    if os.getenv("ELEVENLABS_API_KEY") and os.getenv("ELEVENLABS_VOICE_ID"):
        return ElevenLabsTtsConfig.from_env()
    logger.warning("Keine Stimme konfiguriert (DEEPSLATE_HOSTED_VOICE_ID): der Agent spricht nicht.")
    return None


class Hotline(Agent):
    def __init__(self, api: SpreeAir) -> None:
        super().__init__(instructions=INSTRUCTIONS)
        self.api = api

    # Zwei Beispiel-Tools. Die übrigen Endpoints aus /docs baut ihr nach demselben Muster.

    @function_tool()
    async def passagier_suchen(self, context: RunContext, nachname: str, vorname: str = "") -> str:
        """Sucht Passagiere nach Nachname, optional mit Vorname.

        Args:
            nachname: Nachname des Passagiers
            vorname: Vorname des Passagiers, falls bekannt
        """
        result = await self.api.get("/passagiere", {"nachname": nachname, "vorname": vorname})
        logger.info("passagier_suchen %s %s -> %s", vorname, nachname, result["status"])
        return as_text(result)

    @function_tool()
    async def rueckruf_anlegen(
        self, context: RunContext, passagier_id: str, grund: str, zusammenfassung: str
    ) -> str:
        """Legt einen Rückruf durch einen SpreeAir-Mitarbeiter an.

        Args:
            passagier_id: ID des Passagiers, zum Beispiel P-1234
            grund: Kurzer Grund für den Rückruf
            zusammenfassung: Zusammenfassung des Anliegens für den Mitarbeiter
        """
        body = {"passagierId": passagier_id, "grund": grund, "zusammenfassung": zusammenfassung}
        result = await self.api.post("/rueckruf", body)
        logger.info("rueckruf_anlegen %s -> %s", passagier_id, result["status"])
        return as_text(result)


server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: agents.JobContext) -> None:
    api = SpreeAir()
    ctx.add_shutdown_callback(api.close)

    session = AgentSession(
        llm=RealtimeModel(
            system_prompt=INSTRUCTIONS,
            model=os.getenv("DEEPSLATE_MODEL") or None,
            tts_config=tts_config(),
        ),
    )
    await session.start(
        room=ctx.room,
        agent=Hotline(api),
        # Auch Agent-Teilnehmer zulassen, damit die simulierten Anrufer aus caller.py anrufen können.
        room_options=room_io.RoomOptions(
            participant_kinds=[*DEFAULT_PARTICIPANT_KINDS, rtc.ParticipantKind.PARTICIPANT_KIND_AGENT],
        ),
    )
    await session.generate_reply(instructions="Begrüße die anrufende Person kurz als SpreeAir-Hotline.")


if __name__ == "__main__":
    agents.cli.run_app(server)
