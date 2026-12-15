#!/usr/bin/env bash
# Give a git worktree its own copy of the local stack, and remove it again.
#
# docker-compose.yaml names every container, volume and network after the
# compose project (`oatmakers`). A worktree that ran scripts/setup.sh with the
# main checkout's settings would take over the main stack and rebind it to the
# worktree. `prepare` gives the worktree's .env its own project name and free
# host ports, so both stacks run side by side. T3 Code runs `prepare` when it
# creates a worktree for a thread and `remove` when the thread settles (see
# t3.json).
#
# Usage:
#   scripts/worktree-stack.sh prepare   # own project name + ports in .env
#   scripts/worktree-stack.sh remove    # teardown --volumes of this worktree's stack
#
# Both do nothing in the main checkout. `prepare` keeps a .env that already
# names a stack of its own; one without (say, copied from the main checkout)
# gets a project name and ports appended. `remove` only touches the project
# its .env names, and never `oatmakers`. The worktree's stack leaves LAB_USER
# at its placeholder, so it never starts a second test runner.

set -euo pipefail

# shellcheck source=lib.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"
cd "$PROJECT_ROOT"

if ! in_linked_worktree; then
  echo "Not a git worktree: the main checkout keeps the default stack. Nothing to do."
  exit 0
fi

# A port is taken when something listens on it or another worktree's .env
# already claims it (that stack may just be stopped).
port_taken() {
  local port="$1" wt
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    return 0
  fi
  while IFS= read -r wt; do
    [ "$wt" = "$PROJECT_ROOT" ] && continue
    grep -qE "^[[:space:]]*[A-Z_]*PORT=${port}[[:space:]]*$" "$wt/.env" 2>/dev/null && return 0
  done < <(git worktree list --porcelain | sed -n 's/^worktree //p')
  return 1
}

# Two worktrees created at once must not pick the same ports.
LOCK="$(git rev-parse --path-format=absolute --git-common-dir)/worktree-stack.lock"
take_lock() {
  local _
  for _ in $(seq 1 60); do
    mkdir "$LOCK" 2>/dev/null && { trap 'rmdir "$LOCK"' EXIT; return 0; }
    sleep 0.5
  done
  echo -e "${RED}Timed out waiting for $LOCK (remove it if no other prepare is running).${NC}" >&2
  exit 1
}

prepare() {
  local current
  current="$(env_value COMPOSE_PROJECT_NAME)"
  if [ -f .env ] && [ -n "$current" ] && [ "$current" != "oatmakers" ]; then
    echo "Keeping the existing .env (stack: $current, gateway: http://localhost:$(env_value GATEWAY_PORT))."
    return 0
  fi

  # Compose project names allow lowercase letters, digits, dashes and
  # underscores. The path hash keeps two worktrees with the same folder name
  # apart.
  local slug hash project slot gateway test_gateway postgres
  slug="$(printf '%s' "$(basename "$PROJECT_ROOT")" | tr '[:upper:]' '[:lower:]' \
          | tr -c 'a-z0-9_-' '-' | tr -s '-' | cut -c1-30)"
  slug="${slug#-}"; slug="${slug%-}"
  hash="$(printf '%s' "$PROJECT_ROOT" | git hash-object --stdin | cut -c1-6)"
  project="oatmakers-${slug:+$slug-}$hash"

  take_lock
  # Slot n moves the gateway to 8088+10n, the test gateway to 8090+10n and
  # Postgres to 5432+n, clear of the defaults (slot 0).
  for slot in $(seq 1 99); do
    gateway=$((8088 + 10 * slot))
    test_gateway=$((8090 + 10 * slot))
    postgres=$((5432 + slot))
    if ! port_taken "$gateway" && ! port_taken "$test_gateway" && ! port_taken "$postgres"; then
      break
    fi
    slot=""
  done
  if [ -z "$slot" ]; then
    echo -e "${RED}No free port slot found for this worktree's stack.${NC}" >&2
    exit 1
  fi

  if [ -f .env ]; then
    # Drop the settings this script owns, keep everything else.
    grep -vE '^[[:space:]]*(COMPOSE_PROJECT_NAME|GATEWAY_PORT|TEST_GATEWAY_PORT|POSTGRES_PORT)=' .env > .env.tmp || true
  else
    cp .env.example .env.tmp
  fi
  {
    echo
    echo "# Written by scripts/worktree-stack.sh: this worktree's own stack."
    echo "COMPOSE_PROJECT_NAME=$project"
    echo "GATEWAY_PORT=$gateway"
    echo "TEST_GATEWAY_PORT=$test_gateway"
    echo "POSTGRES_PORT=$postgres"
  } >> .env.tmp
  mv .env.tmp .env
  echo -e "${GREEN}Wrote .env for stack '$project': gateway http://localhost:$gateway, postgres localhost:$postgres.${NC}"
  echo "Start it with scripts/setup.sh."
}

remove() {
  local project
  project="$(env_value COMPOSE_PROJECT_NAME)"
  if [ -z "$project" ] || [ "$project" = "oatmakers" ]; then
    echo "This worktree's .env sets no stack of its own; leaving the default stack alone."
    return 0
  fi
  echo "Removing stack '$project' and its volumes."
  # Pass the name explicitly: docker compose prefers an exported
  # COMPOSE_PROJECT_NAME over .env, and that could name another stack.
  COMPOSE_PROJECT_NAME="$project" CI=1 scripts/teardown.sh --volumes
}

case "${1:-}" in
  prepare) prepare ;;
  remove)  remove ;;
  *)
    echo "Usage: scripts/worktree-stack.sh {prepare|remove}" >&2
    exit 2
    ;;
esac
