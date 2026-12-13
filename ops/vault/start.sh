#!/bin/sh
# The secret store of the Secrets scene: HashiCorp Vault, kept in memory.
#
# It holds one made-up secret, the API key of a fictional ERP, and nothing of the
# demo itself. Every start is a new, empty Vault: this script initialises it, enables
# one KV v2 engine, writes two policies and creates the two tokens the gateway holds.
# Then it revokes the root token. After that nobody has more rights on this Vault
# than those two tokens, and the unseal key is gone with this script's variables.
#
#   /run/secrets/VAULT_READ_TOKEN     what the module's two secret providers log in with:
#                                     it can read secret/demo/* and see its versions
#   /run/secrets/VAULT_ROTATE_TOKEN   what the Rotate button writes with: it can write
#                                     secret/demo/erp-api-key and nothing else, not even read it
#
# The gateway writes the first key itself (application.vault), so no secret value is
# seeded here. A restart of this container forgets every key and every version; the
# gateway notices and writes a new key within a minute.
set -eu
umask 077

fail() { echo "vault: $*" >&2; exit 1; }
secret() {
  [ -r "/run/secrets/$1" ] || fail "/run/secrets/$1 is missing: create it (docs/customer-demo.md, Secrets)."
  value="$(cat "/run/secrets/$1")"
  # A token is used as an HTTP header and as a Vault token ID, which takes no dot.
  case "$value" in *[!A-Za-z0-9_-]*) fail "/run/secrets/$1 may only hold letters, digits, - and _ (no line break inside, no dot).";; esac
  [ "${#value}" -ge 24 ] || fail "/run/secrets/$1 is shorter than 24 characters."
  printf '%s' "$value"
}
read_token="$(secret VAULT_READ_TOKEN)"
rotate_token="$(secret VAULT_ROTATE_TOKEN)"
[ "$read_token" != "$rotate_token" ] || fail "the two tokens must differ."

export VAULT_ADDR=http://127.0.0.1:8200
cat > /tmp/vault.hcl <<'HCL'
storage "inmem" {}
listener "tcp" {
  address     = "0.0.0.0:8200"
  tls_disable = true
}
disable_mlock     = true
ui                = false
log_level         = "warn"
# The two tokens below must outlive any uptime of this container.
default_lease_ttl = "87600h"
max_lease_ttl     = "87600h"
HCL
rm -f /tmp/seeded
vault server -config=/tmp/vault.hcl &
server=$!
trap 'kill "$server" 2>/dev/null; wait "$server"; exit 0' TERM INT

tries=0
until wget -q -O /dev/null "$VAULT_ADDR/v1/sys/seal-status" 2>/dev/null; do
  tries=$((tries + 1)); [ "$tries" -lt 60 ] || fail "the server did not start."
  kill -0 "$server" 2>/dev/null || fail "the server stopped."
  sleep 1
done

# One key share. It and the root token only ever exist in these two variables.
init="$(vault operator init -key-shares=1 -key-threshold=1 -format=json | tr -d ' \n')"
unseal="$(printf '%s' "$init" | sed -n 's/.*"unseal_keys_b64":\["\([^"]*\)".*/\1/p')"
root="$(printf '%s' "$init" | sed -n 's/.*"root_token":"\([^"]*\)".*/\1/p')"
unset init
[ -n "$unseal" ] && [ -n "$root" ] || fail "could not initialise."
vault operator unseal "$unseal" > /dev/null
unset unseal
export VAULT_TOKEN="$root"
unset root

vault secrets enable -path=secret -version=2 kv > /dev/null
# The key gets a new version at every rotation: keep five.
vault write secret/config max_versions=5 > /dev/null

vault policy write oat-read - > /dev/null <<'HCL'
path "secret/data/demo/*"     { capabilities = ["read"] }
path "secret/metadata/demo"   { capabilities = ["list"] }
path "secret/metadata/demo/*" { capabilities = ["list", "read"] }
HCL
vault policy write oat-rotate - > /dev/null <<'HCL'
path "secret/data/demo/erp-api-key" { capabilities = ["create", "update"] }
HCL

token() {
  vault token create -id="$1" -policy="$2" -no-default-policy -orphan -ttl=87600h -display-name="$3" > /dev/null
}
token "$read_token" oat-read gateway-providers
token "$rotate_token" oat-rotate gateway-rotate-button
unset read_token rotate_token

vault token revoke -self > /dev/null
unset VAULT_TOKEN
touch /tmp/seeded
echo "vault: in memory, seeded with two policies and two tokens; the root token is revoked."
wait "$server"
