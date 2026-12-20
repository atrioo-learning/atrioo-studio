#!/bin/sh
# Copy the html-deck engine into the plugin (code only: its READMEs are internal Spanish docs).
# Usage: tools/sync-engine.sh /path/to/html-deck
set -e
SRC="${1:?Usage: tools/sync-engine.sh /path/to/html-deck}"
DEST="$(cd "$(dirname "$0")/.." && pwd)/plugins/atrioo-studio/skills/html-presentation-creator/html-deck"
rm -rf "$DEST"
mkdir -p "$DEST"
for d in build engine converter schema; do
  rsync -a --exclude 'README.md' --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' "$SRC/$d" "$DEST/"
done
echo "html-deck copied to $DEST"
