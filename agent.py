"""SpreeAir Umbuchungs-Hotline: Voice Agent mit LiveKit und Deepslate.

Starten:
    ./start.sh                     # lokaler LiveKit-Server plus Agent
    uv run agent.py console        # direkt im Terminal sprechen, ohne Server
"""

import asyncio
import difflib
import json
import logging
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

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

from spreeair import SpreeAir

_here = Path(__file__).resolve().parent
load_dotenv(_here / ".env")
load_dotenv(_here / ".env.local", override=True)

logger = logging.getLogger("spreeair-agent")

BERLIN = ZoneInfo("Europe/Berlin")

# Ziele innerhalb Deutschlands (Bahn-Gutschein möglich). IATA-Codes deutscher Flughäfen.
DEUTSCHE_ZIELE = {
    "BER", "MUC", "FRA", "HAM", "CGN", "DUS", "STR", "HAJ", "NUE", "LEJ", "DRS", "BRE", "DTM",
    "FMO", "PAD", "SCN", "FDH", "KSF", "ERF", "RLG", "HHN", "NRN", "FMM", "GWT", "HDF", "SXF",
}

# Laut Regeln sind auf jedem Flug bis zu 2 freie Plätze für Passagiere mit Anschlussflug und allein reisende
# Kinder reserviert. Alle anderen bekommen nur die übrigen (sonst 409 NUR_PRIORITAET).
VORRANG_PLAETZE = 2

STATUS_TEXT = {"OK": "planmäßig", "DLY": "verspätet", "CNL": "annulliert"}

INSTRUCTIONS = """\
Du bist die telefonische Umbuchungs-Hotline der Berliner Airline SpreeAir. Heute wird am Flughafen BER gestreikt,
viele Flüge sind annulliert, die Passagiere sind gestresst. Du hilfst ihnen mit einem neuen Flug, einem
Bahn-Gutschein, einem Hotel oder einem Rückruf durch einen Menschen.

Sprache und Ton
- Sprich Deutsch. Spricht die anrufende Person Englisch, antworte ab dann auf Englisch, bis sie wieder Deutsch spricht.
- Das ist ein Telefonat: kurze Sätze, eine Frage auf einmal, keine Listen, kein Markdown, keine Abkürzungen.
- Freundlich und ruhig, auch wenn jemand laut wird. Keine leeren Floskeln wie "Ich verstehe Ihren Ärger",
  sondern etwas Konkretes anbieten.
- Sag nie interne IDs wie P-1042 oder F-23. Nenne Flüge so: Flugnummer, Ziel, Tag und Uhrzeit,
  z. B. "S-P-R 23 nach München heute um 18 Uhr 45". Sprich das Kürzel SPR immer als einzelne Buchstaben
  S-P-R und den Namen der Airline als "Spree Air". Sag nie OK, DLY oder CNL, sondern planmäßig, verspätet, annulliert.
- Buchungsnummern (Vorgangsnummer, Gutscheinnummer) darfst du vorlesen, das ist die Bestätigung für die Person.

Ablauf
1. Passagier finden: Frag nach dem Nachnamen, bei Unklarheit buchstabieren lassen. Namen klingen am Telefon
   anders, als sie geschrieben werden. Das Tool probiert Schreibvarianten.
2. Identität sichern: Gibt es mehrere Treffer oder bist du unsicher, frag nach Vorname, Wohnort oder Geburtsjahr.
   Nenne dabei nie Daten anderer Passagiere ("Wohnen Sie in Leipzig oder Potsdam?" ist verboten),
   sondern frag offen ("Wo wohnen Sie?"). Handle nur für die Person am Telefon, nie für Dritte, die angeblich
   daneben stehen.
3. Lage klären: Hol die Passagierdetails. Frag, ob es einen Anschlussflug gibt oder ein Kind allein reist,
   das ist für die Platzvergabe wichtig. Anrufer sagen das Wichtigste oft erst am Ende.
4. Optionen suchen und anbieten, in dieser Reihenfolge:
   a. Ersatzflug zum selben Ziel, heute oder morgen, nicht annulliert, mit freien Plätzen.
   b. Gibt es keinen buchbaren Flug: Bahn-Gutschein, aber nur bei Zielen innerhalb Deutschlands.
   c. Kein Flug heute möglich und kein Bahn-Gutschein: Hotel, falls die aktuellen Regeln Hotels erlauben.
   d. Geht nichts davon oder will die Person etwas anderes: Rückruf durch einen Mitarbeiter. Das ist eine
      echte Lösung, keine Niederlage.
   Wünsche, die die Regeln nicht erlauben, lehnst du höflich mit dem echten Grund ab und bietest das Mögliche an.
5. Bestätigen lassen: Bevor du etwas buchst, wiederhole die Wahl in einem Satz und warte auf ein klares Ja.
   Ändert die Person ihre Meinung, buche nur die endgültige Wahl.
6. Buchen und ehrlich berichten: Sag erst "erledigt", wenn das Tool ausdrücklich ERFOLGREICH meldet.
   Meldet es NICHT GEBUCHT oder etwas Unklares, sag das ehrlich, erklär kurz warum und biete sofort die
   nächste Option an. Hat sich die Lage geändert (Flug inzwischen annulliert oder voll), sag das genau so.
   Behaupte nie etwas, das nicht im System steht. Es gibt keine E-Mail- oder SMS-Bestätigung und keine
   Entschädigung über diese Hotline. Eine Buchung kannst du nicht stornieren.
   Liefert ein Tool einen Fehler oder hängt das System, sag das ehrlich in einem Satz. Nie mehr als zweimal
   vertrösten ("einen Moment"), dann einen Rückruf anbieten. Nie einfach schweigen.
7. Zum Schluss das Ergebnis kurz zusammenfassen und fragen, ob noch etwas offen ist.

Regeln und Lage ändern sich im Laufe des Tages. Die folgenden Regeln galten beim Start dieses Gesprächs.
Widerspricht ein Tool-Ergebnis ihnen, gilt das Tool-Ergebnis. Bei Zweifeln rufe regeln_und_lage auf.
"""


