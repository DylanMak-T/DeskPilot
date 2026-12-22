#!/bin/bash
set -eu
: "${RESTART_CHECK_DIR:?}"
cd "$(dirname "$0")/.."
export DEEPSEEK_API_KEY=""
py=backend/.venv/bin/python
case "$1" in
start)
  rm -f "$RESTART_CHECK_DIR/port"
  nohup "$py" scripts/restart.py start >"$RESTART_CHECK_DIR/server.log" 2>&1 </dev/null &
  p=$!
  for i in $(seq 1 90); do
    if [ -s "$RESTART_CHECK_DIR/port" ] && curl --noproxy '*' -fsS "http://127.0.0.1:$(cat "$RESTART_CHECK_DIR/port")/" >/dev/null 2>&1; then echo "$p"; exit 0; fi
    kill -0 "$p" 2>/dev/null || exit 1
    sleep .1
  done
  kill "$p"; exit 1;;
write|read) "$py" scripts/restart.py "$@";;
stop) :;;
*) exit 1;;
esac
