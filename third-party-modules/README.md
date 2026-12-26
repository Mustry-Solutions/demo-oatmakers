# third-party-modules/

Third-party `.modl` files the pipeline installs on the gateway. A module lands
here in the same PR that registers it in
[`services/modules.json`](../services/modules.json) with its `certFingerprint`
and `licenseAgreementHash`; CI fails the PR when the two disagree. The deploy
ships the binaries, replaces the gateway's manifest, and restarts the gateway
only when something actually changed.

Locally the folder is mounted at `/third-party-modules` in the gateway, the
same path the manifest names on every gateway.

| Module | Version | Source | sha256 |
|---|---|---|---|
| `Mustry_UI-0.10.0.modl` (`com.mustrysolutions.perspective.components`) | 0.10.0, free | [Mustry-Solutions/mustry-perspective-component-module](https://github.com/Mustry-Solutions/mustry-perspective-component-module/releases/tag/v0.10.0) release `v0.10.0` | `8de99a824b5e5d9dfe8a0352313ae0f0ee359e449dfcdc5c59c2073b5be5b79e` |
| `PowerChart-Ultra-1.5.0.modl` (`com.mustrysolutions.powerchartultra`) | 1.5.0, free | [Mustry-Solutions/ignition-powerchart-ultra-module](https://github.com/Mustry-Solutions/ignition-powerchart-ultra-module/releases/tag/v1.5.0) release `v1.5.0` | `5bf3458d0e71acd4f033db7a319d0cab8f18931b7edbe095e9bd4bca781dfcf1` |
| `TimescaleDB-Historian-1.0.25-rc.1.modl` (`com.mustrysolutions.timescaledb`) | 1.0.25-rc.1, a prerelease, licensed (runs in trial mode until a licence is activated) | [Mustry-Solutions/timescaledb-historian-module](https://github.com/Mustry-Solutions/timescaledb-historian-module/releases/tag/v1.0.25-rc.1) release `v1.0.25-rc.1` | `0f96cd341eb5ce4e81d19066645d57f3a8db40d182a9a67aec3cee677f16c40b` |
| `Mustry-Notify-0.2.0.modl` (`com.mustrysolutions.notify`) | 0.2.0, licensed (delivers in trial mode until a licence is activated) | [Mustry-Solutions/ignition-alarm-notifications-module](https://github.com/Mustry-Solutions/ignition-alarm-notifications-module/releases/tag/v0.2.0) release `v0.2.0`, asset `Mustry-Notify.modl` | `af421d38c04a7a0ef4d75ff671a3d095b8584f59c355e61e1e2b4ac32b286792` |
| `Mustry-Observability-0.10.0.modl` (`com.mustrysolutions.observability`) | 0.10.0, licensed (exports in trial mode until a licence is activated) | [Mustry-Solutions/ignition-observability-module](https://github.com/Mustry-Solutions/ignition-observability-module/releases/tag/v0.10.0) release `v0.10.0`, asset `Mustry-Observability.modl` | `af91f6d85349e09cc6c76b498007a78d6892f1f50985bbf5c0444f497294c360` |
| `Mustry-NATS-1.0.0-rc.1.modl` (`com.mustrysolutions.nats`) | 1.0.0-rc.1, a prerelease, licensed (runs in trial mode until a licence is activated) | [Mustry-Solutions/ignition-nats-module](https://github.com/Mustry-Solutions/ignition-nats-module/releases/tag/v1.0.0-rc.1) release `v1.0.0-rc.1`, asset `Mustry-NATS.modl` | `2e630df03be389f3668a5dfb7b679787d7131213b459be829b8dd09118051c54` |
| `Mustry-Secrets-0.4.0.modl` (`com.mustrysolutions.secrets`) | 0.4.0, licensed (reads secrets in trial mode until a licence is activated) | [Mustry-Solutions/ignition-secrets-module](https://github.com/Mustry-Solutions/ignition-secrets-module/releases/tag/v0.4.0) release `v0.4.0`, asset `Mustry-Secrets.modl` | `8fff36fec70d1153a8915b953abfec3a85a82f514231f2c64466b3afc4053927` |
| `Mustry-AMQP-1.0.2.modl` (`com.mustrysolutions.amqp`) | 1.0.2, licensed (runs in trial mode until a licence is activated) | [Mustry-Solutions/ignition-amqp-module](https://github.com/Mustry-Solutions/ignition-amqp-module/releases/tag/v1.0.2) release `v1.0.2`, asset `Mustry-AMQP.modl` | `9fc190a100435b747f9f4ee9f8ac9767d8f69040aec60fd84f67c4a088da9321` |
| `Project-Scan-Endpoint-1.0.0.modl` (`project-scan-endpoint`) | 1.0.0, free, MIT | [bw-design-group/ignition-project-scan-endpoint](https://github.com/bw-design-group/ignition-project-scan-endpoint/releases/tag/v1.0.0) release `v1.0.0` | `f0ffb9cf90f0dfb55647080399c4699a32d6ded0387e0142b7c1cb6212806722` |

The Project Scan Endpoint module is what Flint (the VS Code extension) calls
after you save a file: besides the gateway's own project scan, it tells open
Designers to reload the project. `flint.config.json` enables it for the local
gateway; `scripts/setup.sh` (through `scripts/generate-api-key.sh`) writes
the clone's API key into the gitignored token file it reads
(`.flint/tokens/local-api.json`).

The TimescaleDB Historian stores tag history in PostgreSQL through the
`timescaledb` extension (hypertables, compression, `time_bucket`). The local
database image and production's both ship the extension; the module creates
it on first use.

Where the two trust values of a new module come from is the lab 06 move: the
module and the gateway will tell you; this README won't.
