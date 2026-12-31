#!/bin/sh
set -eu
CDPATH= cd -P "$(dirname "$0")"
exec python3 -I -B demo_review.py --open "$@"