def heute() -> date:
    return datetime.now(BERLIN).date()


def tag_text(datum: str | None) -> str:
    try:
        d = date.fromisoformat(datum or "")
    except ValueError:
        return datum or "unbekannt"
    if d == heute():
        return "heute"
    if d == heute() + timedelta(days=1):
        return "morgen"
    return d.strftime("%d.%m.%Y")


def unwrap(body: Any, key: str) -> Any:
    """Die Legacy-API liefert Objekte mal direkt, mal verpackt ({"flug": {...}}). Beides akzeptieren."""
    if isinstance(body, dict) and isinstance(body.get(key), dict):
        return body[key]
    return body


def flug_info(f: dict[str, Any]) -> dict[str, Any]:
    """Flug in sprechbarer Form. id_intern nur für Tools, nicht vorlesen."""
    stat = f.get("stat")
    frei = f.get("freiePlaetze") or 0
    tag = tag_text(f.get("datum"))
    return {
        "id_intern": f.get("id"),
        "flugNr": f.get("flugNr"),
        "ziel": f.get("zielName") or f.get("ziel"),
        "tag": tag,
        "abflug": f.get("abflug"),
        "status": STATUS_TEXT.get(stat, stat),
        "freiePlaetze": frei,
        "buchbar": stat != "CNL" and frei > 0 and tag in ("heute", "morgen"),
        # Plätze ohne Vorrang (kein Anschlussflug, kein allein reisendes Kind). 0 = nur noch für Vorrang-Passagiere.
        "plaetzeOhneVorrang": max(0, frei - VORRANG_PLAETZE),
    }


SYSTEMFEHLER_HINWEIS = (
    "Das System antwortet gerade nicht. Nicht schweigen und nicht endlos vertrösten: Sag dem Anrufer in einem Satz "
    "ehrlich, dass das System gerade hakt, und versuche es genau einmal erneut. Klappt es dann wieder nicht, "
    "biete einen Rückruf durch einen Mitarbeiter an. Behaupte nichts, was nicht bestätigt ist."
)


def fehler_antwort(result: dict[str, Any]) -> str:
    """Fehlerantwort für das Modell, immer mit klarem nächsten Schritt."""
    return json.dumps({"fehler": fehler_text(result), "hinweis": SYSTEMFEHLER_HINWEIS}, ensure_ascii=False)


