#!/usr/bin/env bash
# Build command for hosts that deploy from git (Render, Railway...).
# The styles are built on your computer (npm run build) and sent with the code.
set -euo pipefail
python -m pip install -r requirements.txt
python manage.py deploy
