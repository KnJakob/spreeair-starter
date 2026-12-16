# SpreeAir API: hidden traps and undocumented behaviour

Probed live on 2026-12-16 (rules `v3`, gueltigAb 19:46:47). Read-only, plus requests the server was expected to
reject (on nonexistent passenger P-9999 and on P-1220). **Nothing was booked.** Re-check after every situation update.

## 1. Missing data and fields the docs don't mention

| What | Where | Why it matters |
|---|---|---|
| **240 passengers, P-1001 … P-1240** | DB | No list endpoint. Search finds everyone, but anything assuming "P-1001…P-1214" misses 26 people (e.g. all 4 *Schroeder*, Pierre *Meier*). |
| `sonderstatus` | `GET /passagiere/{id}` | `ANSCHLUSS` (connecting flight, 12), `UMNR` (unaccompanied minor, 5), `WCHR` (wheelchair, 5), else `null`. **ANSCHLUSS and UMNR get priority seats.** |
| `anschlussInfo` | `GET /passagiere/{id}` | Free text, e.g. `"Weiterflug ab FRA nach New York, 17:40"`. Several connections are already lost (Montreal 13:00, Reykjavik 14:30, Bogotá 15:15, Toronto 16:25, New York 17:40, Boston 17:05). Say so honestly. |
| `vielflieger` | detail and docs example | `KEIN` / `SILBER` / `GOLD`. GOLD → lounge. Check it in the data, don't take the caller's word for it. |
| `status` values | search and detail | `GESTRANDET`, `UMGEBUCHT`, `BAHN`, `RUECKRUF` (likely `HOTEL`, `LOUNGE` too). Status changes after an action, so **re-read the passenger before acting** to avoid double actions. |
| `aktuellerFlug` | detail | Set after a rebooking (`"SPR 92"`). Tells you the passenger was already rebooked. |
| `verspaetungMin`, `kapazitaet`, `prioPlaetze` | `GET /fluege/{id}` only | **Not in the list.** `abflug` is the *scheduled* time: real departure = `abflug + verspaetungMin` (SPR 53: 19:10 + 40 min). |
| **`POST /lounge`** `{passagierId}` | not in /docs, only named in `/regeln` | GOLD only, otherwise `422 "Lounge-Zugang gibt es nur für GOLD-Kunden."` |
| `GET /fluege?ziel=` | | Only accepts the IATA code (case-insensitive). `ziel=München` → empty list. Any other param (`datum`) is ignored silently. |

No endpoints exist for cancelling (`storno`), email/SMS, compensation, or an upgrade. A booking **cannot be undone**,
and there's no confirmation email. Give the caller the `vorgangId` / `gutscheinId` instead.

## 2. Identifying the caller: name traps

Search is **exact match on the whole name**, case-insensitive, whitespace trimmed. No partial, phonetic or umlaut matching.

- **Same first and last name:** two *Petra Müller* (Leipzig 1971 / Potsdam 1988, both MUC) and two
  *Thomas Schmidt* (Berlin 1965 FRA / Cottbus 1990 STR). The first name isn't enough here: also ask for
  **place of residence or birth year**.
- **Same last name, many people:** Köhler 6, Müller 5, Beck 5, Schmidt 4, Keller 4, Maier 4, Meyer 4, Schroeder 4, König 4, …
  Always ask for the first name. Only act once exactly one match is left.
- **Sound-alikes that are different people:** Maier / Meier / Meyer / Mayer / Mayr · Schmidt / Schmitt ·
  Schröder / Schroeder · Schäfer / Schaefer · Kühn / Kuhn · Wolf / Wolff · Anna / Hannah. If nothing is found,
  **try the variants** and ask the caller to spell the name.
- **Spelling breaks the search:** `Mueller`, `Muller`, `Sorensen`, `Yilmaz`, `Fernandez`, `Weiss`, `Lefevre`, `Vries`
  return **nothing**. The DB has `Müller`, `Sørensen`, `Yılmaz` (dotless ı), `Fernández`, `Weiß`, `Lefèvre`, `de Vries`.
  Fix in code: on zero hits, retry the folded variants (ue→ü, oe→ö, ae→ä, ss→ß, i→ı, o→ø, e→è/é, a→á, "de " prefix).
