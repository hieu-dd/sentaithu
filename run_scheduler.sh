#!/usr/bin/env bash
set -euo pipefail

DIR="/home/bakarot/sen-tai-thu-marketing/auto_tool"
PY="$DIR/.venv/bin/python"

"$PY" "$DIR/video_maker.py"
"$PY" "$DIR/social_bot.py" --post-next