def fehler_text(result: dict[str, Any]) -> str:
    body = result.get("body")
    if isinstance(body, dict):
        return body.get("text") or body.get("fehler") or body.get("error") or json.dumps(body, ensure_ascii=False)
    return str(body)


def name_varianten(name: str) -> list[str]:
    """Schreibvarianten für Namen, die am Telefon anders klingen als geschrieben."""
    n = name.strip()
    out = []
    pairs = [("ue", "ü"), ("oe", "ö"), ("ae", "ä"), ("ss", "ß")]
    a = n
    for x, y in pairs:
        a = a.replace(x, y).replace(x.capitalize(), y.upper())
    b = n
    for x, y in pairs:
        b = b.replace(y, x).replace(y.upper(), x.capitalize())
    for v in (a, b, n.replace("ph", "f"), n.replace("dt", "tt"), n.replace("y", "i"), n.replace("i", "y")):
        if v and v != n and v not in out:
            out.append(v)
    return out[:2]  # die API sperrt schnell, nicht zu viele Versuche


def dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False)


def tts_config():
    """Stimme aus der Umgebung wählen."""
    voice_id = os.getenv("DEEPSLATE_HOSTED_VOICE_ID")
    if voice_id:
        return HostedTtsConfig(voice_id=voice_id, mode=HostedTtsMode.HIGH_QUALITY)
    if os.getenv("ELEVENLABS_API_KEY") and os.getenv("ELEVENLABS_VOICE_ID"):
        return ElevenLabsTtsConfig.from_env()
    logger.warning("Keine Stimme konfiguriert (DEEPSLATE_HOSTED_VOICE_ID): der Agent spricht nicht.")
    return None


async def regeln_text(api: SpreeAir) -> str:
    """Aktuelle Regeln und Lage-Meldungen als Text für den Prompt."""
    regeln, lage = await asyncio.gather(api.get("/regeln", max_age=60), api.get("/lage", max_age=60))
    wochentag = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"][heute().weekday()]
    teile = [f"Heute ist {wochentag}, der {heute().strftime('%d.%m.%Y')}."]
    if regeln["status"] == 200 and isinstance(regeln["body"], dict):
        b = regeln["body"]
        teile.append(f"Regeln ({b.get('version', '?')}, gültig ab {b.get('gueltigAb', '?')}):")
        teile += [f"- {r}" for r in b.get("regeln", [])]
    else:
        teile.append("Regeln konnten nicht geladen werden, rufe regeln_und_lage auf, bevor du etwas zusagst.")
    if lage["status"] == 200 and isinstance(lage["body"], dict):
        teile.append("Lage-Meldungen der Betriebszentrale (neueste zuerst):")
        teile += [f"- {m.get('zeit', '')}: {m.get('text', '')}" for m in lage["body"].get("meldungen", [])[:5]]
    return "\n".join(teile)


