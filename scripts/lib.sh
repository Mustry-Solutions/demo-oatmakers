#!/bin/bash
# Shared helpers for setup.sh / scan.sh / reset-trial.sh.
# Sourced, not executed: . "$(dirname "$0")/lib.sh"

# Colors and shared constants below are consumed by the scripts that source
# this file, so shellcheck cannot see their use from here.
# shellcheck disable=SC2034

# Guard against direct execution.
if [ "${BASH_SOURCE[0]}" = "${0}" ]; then
  echo "scripts/lib.sh is meant to be sourced, not executed." >&2
  exit 1
fi

# Idempotent: only initialize once.
if [ "${_LAB_LIB_LOADED:-0}" = "1" ]; then
  return 0
fi
_LAB_LIB_LOADED=1

# Repo + scripts dir (works regardless of caller's cwd).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Colors. Suppress when stdout isn't a terminal or NO_COLOR is set.
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  RED=$'\033[0;31m'
  GREEN=$'\033[0;32m'
  YELLOW=$'\033[1;33m'
  NC=$'\033[0m'
else
  RED=''; GREEN=''; YELLOW=''; NC=''
fi

# Read a single KEY from a .env-style file (default: <repo>/.env).
# Strips optional single/double quotes around the value.
env_value() {
  local key="$1"
  local env_file="${2:-$PROJECT_ROOT/.env}"
  [ -f "$env_file" ] || { echo ""; return; }
  local v
  v="$(grep -E "^[[:space:]]*${key}=" "$env_file" | head -n1 | cut -d= -f2-)"
  v="${v%\"}"; v="${v#\"}"
  v="${v%\'}"; v="${v#\'}"
  printf '%s' "$v"
}

# A setting from the environment first, then .env, then a default. Same
# precedence docker compose uses for the port overrides.
setting() {
  local key="$1" default="$2" value
  value="${!key:-}"
  [ -n "$value" ] || value="$(env_value "$key")"
  printf '%s' "${value:-$default}"
}

# The two gateways of docker-compose.yaml.
gateway_port() {
  case "${1:-local}" in
    local) setting GATEWAY_PORT 8088 ;;
    test)  setting TEST_GATEWAY_PORT 8090 ;;
    *)     return 1 ;;
  esac
}

gateway_url() {
  local port
  port="$(gateway_port "${1:-local}")" || return 1
  printf 'http://localhost:%s' "$port"
}

# Container names start with the compose project name: `oatmakers` unless .env
# sets COMPOSE_PROJECT_NAME (a second copy of the stack on one machine).
stack_name() {
  setting COMPOSE_PROJECT_NAME oatmakers
}

# True in a linked git worktree, false in the main checkout.
in_linked_worktree() {
  [ "$(git -C "$PROJECT_ROOT" rev-parse --path-format=absolute --git-dir)" != \
    "$(git -C "$PROJECT_ROOT" rev-parse --path-format=absolute --git-common-dir)" ]
}

# A worktree on the default stack name would take over (or stop) the main
# checkout's stack and rebind it to the worktree. Call before touching Docker.
require_own_stack_in_worktree() {
  if in_linked_worktree && [ "$(stack_name)" = "oatmakers" ]; then
    echo -e "${RED}This git worktree has no stack of its own and would take over the main checkout's.${NC}" >&2
    echo "Run scripts/worktree-stack.sh prepare first." >&2
    exit 1
  fi
}

gateway_container() {
  case "${1:-local}" in
    local) printf '%s-gateway' "$(stack_name)" ;;
    test)  printf '%s-test-gateway' "$(stack_name)" ;;
    *)     return 1 ;;
  esac
}

# Each gateway has its own database server: the local one and, for Part 0,
# the test gateway's test-postgres.
db_container() {
  case "${1:-local}" in
    local) printf '%s-postgres' "$(stack_name)" ;;
    test)  printf '%s-test-postgres' "$(stack_name)" ;;
    *)     return 1 ;;
  esac
}

# Populate IGNITION_API_KEY: an exported value wins (CI sets it), otherwise
# the one scripts/generate-api-key.sh wrote into .env. Both local gateways
# accept the same key.
load_api_key_from_env() {
  if [ -n "${IGNITION_API_KEY:-}" ]; then
    return 0
  fi
  IGNITION_API_KEY="$(env_value IGNITION_API_KEY)"
  export IGNITION_API_KEY
}

# Returns 0 if IGNITION_API_KEY is empty or an obvious placeholder.
is_placeholder_api_key() {
  case "${IGNITION_API_KEY:-}" in
    ''|*replace-me*) return 0 ;;
    *) return 1 ;;
  esac
}

# Wait until a gateway is RUNNING and not COMMISSIONING. StatusPing reports
# {"state":"RUNNING","details":"COMMISSIONING"} while a boot-time module trust
# check runs, so a plain grep for RUNNING is not enough.
wait_gateway_running() {
  local url="$1" tries="${2:-60}" state=''
  for _ in $(seq 1 "$tries"); do
    state="$(curl -fsS -m 3 "$url/StatusPing" 2>/dev/null || true)"
    if echo "$state" | grep -q '"state":"RUNNING"' && ! echo "$state" | grep -q COMMISSIONING; then
      return 0
    fi
    sleep 5
  done
  LAST_GATEWAY_STATE="$state"
  return 1
}

# HTTP status of an authenticated call with IGNITION_API_KEY. A config scan is
# what every deploy sends and is harmless to repeat. 401 means the gateway does
# not know the key (it loads token resources at boot only); 403 means it knows
# the key but its security-properties do not grant it yet (a test gateway
# before its first deploy). 000 means no answer.
api_key_status() {
  curl -sS -o /dev/null -w '%{http_code}' -X POST -m 30 \
    -H "X-Ignition-API-Token: ${IGNITION_API_KEY:-}" \
    "$1/data/api/v1/scan/config" 2>/dev/null || true
}
