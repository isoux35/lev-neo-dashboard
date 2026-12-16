#!/bin/sh
set -eu
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
docker run --rm -v "${SCRIPT_DIR}:/src" muslcc/x86_64:arm-linux-musleabi \
    gcc -march=armv5te -static -Os -Wall -Wextra -o /src/lev-helper /src/lev-helper.c
file "${SCRIPT_DIR}/lev-helper"
ls -lh "${SCRIPT_DIR}/lev-helper"
