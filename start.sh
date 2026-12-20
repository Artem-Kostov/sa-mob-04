#!/bin/sh
set -eu
cd "$(dirname "$0")"
test -x .venv/bin/python || python3 -m venv .venv
.venv/bin/python -c 'import flask, yaml, pytest' 2>/dev/null || .venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest -q || echo "Есть упавшие тесты. Подробности выше."
exec .venv/bin/python -m app.main
