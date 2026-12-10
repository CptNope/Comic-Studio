#!/bin/sh
# Makes a comic issue with ComfyUI (macOS / Linux): paints the panels that have no art, then builds.
# ComfyUI must be open with the comic_studio_queue add-on installed.
#   ./make-comic.sh lantern-street/example-01  paint missing panels and build the book
#   ./make-comic.sh my-comic-01 p01_2 cover    paint one NEW take of these panels
#   ./make-comic.sh my-comic-01 build          build only (no painting)
cd "$(dirname "$0")" || exit 1
ISSUE="$1"
if [ -z "$ISSUE" ]; then
  echo "Comic issues:"; for d in comics/*/issue.yaml comics/*/*/issue.yaml; do [ -f "$d" ] || continue; n=$(dirname "$d"); echo "   ${n#comics/}"; done
  printf "Which issue? "; read -r ISSUE
fi
ISSUE=${ISSUE#comics/}; ISSUE=${ISSUE%/issue.yaml}; ISSUE=${ISSUE%/}
[ -f "comics/$ISSUE/issue.yaml" ] || { echo "Can't find comics/$ISSUE/issue.yaml"; exit 1; }
shift 2>/dev/null
JOB="comic-$(echo "$ISSUE" | tr '/' '~')"
mkdir -p queue
rm -f "queue/$JOB.done" "queue/$JOB.failed" "queue/$JOB.result.json" "queue/$JOB.log"
python3 - "$ISSUE" "$JOB" "$@" <<'PY'
import json, sys
issue, job, ids = sys.argv[1], sys.argv[2], sys.argv[3:]
o = {"cmd": "pipeline", "config": f"comics/{issue}/issue.yaml"}
if ids:
    o["only"] = ids
json.dump(o, open(f"queue/{job}.job.json", "w"))
PY
echo "Queued. ComfyUI is working on it; Ctrl+C stops watching, not the job."
echo "Progress: queue/$JOB.log    Finished book: comics/$ISSUE/out"
LAST=""; WAITED=0
while :; do
  [ -f "queue/$JOB.done" ] && { echo; echo "Done."; cat "comics/$ISSUE/out/report.txt" 2>/dev/null; exit 0; }
  [ -f "queue/$JOB.failed" ] && { echo; echo "Something went wrong. The log says:"; tail -n 25 "queue/$JOB.log"; exit 1; }
  if [ -f "queue/$JOB.job.json" ]; then WAITED=$((WAITED+5)); [ $WAITED -eq 60 ] && echo "Not started yet. Is ComfyUI open with the comic_studio_queue add-on?"; fi
  if [ -f "queue/$JOB.log" ]; then LINE=$(tail -n 1 "queue/$JOB.log"); [ "$LINE" != "$LAST" ] && echo "$LINE"; LAST="$LINE"; fi
  sleep 5
done