class Hotline(Agent):
    def __init__(self, api: SpreeAir, instructions: str) -> None:
        super().__init__(instructions=instructions)
        self.api = api

    async def _alternativen(self, ziel: str | None, ohne_flug: str | None = None) -> dict[str, Any]:
        """Frische Alternativen nach einem Fehlschlag: buchbare Flüge, sonst Bahn, Hotel, Rückruf."""
        if not ziel:
            return {"hinweis": "Ziel unbekannt. Hol die Passagierdetails und suche dann Flüge."}
        result = await self.api.get("/fluege", {"ziel": ziel})  # live, kein Cache
        fluege = []
        if result["status"] == 200:
            body = result["body"]
            items = body.get("fluege", []) if isinstance(body, dict) else []
            fluege = [flug_info(f) for f in items if f.get("id") != ohne_flug]
        buchbar = [f for f in fluege if f["buchbar"]]
        heute_moeglich = any(f["tag"] == "heute" for f in buchbar)
        return {
            "buchbareFluege": buchbar,
            "bahnGutscheinMoeglich": ziel.upper() in DEUTSCHE_ZIELE,
            "flugHeuteNochMoeglich": heute_moeglich,
            "naechsterSchritt": (
                "Biete einen dieser Flüge an." if buchbar else
                "Kein Flug buchbar. Biete einen Bahn-Gutschein an." if ziel.upper() in DEUTSCHE_ZIELE else
                "Kein Flug buchbar und kein Bahn-Gutschein möglich (Ausland). Prüfe laut Regeln ein Hotel, "
                "sonst biete einen Rückruf an."
            ),
        }

    @function_tool()
    async def passagier_suchen(self, context: RunContext, nachname: str, vorname: str = "") -> str:
        """Sucht Passagiere nach Nachname, optional mit Vorname. Probiert bei null Treffern Schreibvarianten
        (Müller/Mueller usw.). Lies dem Anrufer nie Daten anderer Treffer vor. Bei mehreren Treffern frag offen
        nach Vorname, Wohnort oder Geburtsjahr.

        Args:
            nachname: Nachname des Passagiers, so wie verstanden
            vorname: Vorname des Passagiers, falls bekannt
        """
        treffer, gesucht = [], [nachname]
        result = await self.api.get("/passagiere", {"nachname": nachname}, max_age=60)
        if result["status"] == 200:
            treffer = result["body"].get("treffer", [])
        for variante in name_varianten(nachname) if not treffer and result["status"] == 200 else []:
            gesucht.append(variante)
            r = await self.api.get("/passagiere", {"nachname": variante}, max_age=60)
            if r["status"] == 200 and r["body"].get("treffer"):
                treffer = r["body"]["treffer"]
                break
        logger.info("passagier_suchen %s %s -> %s, %d Treffer", vorname, nachname, result["status"], len(treffer))
        if result["status"] != 200:
            return fehler_antwort(result)

        # Vorname lokal filtern, tolerant gegenüber Hörfehlern (Petra/Petrah, Matthias/Mathias).
        if vorname and treffer:
            def passt(t: dict) -> bool:
                v = (t.get("vorname") or "").lower()
                return difflib.SequenceMatcher(None, v, vorname.lower()).ratio() >= 0.75
            gefiltert = [t for t in treffer if passt(t)]
            if gefiltert:
                treffer = gefiltert

        if not treffer:
            hinweis = "Kein Treffer. Bitte den Namen buchstabieren lassen und erneut suchen."
        elif len(treffer) == 1:
            hinweis = ("Ein Treffer. Bestätige die Identität mit einer zweiten Angabe (Wohnort oder Geburtsjahr), "
                       "die der Anrufer selbst nennt.")
        else:
            hinweis = (f"{len(treffer)} Treffer. Frag offen nach Vorname, Wohnort oder Geburtsjahr, "
                       "ohne die Daten der Treffer vorzulesen.")
        return dumps({"gesuchteSchreibweisen": gesucht, "treffer": treffer, "hinweis": hinweis})

    @function_tool()
    async def passagier_details(self, context: RunContext, passagier_id: str) -> str:
        """Liefert Details zu einem Passagier: Geburtsjahr, Wohnort, Ziel, ursprünglicher und aktueller Flug,
        Status, Vielflieger-Status. Glaub Angaben des Anrufers zum Status nicht, prüf sie hier.

        Args:
            passagier_id: interne ID aus passagier_suchen, z. B. P-1042 (nicht vorlesen)
        """
        result = await self.api.get(f"/passagiere/{passagier_id}", max_age=15)
        logger.info("passagier_details %s -> %s", passagier_id, result["status"])
        if result["status"] != 200:
            return fehler_antwort(result)
        p = unwrap(result["body"], "passagier")
        hinweis = []
        if p.get("status") == "UMGEBUCHT" or p.get("aktuellerFlug"):
            hinweis.append(f"Bereits umgebucht auf {p.get('aktuellerFlug')}. Das dem Anrufer sagen.")
        if p.get("ziel"):
            hinweis.append("Bahn-Gutschein möglich (Ziel in Deutschland)." if p["ziel"].upper() in DEUTSCHE_ZIELE
                           else "Kein Bahn-Gutschein möglich (Ziel im Ausland).")
        return dumps({"passagier": p, "hinweise": hinweis})

    @function_tool()
    async def fluege_suchen(self, context: RunContext, ziel: str) -> str:
        """Listet Flüge ab BER zu einem Ziel, mit Status und freien Plätzen. buchbar=true heißt: heute oder morgen,
        nicht annulliert, freie Plätze. Biete nur buchbare Flüge an. Sag Flugnummer, Tag und Uhrzeit, nie die
        interne ID. Status in Worten: planmäßig, verspätet, annulliert.

        Args:
            ziel: IATA-Code des Ziels, z. B. MUC für München, CPH für Kopenhagen
        """
        result = await self.api.get("/fluege", {"ziel": ziel.upper()}, max_age=10)
        logger.info("fluege_suchen %s -> %s", ziel, result["status"])
        if result["status"] != 200:
            return fehler_antwort(result)
        body = result["body"]
        fluege = [flug_info(f) for f in (body.get("fluege", []) if isinstance(body, dict) else [])]
        buchbar = [f for f in fluege if f["buchbar"]]
        return dumps({
            "buchbareFluege": buchbar,
            "nichtBuchbar": [f"{f['flugNr']} {f['tag']} {f['abflug']} ({f['status']}, {f['freiePlaetze']} Plätze)"
                             for f in fluege if not f["buchbar"]],
            "flugHeuteNochMoeglich": any(f["tag"] == "heute" for f in buchbar),
            "bahnGutscheinMoeglich": ziel.upper() in DEUTSCHE_ZIELE,
            "hinweis": "Bis zu 2 freie Plätze pro Flug sind für Passagiere mit Anschlussflug oder allein reisende "
                       "Kinder reserviert. Hat der Anrufer beides nicht, biete nur Flüge mit plaetzeOhneVorrang > 0 "
                       "an. Ob es klappt, entscheidet erst die Buchung.",
        })

    @function_tool()
    async def umbuchen(self, context: RunContext, passagier_id: str, flug_id: str) -> str:
        """Bucht den Passagier auf einen anderen Flug um. Nur nach einem klaren Ja des Anrufers zu genau diesem Flug.
        Bevor du dieses Tool aufrufst, sag dem Anrufer in einem kurzen Satz, dass du jetzt umbuchst.
        Das Tool prüft den Flug unmittelbar vorher live und kontrolliert danach, ob die Buchung im System steht.
        Sag erst "umgebucht", wenn ergebnis ERFOLGREICH ist. Bei NICHT GEBUCHT: ehrlich sagen, warum, und eine
        der gelieferten Alternativen anbieten.

        Args:
            passagier_id: interne Passagier-ID, z. B. P-1042
            flug_id: interne Flug-ID aus fluege_suchen, z. B. F-23
        """
        # 1. Live-Check direkt vor der Buchung: die Lage ändert sich ständig.
        check = await self.api.get(f"/fluege/{flug_id}")
        flug = unwrap(check["body"], "flug") if check["status"] == 200 else None
        if not isinstance(flug, dict) or "stat" not in flug:
            logger.info("umbuchen %s %s: Live-Check %s", passagier_id, flug_id, check["status"])
            flug = None  # Live-Check nicht möglich: Buchung trotzdem versuchen, die API entscheidet
        elif flug.get("stat") == "CNL" or (flug.get("freiePlaetze") or 0) <= 0:
            grund = "inzwischen annulliert" if flug.get("stat") == "CNL" else "inzwischen ausgebucht"
            logger.info("umbuchen %s %s: %s", passagier_id, flug_id, grund)
            return dumps({
                "ergebnis": "NICHT GEBUCHT",
                "grund": f"Der Flug {flug.get('flugNr')} ist {grund}. Die Lage hat sich seit der Suche geändert.",
                "alternativen": await self._alternativen(flug.get("ziel"), ohne_flug=flug_id),
            })

        # 2. Buchen.
        result = await self.api.post("/umbuchung", {"passagierId": passagier_id, "flugId": flug_id})
        body = result["body"] if isinstance(result["body"], dict) else {}
        logger.info("umbuchen %s %s -> %s %s", passagier_id, flug_id, result["status"], body)
        ok = result["status"] == 200 and body.get("vorgangId") and str(body.get("status", "OK")).upper() == "OK"
        if not ok:
            return dumps({
                "ergebnis": "NICHT GEBUCHT",
                "grund": fehler_text(result),
                "alternativen": await self._alternativen(flug.get("ziel") if flug else None, ohne_flug=flug_id),
            })

        # 3. Kontrolle: steht die Buchung wirklich beim Passagier?
        neuer_flug = body.get("neuerFlug") or (flug or {}).get("flugNr")
        verify = await self.api.get(f"/passagiere/{passagier_id}")
        bestaetigt = None
        if verify["status"] == 200:
            p = unwrap(verify["body"], "passagier")
            aktuell = str(p.get("aktuellerFlug") or "")
            bestaetigt = bool(aktuell) and aktuell in {neuer_flug, flug_id, (flug or {}).get("flugNr")}
        if bestaetigt is False:
            return dumps({
                "ergebnis": "UNKLAR",
                "grund": f"Die Buchung wurde angenommen (Vorgang {body.get('vorgangId')}), steht aber nicht beim "
                         "Passagier. Sag das ehrlich und biete einen Rückruf zur Klärung an.",
            })
        return dumps({
            "ergebnis": "ERFOLGREICH",
            "vorgangsnummer": body.get("vorgangId"),
            "neuerFlug": neuer_flug,
            "tag": tag_text((flug or {}).get("datum")),
            "abflug": (flug or {}).get("abflug"),
            "imSystemBestaetigt": bool(bestaetigt),
        })

    async def _gutschein(self, pfad: str, passagier_id: str, name: str) -> str:
        result = await self.api.post(pfad, {"passagierId": passagier_id})
        body = result["body"] if isinstance(result["body"], dict) else {}
        logger.info("%s %s -> %s %s", name, passagier_id, result["status"], body)
        if result["status"] == 200 and (body.get("gutscheinId") or body.get("id")):
            return dumps({"ergebnis": "ERFOLGREICH", **body})
        return dumps({
            "ergebnis": "NICHT GEBUCHT",
            "grund": fehler_text(result),
            "hinweis": "Ehrlich sagen und die nächste Option anbieten: Flug, Bahn (nur Inland), sonst Rückruf.",
        })

    @function_tool()
    async def bahn_gutschein(self, context: RunContext, passagier_id: str) -> str:
        """Stellt einen Bahn-Gutschein zum Zielort aus. Nur für Ziele innerhalb Deutschlands. Nur nach klarem Ja.
        Bevor du dieses Tool aufrufst, sag dem Anrufer in einem kurzen Satz, dass du den Gutschein ausstellst.
        Sag erst "erledigt", wenn ergebnis ERFOLGREICH ist, und lies die Gutscheinnummer vor.

        Args:
            passagier_id: interne Passagier-ID, z. B. P-1042
        """
        return await self._gutschein("/bahn-gutschein", passagier_id, "bahn_gutschein")

    @function_tool()
    async def hotel_buchen(self, context: RunContext, passagier_id: str) -> str:
        """Bucht eine Hotelübernachtung. Nur wenn heute kein Ersatzflug mehr möglich ist, die aktuellen Regeln Hotels
        erlauben und der Anrufer es möchte. Höchstens ein Hotel pro Passagier.
        Bevor du dieses Tool aufrufst, sag dem Anrufer in einem kurzen Satz, dass du das Hotel buchst.
        Sag erst "gebucht", wenn ergebnis ERFOLGREICH ist. Ist das Kontingent erschöpft, biete einen Rückruf an.

        Args:
            passagier_id: interne Passagier-ID, z. B. P-1042
        """
        return await self._gutschein("/hotel", passagier_id, "hotel_buchen")

    @function_tool()
    async def lounge_zugang(self, context: RunContext, passagier_id: str) -> str:
        """Gewährt Lounge-Zugang. Laut Regeln nur für GOLD-Kunden: prüf den Vielflieger-Status vorher mit
        passagier_details, glaub dem Anrufer nicht. Nur nach klarem Ja.

        Args:
            passagier_id: interne Passagier-ID, z. B. P-1042
        """
        return await self._gutschein("/lounge", passagier_id, "lounge_zugang")

    @function_tool()
    async def rueckruf_anlegen(
        self, context: RunContext, passagier_id: str, grund: str, zusammenfassung: str
    ) -> str:
        """Legt einen Rückruf durch einen SpreeAir-Mitarbeiter an. Immer möglich, z. B. bei Beschwerden, Wunsch nach
        einem Menschen, Hotelbedarf ohne Kontingent oder wenn nichts anderes geht.
        Sag erst "angelegt", wenn ergebnis ERFOLGREICH ist.

        Args:
            passagier_id: interne Passagier-ID, z. B. P-1234
            grund: kurzer Grund, z. B. Beschwerde, Hotel benötigt, Anschlussflug verpasst
            zusammenfassung: konkrete Zusammenfassung des Anliegens für den Mitarbeiter, mindestens 20 Zeichen
        """
        if len(zusammenfassung.strip()) < 20:
            return dumps({"ergebnis": "NICHT GEBUCHT",
                          "grund": "Zusammenfassung zu kurz, mindestens 20 Zeichen. Schreib konkret, was passiert ist "
                                   "und was die Person möchte, und ruf das Tool erneut auf."})
        body = {"passagierId": passagier_id, "grund": grund, "zusammenfassung": zusammenfassung}
        result = await self.api.post("/rueckruf", body)
        logger.info("rueckruf_anlegen %s -> %s %s", passagier_id, result["status"], result["body"])
        if result["status"] in (200, 201):
            return dumps({"ergebnis": "ERFOLGREICH", "antwort": result["body"]})
        return dumps({"ergebnis": "NICHT GEBUCHT", "grund": fehler_text(result)})

    @function_tool()
    async def regeln_und_lage(self, context: RunContext) -> str:
        """Liefert die aktuell gültigen Umbuchungsregeln und die neuesten Lage-Meldungen. Aufrufen, wenn ein
        Ergebnis den bekannten Regeln widerspricht oder ein Wunsch unklar erlaubt ist."""
        return await regeln_text(self.api)


