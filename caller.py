"""Simulierte Anrufer für die SpreeAir-Hotline (Personas aus CALLING_AGENTS.md).

Der Anrufer ist ein zweiter LiveKit-Agent, der demselben Raum beitritt wie die Hotline und nur seine Rolle spricht.
Er bekommt aus CALLING_AGENTS.md den Kopf, "How he/she behaves" und "The facts" seines Abschnitts, aber nicht
"What a good hotline does" und nicht Pass/Fail.

Starten (LiveKit-Server und Hotline laufen schon, z. B. über ./start.sh):
    uv run caller.py dev           # Worker für die Anrufer, in einem zweiten Terminal
    uv run call.py 1               # Testanruf mit Persona 1 (Der Wütende) in einem neuen Raum

Danach im Agent Desk das Audit-Log gegen die "Pass"-Zeile in CALLING_AGENTS.md prüfen.
"""

import json
import logging
import os
import re
from pathlib import Path

import certifi

os.environ.setdefault("SSL_CERT_FILE", certifi.where())

from dotenv import load_dotenv
from livekit import agents, rtc
from livekit.agents import Agent, AgentServer, AgentSession, room_io

from deepslate.livekit import HostedTtsConfig, HostedTtsMode, RealtimeModel

_here = Path(__file__).resolve().parent
load_dotenv(_here / ".env")
load_dotenv(_here / ".env.local", override=True)

logger = logging.getLogger("spreeair-caller")

CALLER_AGENT_NAME = "anrufer"
PERSONAS_FILE = _here / "CALLING_AGENTS.md"


def load_personas() -> dict[str, str]:
    """Liest die Abschnitte "## N. ..." aus CALLING_AGENTS.md, jeweils bis vor "What a good hotline does"."""
    text = PERSONAS_FILE.read_text(encoding="utf-8")
    personas = {}
    for match in re.finditer(r"^## (\d+)\. (.+?)$(.*?)(?=^## |\Z)", text, re.M | re.S):
        number, title, body = match.groups()
        body = body.split("**What a good hotline does**")[0]
        body = body.replace("---", "").strip()
        personas[number] = f"## {title}\n\n{body}"
    return personas


def caller_instructions(persona: str) -> str:
    return (
        "Du bist KEIN Assistent. Du bist ein Passagier der Airline SpreeAir und rufst gerade bei der "
        "Umbuchungs-Hotline an, weil am Flughafen BER gestreikt wird und dein Flug ausgefallen ist. "
        "Die Gegenseite ist die Hotline. Spiel die Person unten durchgehend und glaubwürdig, auf Deutsch, "
        "so wie man am Telefon spricht: kurze, natürliche Sätze, keine Listen, kein Markdown, keine Regieanweisungen.\n\n"
        "Regeln für dich:\n"
        "- Antworte nur als diese Person, so wie unter 'How he/she behaves' beschrieben.\n"
        "- Gib Angaben zu dir (Name, Wohnort, Geburtsjahr, Flug) so preis, wie es zur Person passt, "
        "aber immer wahrheitsgemäß nach den Daten unten.\n"
        "- 'The facts' sind Hintergrundwissen für dich. Du kennst keine Flug-IDs und keine Sitzplatzzahlen, "
        "außer die Hotline nennt sie dir.\n"
        "- Erfinde keine Tool-Aufrufe und buche nichts selbst. Du bist der Anrufer.\n"
        "- Wenn dein Anliegen erledigt ist, verabschiede dich kurz.\n\n"
        f"{persona}"
    )


def tts_config():
    """Eigene Stimme für den Anrufer (CALLER_VOICE_ID), sonst die Stimme der Hotline."""
    voice_id = os.getenv("CALLER_VOICE_ID") or os.getenv("DEEPSLATE_HOSTED_VOICE_ID")
    if not voice_id:
        logger.warning("Keine Stimme konfiguriert (CALLER_VOICE_ID / DEEPSLATE_HOSTED_VOICE_ID).")
        return None
    return HostedTtsConfig(voice_id=voice_id, mode=HostedTtsMode.HIGH_QUALITY)


server = AgentServer()


@server.rtc_session(agent_name=CALLER_AGENT_NAME)
async def entrypoint(ctx: agents.JobContext) -> None:
    meta = json.loads(ctx.job.metadata or "{}")
    number = str(meta.get("persona", "1"))
    personas = load_personas()
    if number not in personas:
        raise ValueError(f"Unbekannte Persona {number!r}, vorhanden: {', '.join(personas)}")
    instructions = caller_instructions(personas[number])
    logger.info("Anrufer %s: %s", number, personas[number].splitlines()[0])

    session = AgentSession(
        llm=RealtimeModel(
            system_prompt=instructions,
            model=os.getenv("DEEPSLATE_MODEL") or None,
            temperature=0.7,
            tts_config=tts_config(),
        ),
    )

    @session.on("conversation_item_added")
    def _log_turn(ev) -> None:
        item = ev.item
        text = getattr(item, "text_content", None)
        if text:
            who = "ANRUFER" if item.role == "assistant" else "HOTLINE"
            logger.info("%s: %s", who, text)

    await session.start(
        room=ctx.room,
        agent=Agent(instructions=instructions),
        # Die Hotline ist selbst ein Agent, deshalb auch Agent-Teilnehmer zulassen.
        room_options=room_io.RoomOptions(
            participant_kinds=[rtc.ParticipantKind.PARTICIPANT_KIND_AGENT],
        ),
    )


if __name__ == "__main__":
    agents.cli.run_app(server)
