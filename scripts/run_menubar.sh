#!/bin/sh
# Launch the TARS menu-bar app. Needs the [ui] extra:  pip install -e ".[ui]"
exec "$(dirname "$0")/../.venv/bin/python" -m tars.menubar
