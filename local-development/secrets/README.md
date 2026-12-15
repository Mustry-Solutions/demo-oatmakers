# local-development/secrets: local stand-ins for the referenced secrets

These are NOT secrets. They are the documented defaults for the local compose
stack, committed on purpose so the same referenced-secret configuration works
on your machine and on production:

| File | Local value | On production |
|---|---|---|
| `POSTGRES_USERNAME` | `ignition` | not mounted (Ignition only accepts a referenced secret for the password; the username is the plain setting `ignition`) |
| `POSTGRES_PASSWORD` | `oatmakers-local-pw` | the production database password, mounted by the server stack |
| `GRAFANA_ADMIN_PASSWORD` | `oatmakers-local-grafana` | a long random password, mounted into Grafana only; nobody signs in with it (`services/observability/grafana/grafana.ini`) |
| `VAULT_READ_TOKEN` | `oatmakers-local-vault-read-token` | Secrets scene: a random token made by hand, mounted into the gateway and into the `vault` service |
| `VAULT_ROTATE_TOKEN` | `oatmakers-local-vault-rotate-token` | Secrets scene: a second random token, mounted the same way |
| `RABBITMQ_PASSWORD` | `oatmakers-local-amqp` | the password of the RabbitMQ user `oatmakers` (AMQP scene), mounted into the gateway and the `rabbitmq` service |

`docker-compose.yaml` mounts this folder at `/run/secrets/` in the local
gateway, the test gateway, the local database and RabbitMQ. The gateway's file secret
provider `environment` reads `/run/secrets/POSTGRES_PASSWORD`, the same path it
reads on cloud.mustrysolutions.com, so a database connection that references
the secret `POSTGRES_PASSWORD` resolves locally and on production, each
against its own database. The database container reads the same files at its
first start (`POSTGRES_USER_FILE` / `POSTGRES_PASSWORD_FILE`), and
`scripts/migrate.sh` and the Part 0 test workflow use them for migrations.

Real secrets never go in this folder. Production values live on the
production server only.

The two Vault tokens belong to the Secrets scene (`docs/customer-demo.md`).
The `vault` service creates them in its in-memory Vault at every start, with
exactly these values: one may only read the demo secret, the other may only
write it. The gateway's Vault providers and its rotate button read the same
files through the provider `environment`. A token holds letters, digits, `-`
and `_` only, at least 24 of them.
