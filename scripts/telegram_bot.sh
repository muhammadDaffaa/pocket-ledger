#!/usr/bin/env bash
# Safe lifecycle management for the Pocket Ledger Telegram TEST bot.
# Targets ONLY the pocket-ledger-telegram-test user service.
# Never starts a second polling instance; never touches DEV/Production.
set -euo pipefail

UNIT="pocket-ledger-telegram-test.service"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_SRC="$REPO_DIR/deploy/systemd/$UNIT"
UNIT_DST="$HOME/.config/systemd/user/$UNIT"

bot_pids() {
  ps -eo pid,args | awk '$2 ~ /python/ && $3 == "-m" && $4 == "features.telegram.bot" {print $1}'
}

main_pid() {
  systemctl --user show -p MainPID --value "$UNIT" 2>/dev/null || echo 0
}

guard_no_foreign_bot() {
  local main foreign
  main="$(main_pid)"
  foreign="$(bot_pids | grep -vx "$main" || true)"
  if [ -n "$foreign" ]; then
    echo "REFUSING: Telegram bot process not owned by $UNIT exists (PID: $foreign)." >&2
    echo "Stop it manually first; never run two polling instances." >&2
    exit 1
  fi
}

case "${1:-status}" in
  install)
    mkdir -p "$(dirname "$UNIT_DST")"
    install -m 644 "$UNIT_SRC" "$UNIT_DST"
    systemctl --user daemon-reload
    echo "Installed $UNIT_DST (not enabled, not started)."
    ;;
  status)
    systemctl --user status "$UNIT" --no-pager || true
    echo "Bot PIDs: $(bot_pids | tr '\n' ' ')"
    ;;
  start)
    guard_no_foreign_bot
    systemctl --user start "$UNIT"
    systemctl --user is-active "$UNIT"
    ;;
  stop)
    systemctl --user stop "$UNIT"
    echo "Stopped $UNIT. Remaining bot PIDs: $(bot_pids | tr '\n' ' ')"
    ;;
  restart)
    guard_no_foreign_bot
    systemctl --user restart "$UNIT"
    systemctl --user is-active "$UNIT"
    ;;
  enable)
    guard_no_foreign_bot
    systemctl --user enable "$UNIT"
    ;;
  logs)
    tail -n "${2:-50}" /home/raspi/pocket-ledger-telegram-bot.log
    ;;
  health)
    systemctl --user is-active "$UNIT"
    echo "MainPID: $(main_pid)"
    echo "Bot PIDs: $(bot_pids | tr '\n' ' ')"
    for port in 8013 8012 8002; do
      printf "health %s " "$port"
      curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:$port/health"
    done
    ;;
  *)
    echo "Usage: $0 {install|status|start|stop|restart|enable|logs [n]|health}" >&2
    exit 2
    ;;
esac
