#!/bin/sh
# Push-to-talk voice loop. Core must be running. Needs the [voice] extra + mic permission.
exec "$(dirname "$0")/../.venv/bin/python" -m tars.voice.ptt
