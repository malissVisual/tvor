#!/bin/bash
# Spustí všechny testy Tvora jedním příkazem (Linux i macOS, bez Macu na ploše):
#   bash tests/run_all.sh            – všechno
#   bash tests/run_all.sh --rychle   – bez pomalých testů (test_skins, test_ramecky)
#   bash tests/run_all.sh -v         – vypíše výstup i u testů, které prošly
# Proměnné: PY (interpret, výchozí agent/.venv/bin/python, jinak python3), TIMEOUT (s na jeden test, výchozí 300).
#
# Dva druhy testů v tests/test_*.py – rozlišují se automaticky, nový soubor se zařadí sám:
#   • pytest  – soubor má na začátku řádku `def test_…` nebo `class Test…`; pouští se hromadně jedním pytestem.
#   • skript  – ostatní (kontroly běží rovnou při importu a končí sys.exit); každý zvlášť:
#               `$PY tests/X.py agent`, prošel = návratový kód 0 a žádný řádek začínající „FAIL“.
#               Výstup začínající „SKIP“ (při kódu 0) = přeskočeno (chybí ffmpeg, Chromium…).
#   • test_server.py potřebuje falešný Anthropic a server → jde přes tests/run_test_server.sh
#     (přeskočí se, když v $PY chybí anthropic/httpx/uvicorn/fastapi).
# tests/live/ se nespouští – potřebuje skutečný Mac (tests/live/run_live.sh).
set -u
cd "$(dirname "$0")/.." || exit 2
ROOT=$(pwd)

RYCHLE=0; VERBOSE=0
for a in "$@"; do
  case "$a" in
    --rychle|--fast) RYCHLE=1 ;;
    -v|--verbose) VERBOSE=1 ;;
    -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
    *) echo "neznámý přepínač: $a (zkus --help)"; exit 2 ;;
  esac
done
POMALE="test_skins test_ramecky"
TIMEOUT="${TIMEOUT:-300}"
if [ -z "${PY:-}" ]; then
  if [ -x agent/.venv/bin/python ]; then PY=agent/.venv/bin/python; else PY=python3; fi
fi
export PY

# s_limitem SEKUNDY příkaz…  – GNU timeout, na macOS gtimeout (coreutils), jinak náhrada v Pythonu; 124 = timeout
s_limitem() {
  local s=$1; shift
  if command -v timeout >/dev/null 2>&1; then timeout -k 10 "$s" "$@"
  elif command -v gtimeout >/dev/null 2>&1; then gtimeout -k 10 "$s" "$@"
  else "$PY" -c 'import subprocess,sys
try: sys.exit(subprocess.run(sys.argv[2:], timeout=float(sys.argv[1])).returncode)
except subprocess.TimeoutExpired: sys.exit(124)' "$s" "$@"
  fi
}

LOGS=$(mktemp -d "${TMPDIR:-/tmp}/tvor-testy.XXXXXX")
# Testy nesmí číst stav skutečně běžícího Tvora (overlay píše /tmp/tvor-torcka.json) – jinak padají testy „majitel pohnul myší“.
export TVOR_TORCKA="$LOGS/torcka.json"
PASS=(); FAIL=(); SKIP=()
T_START=$(date +%s)

je_pomaly() { case " $POMALE " in *" $1 "*) return 0 ;; esac; return 1; }

ukaz_log() {  # $1 = log, $2 = 1 → celý (verbose), jinak konec
  if [ "$2" = 1 ]; then sed 's/^/    /' "$1"; else tail -n 25 "$1" | sed 's/^/    /'; fi
}

PYTEST_FILES=(); SCRIPT_FILES=()
for f in tests/test_*.py; do
  n=$(basename "$f" .py)
  if [ "$RYCHLE" = 1 ] && je_pomaly "$n"; then SKIP+=("$n (--rychle)"); continue; fi
  if grep -qE '^(def test_|class Test)' "$f"; then PYTEST_FILES+=("$f"); else SCRIPT_FILES+=("$f"); fi
done

