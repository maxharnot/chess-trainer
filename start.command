#!/bin/bash
# Trener szachowy – uruchomienie na macOS (dwuklik w Finderze albo ./start.command w Terminalu)
cd "$(dirname "$0")" || exit 1
set -e

echo "== Trener szachowy =="

# 1) Python 3.9+
PY=$(command -v python3 || true)
if [ -z "$PY" ]; then
  echo "Brak python3. Zainstaluj Pythona z https://www.python.org/downloads/ i uruchom ponownie."; read -r; exit 1
fi

# 2) Środowisko i biblioteki (tylko za pierwszym razem)
if [ ! -d .venv ]; then
  echo "Tworzę środowisko Pythona…"
  "$PY" -m venv .venv
fi
source .venv/bin/activate
if [ ! -f .venv/.deps_ok ] || [ requirements.txt -nt .venv/.deps_ok ]; then
  echo "Instaluję biblioteki…"
  pip install -q --upgrade pip
  pip install -q -r requirements.txt
  touch .venv/.deps_ok
fi

# 3) Stockfish (pobierany raz z oficjalnej strony projektu na GitHubie)
mkdir -p engine
if [ ! -x engine/stockfish ]; then
  if command -v stockfish >/dev/null 2>&1; then
    ln -sf "$(command -v stockfish)" engine/stockfish
  else
    if [ "$(uname -m)" = "arm64" ]; then
      ASSET=stockfish-macos-m1-apple-silicon.tar
    elif sysctl -n machdep.cpu.leaf7_features 2>/dev/null | grep -q AVX2; then
      ASSET=stockfish-macos-x86-64-avx2.tar
    else
      ASSET=stockfish-macos-x86-64-sse41-popcnt.tar
    fi
    echo "Pobieram Stockfish 17.1 ($ASSET)…"
    curl -fL -o engine/sf.tar "https://github.com/official-stockfish/Stockfish/releases/download/sf_17.1/$ASSET"
    tar -xf engine/sf.tar -C engine
    BIN=$(find engine/stockfish -maxdepth 1 -type f -name 'stockfish-macos*' | head -1)
    mv "$BIN" engine/stockfish.bin
    rm -rf engine/stockfish engine/sf.tar
    mv engine/stockfish.bin engine/stockfish
    chmod +x engine/stockfish
  fi
fi

# 4) Start (przeglądarka otworzy się sama: http://localhost:5173)
echo "Startuję. Zamknij to okno, żeby wyłączyć trenera."
python -m app.server
