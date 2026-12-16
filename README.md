# SpreeAir Starter: Streiktag am BER

Starter für die Challenge der Deepslate GmbH. Ihr baut die Umbuchungs-Hotline der Airline SpreeAir als Voice Agent
mit LiveKit und Deepslate. Am Ende eines Gesprächs muss im System wirklich etwas passiert sein: umgebucht, Hotel,
Bahn-Gutschein oder Rückruf. Ein Agent, der Erfolg nur behauptet, zählt nicht.

Der Starter bringt einen Agent mit, der über Deepslate spricht und zwei Beispiel-Tools hat: Passagiere suchen und
Rückruf anlegen. Alles andere baut ihr.

## Schnellstart mit Claude Code

Sagt eurem Claude Code:

> Klon https://github.com/david-jankowski/spreeair-starter und richte es nach der CLAUDE.md ein.

Claude prüft die Werkzeuge, installiert die Abhängigkeiten und führt euch durch die Zugangsdaten. Die Schlüssel tragt
ihr selbst mit `./configure.sh` ein, nicht im Chat. Andere Coding-Assistenten: lasst sie `CLAUDE.md` lesen.

Von Hand geht es mit den Schritten unten.

## Was ihr braucht

- euren Team-Key für die SpreeAir-Schnittstelle (`SPREEAIR_KEY`), den bekommt ihr von der Orga
- einen eigenen Account auf der Deepslate-Plattform. Dort findet ihr Vendor ID, Organization ID, API Key und
  die ID einer Stimme (`DEEPSLATE_*`)
- das Sprachmodell `opal-v3.0-preview`, freigeschaltet für eure Organisation (siehe unten)
- die Links:
  - API-Doku: https://spreeair-production.up.railway.app/docs
  - Agent Desk (eure Daten und das Audit-Log live, Login mit dem Team-Key): https://spreeair-production.up.railway.app/desk

## Voraussetzungen

Geprüft auf macOS mit Homebrew:

```bash
brew install uv livekit livekit-cli
```

Linux: `uv` von https://docs.astral.sh/uv/ und LiveKit-Server plus CLI von https://docs.livekit.io/home/self-hosting/local/.
Windows: am einfachsten über WSL.

## Einrichten

```bash
./configure.sh
```

Das Skript legt `.env.local` an und fragt nach Team-Key und Deepslate-Daten. Einfügen, Enter. Schlüssel werden
beim Einfügen nicht angezeigt, Enter ohne Eingabe behält den bisherigen Wert. Ihr könnt `.env.local` auch von Hand
ausfüllen (Vorlage: `.env.example`). `LIVEKIT_API_SECRET` bleibt leer, das erzeugt `start.sh` beim ersten Start.

Der Starter nutzt das Modell `opal-v3.0-preview` (`DEEPSLATE_MODEL` in `.env.local`). Preview-Modelle müsst ihr
einmal für eure Organisation freischalten, sonst lehnt Deepslate die Verbindung ab: Auf der Deepslate-Plattform
**Organization → Basic Data** öffnen, in der Karte **Experiments** beim Modell auf **Enable** klicken und bestätigen.

Dann:

```bash
uv sync
```

```bash
uv run check.py
```

`check.py` fragt `/regeln` und `/lage` ab und ändert nichts. Zweimal `ok` heißt: Key und Verbindung stimmen.

## Mit dem Agent sprechen

**Im Browser (für die Demo):**

```bash
./start.sh
```

Das startet einen lokalen LiveKit-Server, die Anruf-Seite und den Agent. Dann http://localhost:8000 öffnen,
„Anrufen“ klicken und das Mikrofon erlauben. Der Agent kommt in den Raum und begrüßt euch.
Jeder Anruf bekommt einen eigenen Raum. Was gesagt wird, erscheint unter dem Knopf, sofern das Modell Transkripte liefert.

macOS fragt beim ersten Start, ob `livekit-server` Verbindungen annehmen darf: erlauben. Nach einem Wechsel des
WLANs `start.sh` neu starten.

`./token.sh` gibt zusätzlich einen Token aus, falls ihr mit einem anderen LiveKit-Client testen wollt.

**Im Terminal (schnell zum Testen, ohne Server):**

```bash
uv run agent.py console
```

## Dateien

| Datei | Zweck |
|---|---|
| `agent.py` | Der Agent: Anweisungen (`INSTRUCTIONS`), Tools, Start der Sitzung |
| `spreeair.py` | Kleiner Client für die Schnittstelle, schickt den Key mit |
| `CLAUDE.md` | Anleitung für Claude Code und andere Coding-Assistenten |
| `configure.sh` | Fragt Team-Key und Deepslate-Daten ab und schreibt sie in `.env.local` |
| `check.py` | Prüft `.env.local` und die Verbindung |
| `start.sh` | Lokaler LiveKit-Server, Anruf-Seite und Agent, Strg+C beendet alles |
| `web.py`, `web/index.html` | Anruf-Seite unter http://localhost:8000 |
| `token.sh` | Token für andere LiveKit-Clients |
| `livekit.yaml` | Konfiguration des lokalen LiveKit-Servers |

## Eigene Tools

Jedes Tool ist eine Methode mit `@function_tool()` in der Klasse `Hotline`. Der Docstring und die `Args` sind das,
was das Modell über das Tool erfährt. Gebt das Ergebnis der Schnittstelle als Text zurück, auch Fehler:

```python
@function_tool()
async def mein_tool(self, context: RunContext, parameter: str) -> str:
    """Was das Tool tut.

    Args:
        parameter: Was der Parameter bedeutet
    """
    return as_text(await self.api.get("/pfad", {"parameter": parameter}))
```

Welche Endpoints es gibt, steht unter `/docs`.

## LiveKit Cloud statt lokal

Wer lieber LiveKit Cloud nutzt: In `.env.local` `LIVEKIT_URL`, `LIVEKIT_API_KEY` und `LIVEKIT_API_SECRET` aus dem
Cloud-Projekt eintragen. `start.sh` startet dann keinen lokalen Server, nur Anruf-Seite und Agent.
