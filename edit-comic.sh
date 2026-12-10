#!/bin/sh
# Opens the Comic Studio in your browser (macOS / Linux). Ctrl+C to stop.
cd "$(dirname "$0")" || exit 1
exec python3 comics/studio/serve.py "$@"
