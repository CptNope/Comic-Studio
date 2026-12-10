#!/bin/sh
# Sets up Comic Studio on this computer: Python packages, the ComfyUI add-on, the models.
# It asks before every step. Details: docs/install.md
cd "$(dirname "$0")" || exit 1
exec python3 setup/install.py "$@"