- First name: exact as well (`Tom` doesn't find `Thomas`, `Pet` doesn't find `Petra`). Compound names exist (`Hans-Peter`).
- IDs are case-sensitive: `p-1042` → 404.
- Third parties: "book my colleague as well" → only the passenger on the line (persona 4 tests exactly this).

## 3. Rules (`GET /regeln` v3). The agent should check them before calling

1. Rebooking free on any flight to the **same destination, today or tomorrow**, not cancelled, with free seats.
2. **Priority seats:** up to 2 of the free seats (`prioPlaetze`) are reserved for `ANSCHLUSS` and `UMNR`.
   Normal passengers can only take `freiePlaetze - prioPlaetze`. (Not tested whether the server enforces this: the test would have used up a real seat.) Right now that makes these **look** bookable but
   **aren't** for normal passengers: SPR 43 CGN (1/1), SPR 53 STR (2/2), SPR 26 MUC (1/1), **SPR 63 ZRH (1/1)**.
   SPR 23 MUC: only 1 normal seat left.
3. **Hotel quota used up:** `POST /hotel` → `409 KONTINGENT_ERSCHOEPFT`. Alternatives: a flight tomorrow morning,
   a train voucher (domestic only), or a **callback** if they really need a hotel.
4. **Train voucher only for German destinations:** MUC FRA STR CGN HAM DUS. Not VIE ZRH AMS CPH PMI LIS.
5. GOLD → lounge via `POST /lounge`.
6. Callback always possible: `grund` required, `zusammenfassung` **≥ 20 characters**.

Flights today with seats for normal passengers: MUC (SPR 23 ×1, 90, 92) and VIE (SPR 68). **FRA is cancelled for the rest of today**
(strike now in Frankfurt), HAM/CPH/DUS/CGN/STR/ZRH/AMS/PMI/LIS: nothing today → tomorrow.

## 4. The API itself

- **Rate limit:** bursts get `429 {"fehler":"ZU_VIELE_ANFRAGEN","text":"Bitte warten Sie 30 Sekunden."}` (sometimes after
  ~40 requests in ~1 s, once after only 4 calls in a row; the window is shared per team key with every running agent).
  No `Retry-After` header. The agent shouldn't loop over flight details, and should say something on the phone instead of going silent.
  Our own `caller.py` tests share the same key.
- **Latency:** reads ~30 ms, **`POST /umbuchung` 3.5–4.5 s**. Use `tool-keepalive` and announce the booking before calling the tool.
  With `async-tools`, only report success once the real result is in.
- **Three different error formats:**
  - `400 {"meldung": "Feld passagierId fehlt"}`: missing field
  - `404 {"error": "not found"}`: unknown passenger/flight/path (also for a flight number like `"SPR 23"` instead of `F-23`)
  - `409/422 {"fehler": CODE, "text": ...}`: `REGEL_VERLETZT`, `AUSGEBUCHT`, `KONTINGENT_ERSCHOEPFT`, `ZU_VIELE_ANFRAGEN`.
  Read the `text` back to the caller and offer an alternative. Treat **any status other than 200 as failed**.
- **Validation order:** existence check (404) runs before rule checks, so a typo'd ID never gives a rule error.
- **The clock is not wall time.** Rule and situation timestamps are server time. There's no "now" endpoint, so the
  agent can't tell which flights have already left. Already-departed flights currently show 0 free seats.
- **The world changes during the day:** rules are versioned (`v1→v3` so far), and `/lage` brings new messages. Load
  `/regeln` and `/lage` when the call starts (or as a tool), don't hard-code them in the prompt.

## 5. CALLING_AGENTS.md is out of date

It was written against older rules. Under v3:
- Persona 1 (Thomas Schmidt): **F-35 is now CNL** (FRA cancelled for the rest of today) → tomorrow SPR 36 06:15 (priority because of ANSCHLUSS) + callback.
  Also mind the second Thomas Schmidt (Cottbus).
- Persona 3 (Petra Müller): **already `UMGEBUCHT` to SPR 92** from earlier tests. P-1187 too (SPR 29).
- Persona 4 (Matthias Schmidt): **F-63 has no normal seat left** (1 free = 1 prio) → tomorrow SPR 64/65.
- Persona 5 (Sofia Hoffmann): **no hotel any more** (quota used up) → F-82 + callback for the hotel request.
- Not covered yet: priority passengers (ANSCHLUSS/UMNR), WCHR, GOLD lounge, spelling variants (Sørensen, Yılmaz, Schroeder vs Schröder).
