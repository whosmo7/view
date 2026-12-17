#!/usr/bin/env bash
# Download Metrica Sports Sample_Game_1 (tracking + events) into data/. Not committed to git.
set -euo pipefail
cd "$(dirname "$0")/.."
BASE="https://raw.githubusercontent.com/metrica-sports/sample-data/master/data/Sample_Game_1"
mkdir -p data/Sample_Game_1
for f in Sample_Game_1_RawEventsData.csv Sample_Game_1_RawTrackingData_Home_Team.csv Sample_Game_1_RawTrackingData_Away_Team.csv; do
  [ -f "data/Sample_Game_1/$f" ] && { echo "have $f"; continue; }
  echo "fetching $f"
  curl -fsSL "$BASE/$f" -o "data/Sample_Game_1/$f"
done
echo "done: data/Sample_Game_1"