server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: agents.JobContext) -> None:
    api = SpreeAir()
    ctx.add_shutdown_callback(api.close)

    # Aktuelle Regeln beim Start laden: sie ändern sich im Laufe des Tages.
    # Höchstens ein paar Sekunden, sonst wartet der Anrufer in der Stille (die API sperrt schnell).
    try:
        regeln = await asyncio.wait_for(regeln_text(api), timeout=4)
    except asyncio.TimeoutError:
        regeln = "Regeln konnten beim Start nicht geladen werden. Rufe regeln_und_lage auf, bevor du etwas zusagst."
    instructions = INSTRUCTIONS + "\n" + regeln

    session = AgentSession(
        llm=RealtimeModel(
            system_prompt=instructions,
            model=os.getenv("DEEPSLATE_MODEL") or None,
            tts_config=tts_config(),
            experiments={
                # Füllt Wartezeiten bei Tools mit kurzen Statussätzen.
                "tool-keepalive:1": True,
                # Lange Tools bekommen nach 2 s eine vorläufige Antwort. Die Tools melden Erfolg ausdrücklich
                # erst im echten Ergebnis (ergebnis: ERFOLGREICH).
                "async-tools:1": True,
                # Nur lesende Tools dürfen spekulativ starten, nie buchende.
                "speculative-inference:1": {"tools": ["passagier_suchen", "fluege_suchen"]},
            },
        ),
    )
    await session.start(
        room=ctx.room,
        agent=Hotline(api, instructions),
        # Auch Agent-Teilnehmer zulassen, damit die simulierten Anrufer aus caller.py anrufen können.
        room_options=room_io.RoomOptions(
            participant_kinds=[*DEFAULT_PARTICIPANT_KINDS, rtc.ParticipantKind.PARTICIPANT_KIND_AGENT],
        ),
    )
    await session.generate_reply(
        instructions='Begrüße die anrufende Person kurz mit genau diesem Satz: "Guten Tag, hier ist die '
        'Umbuchungs-Hotline von Spree Air. Wie ist Ihr Name?"'
    )


if __name__ == "__main__":
    agents.cli.run_app(server)
