#!/usr/bin/env bash
# Fragt nach Team-Key und Deepslate-Zugangsdaten und schreibt sie in .env.local.
# Enter ohne Eingabe behält den bisherigen Wert. Schlüssel werden beim Einfügen nicht angezeigt.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -f .env.local ]]; then
  cp .env.example .env.local
  echo ".env.local aus .env.example angelegt."
fi
chmod 600 .env.local

current() {
  grep -m1 "^$1=" .env.local | cut -d= -f2- || true
}

write_value() {
  local name="$1" value="$2"
  if grep -q "^$name=" .env.local; then
    # Wert über ENVIRON übergeben, damit Sonderzeichen wie / & \ unverändert bleiben.
    NAME="$name" VALUE="$value" awk '
      index($0, ENVIRON["NAME"] "=") == 1 { print ENVIRON["NAME"] "=" ENVIRON["VALUE"]; next }
      { print }
    ' .env.local > .env.local.tmp
    cat .env.local.tmp > .env.local
    rm .env.local.tmp
  else
    printf '%s=%s\n' "$name" "$value" >> .env.local
  fi
}

ask() {
  local name="$1" label="$2" secret="$3" hint="" value
  [[ -n "$(current "$name")" ]] && hint=" [gesetzt, Enter behält]"
  if [[ "$secret" == yes ]]; then
    read -rsp "$label$hint: " value
    echo
  else
    read -rp "$label$hint: " value
  fi
  # Leerzeichen und Zeilenenden vom Einfügen entfernen.
  value="$(printf '%s' "$value" | tr -d '[:space:]')"
  if [[ -n "$value" ]]; then
    write_value "$name" "$value"
  fi
}

echo "Zugangsdaten eintragen. Einfügen und Enter drücken."
echo
ask SPREEAIR_KEY              "SpreeAir Team-Key"          yes
ask DEEPSLATE_VENDOR_ID       "Deepslate Vendor ID"        no
ask DEEPSLATE_ORGANIZATION_ID "Deepslate Organization ID"  no
ask DEEPSLATE_API_KEY         "Deepslate API Key"          yes
ask DEEPSLATE_HOSTED_VOICE_ID "Deepslate Voice ID"         no
echo

missing=0
for name in SPREEAIR_KEY DEEPSLATE_VENDOR_ID DEEPSLATE_ORGANIZATION_ID DEEPSLATE_API_KEY DEEPSLATE_HOSTED_VOICE_ID; do
  if [[ -n "$(current "$name")" ]]; then
    echo "ok      $name"
  else
    echo "fehlt   $name"
    missing=1
  fi
done
echo

if [[ "$missing" == 0 ]]; then
  echo "Fertig. Weiter mit: uv run check.py"
else
  echo "Noch nicht vollständig. ./configure.sh einfach erneut ausführen."
fi
