#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
python -m pip install -r requirements.txt
exec python main.py