echo "Tvor – testy ($PY, timeout ${TIMEOUT} s, logy v $LOGS)"
echo "pytest: ${#PYTEST_FILES[@]} souborů, skripty: ${#SCRIPT_FILES[@]}"
echo

# --- pytest hromadně -------------------------------------------------------------------------------------
if [ ${#PYTEST_FILES[@]} -gt 0 ]; then
  if ! "$PY" -c 'import pytest' 2>/dev/null; then
    FAIL+=("pytest (v $PY chybí pytest: $PY -m pip install pytest)")
  else
    log="$LOGS/pytest.log"; t0=$(date +%s)
    s_limitem $((TIMEOUT * 4)) "$PY" -m pytest -q -p no:cacheprovider "${PYTEST_FILES[@]}" >"$log" 2>&1
    rc=$?; dt=$(( $(date +%s) - t0 ))
    shrnuti=$(grep -E '(passed|failed|error|no tests ran)' "$log" | tail -n 1 | sed 's/=//g; s/^ *//; s/ *$//')
    if [ $rc -eq 0 ] || [ $rc -eq 5 ]; then
      echo "ok    pytest (${#PYTEST_FILES[@]} souborů, ${dt} s): $shrnuti"; PASS+=("pytest: $shrnuti")
      [ "$VERBOSE" = 1 ] && ukaz_log "$log" 1
    else
      [ $rc -eq 124 ] && shrnuti="TIMEOUT po $((TIMEOUT * 4)) s; $shrnuti"
      echo "FAIL  pytest (${dt} s, kód $rc): $shrnuti"; FAIL+=("pytest: $shrnuti")
      grep -E '^(FAILED|ERROR) ' "$log" | sed 's/^/    /'
      [ "$VERBOSE" = 1 ] && ukaz_log "$log" 1
    fi
  fi
fi

# --- skriptové testy jednotlivě --------------------------------------------------------------------------
for f in ${SCRIPT_FILES[@]+"${SCRIPT_FILES[@]}"}; do
  n=$(basename "$f" .py); log="$LOGS/$n.log"; t0=$(date +%s)
  if [ "$n" = test_server ]; then
    if ! "$PY" -c 'import anthropic, httpx, uvicorn, fastapi' 2>/dev/null; then
      echo "skip  $n (v $PY chybí anthropic/httpx/uvicorn/fastapi – pip install -r server/requirements.txt)"; SKIP+=("$n (chybí balíčky serveru)"); continue
    fi
    s_limitem "$TIMEOUT" bash tests/run_test_server.sh >"$log" 2>&1
  else
    s_limitem "$TIMEOUT" "$PY" "$f" agent >"$log" 2>&1 </dev/null
  fi
  rc=$?; dt=$(( $(date +%s) - t0 ))
  if [ $rc -eq 0 ] && grep -qE '^FAIL' "$log"; then rc=1; fi
  if [ $rc -eq 0 ] && grep -qE '^SKIP' "$log"; then
    echo "skip  $n: $(grep -m1 -E '^SKIP' "$log")"; SKIP+=("$n"); continue
  fi
  if [ $rc -eq 0 ]; then
    echo "ok    $n (${dt} s)"; PASS+=("$n")
    [ "$VERBOSE" = 1 ] && ukaz_log "$log" 1
  else
    why="kód $rc"; [ $rc -eq 124 ] && why="TIMEOUT po ${TIMEOUT} s"
    echo "FAIL  $n (${dt} s, $why)"; FAIL+=("$n ($why)")
    ukaz_log "$log" "$VERBOSE"
  fi
done

# --- souhrn ----------------------------------------------------------------------------------------------
echo
echo "================ Souhrn ($(( $(date +%s) - T_START )) s) ================"
echo "prošlo:     ${#PASS[@]}"
echo "selhalo:    ${#FAIL[@]}"
for x in ${FAIL[@]+"${FAIL[@]}"}; do echo "  ✗ $x"; done
echo "přeskočeno: ${#SKIP[@]}"
for x in ${SKIP[@]+"${SKIP[@]}"}; do echo "  – $x"; done
echo "(tests/live/ se nespouští – vyžaduje Mac; logy: $LOGS)"
[ ${#FAIL[@]} -eq 0 ]
