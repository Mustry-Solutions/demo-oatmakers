#!/usr/bin/env bash
# Give a git worktree its own copy of the local stack, and remove it again.
#
# docker-compose.yaml names every container, volume and network after the
# compose project (`oatmakers`). A worktree that ran scripts/setup.sh with the
# main checkout's settings would take over the main stack and rebind it to the
# worktree. `prepare` writes the worktree a .env with its own project name and
# free host ports, so both stacks run side by side. T3 Code runs `prepare`
# when it creates a worktree for a thread and `remove` when the thread settles
# (see t3.json).
#
# Usage:
#   scripts/worktree-stack.sh prepare   # write .env (an existing .env is kept)
#   scripts/worktree-stack.sh remove    # teardown --volumes of this worktree's stack
#
# Both refuse to act in the main checkout, and `remove` only touches a stack
# whose .env sets a project name other than `oatmakers`. The worktree's stack
# leaves LAB_USER at its placeholder, so it never starts a second test runner.

set -euo pipefail

# shellcheck source=lib.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib.sh"
cd "$PROJECT_ROOT"

if [ "$(git rev-parse --path-format=absolute --git-dir)" = \
     "$(git rev-parse --path-format=absolute --git-common-dir)" ]; then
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

prepare() {
  if [ -f .env ]; then
    echo "Keeping the existing .env (stack: $(stack_name), gateway: $(gateway_url))."
    return 0
  fi

  local slug project slot gateway test_gateway postgres
  # Compose project names allow lowercase letters, digits, dashes, underscores.
  slug="$(printf '%s' "$(basename "$PROJECT_ROOT")" | tr '[:upper:]' '[:lower:]' \
          | tr -c 'a-z0-9_-' '-' | tr -s '-' | cut -c1-40)"
  slug="${slug#-}"
  project="oatmakers-${slug%-}"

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

  {
    cat .env.example
    echo
    echo "# Written by scripts/worktree-stack.sh: this worktree's own stack."
    echo "COMPOSE_PROJECT_NAME=$project"
    echo "GATEWAY_PORT=$gateway"
    echo "TEST_GATEWAY_PORT=$test_gateway"
    echo "POSTGRES_PORT=$postgres"
  } > .env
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
  CI=1 scripts/teardown.sh --volumes
}

case "${1:-}" in
  prepare) prepare ;;
  remove)  remove ;;
  *)
    echo "Usage: scripts/worktree-stack.sh {prepare|remove}" >&2
    exit 2
    ;;
esac
