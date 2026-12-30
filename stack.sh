#!/usr/bin/env bash
# Integrated grok-register + grok-iq stack launcher (3-file compose).
cd "$(dirname "$0")"
C='docker compose -f compose.yaml -f compose.grokiq.yaml -f compose.fabric.yaml'
case "${1:-up}" in
  up) shift; $C up -d "$@" ;;
  down) $C down ;;
  ps) $C ps ;;
  logs) shift; $C logs -f "$@" ;;
  config) $C config ;;
  *) echo 'usage: stack.sh [up|down|ps|logs|config]'; exit 1 ;;
esac
