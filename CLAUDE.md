# CLAUDE.md: SpreeAir Starter

Dieses Repo ist der Starter für die Challenge "Streiktag am BER" der Deepslate GmbH. Das Team baut die
Umbuchungs-Hotline der fiktiven Airline SpreeAir als Voice Agent mit LiveKit und Deepslate. Überblick: `README.md`.

## Einrichten

Wenn das Team dich bittet, das Projekt einzurichten, gehe diese Schritte der Reihe nach durch und sag nach jedem
Schritt kurz, was passiert ist. Brich bei einem Fehler ab und erkläre ihn, statt Schritte zu überspringen.

1. **Werkzeuge prüfen:** `uv --version`, `livekit-server --version`, `lk --version`.
   Fehlt etwas: auf macOS `brew install uv livekit livekit-cli`. Auf Linux `uv` von https://docs.astral.sh/uv/ und
   LiveKit von https://docs.livekit.io/home/self-hosting/local/. Auf Windows über WSL arbeiten.
2. **Abhängigkeiten:** `uv sync`
3. **Zugangsdaten:** Das Team braucht seinen SpreeAir-Team-Key (von der Orga) und einen eigenen Account auf der
   Deepslate-Plattform (Vendor ID, Organization ID, API Key, Voice ID).
   - Bitte das Team, in einem eigenen Terminal `./configure.sh` auszuführen. Das Skript fragt alles ab und schreibt
     `.env.local`. Es ist interaktiv, du kannst es nicht selbst ausfüllen.
   - Lass dir keine Schlüssel in den Chat schicken und gib Werte aus `.env.local` nie aus. Prüfe nur, ob sie gesetzt sind:
     `grep -E '^(SPREEAIR_KEY|DEEPSLATE_[A-Z_]+)=.' .env.local | cut -d= -f1`
4. **Preview-Modell:** Der Starter nutzt `opal-v3.0-preview`. Erinnere das Team, es einmal freizuschalten: auf der
   Deepslate-Plattform **Organization → Basic Data**, Karte **Experiments**, beim Modell **Enable**.
5. **Verbindung prüfen:** `uv run check.py` muss zweimal `ok` zeigen.
6. **Erster Test:** Bitte das Team, in seinem Terminal `uv run agent.py console --text` zu starten und einen
   Nachnamen zu nennen. Für Sprache im Browser: `./start.sh`, dann http://localhost:8000 öffnen.

## Am Agent arbeiten

- `agent.py`: Anweisungen in `INSTRUCTIONS`, Tools als Methoden mit `@function_tool()` in der Klasse `Hotline`.
  Die zwei vorhandenen Tools sind das Muster für weitere.
- `spreeair.py`: kleiner Client. `get` und `post` geben immer `{"status", "body"}` zurück, auch bei Fehlern.
- API-Doku: https://spreeair-production.up.railway.app/docs
- Agent Desk mit Daten und Audit-Log des Teams (Login mit dem Team-Key):
  https://spreeair-production.up.railway.app/desk
- Am Ende eines Gesprächs muss im System wirklich etwas passiert sein. Das Audit-Log im Desk zeigt, was der Agent
  tatsächlich getan hat.
