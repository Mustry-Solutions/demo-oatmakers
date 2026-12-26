# Oatmakers customer demo

Open https://cloud.mustrysolutions.com/data/perspective/client/oatmakers/ or launch **Oatmakers | Connected factory demo** from the Perspective launcher. Reload an existing session after a release.

All measurements and orders are simulated. Writes are confined to the `oat_demo` database schema and the `[default]OatmakersDemo` and `[default]OatMill` memory tags. What a visitor saves on the maintenance calendar, the team pages, the handover note and the recipes is shown back to that visitor only (see [Visitor records](#visitor-records)). The SCADA faceplates write operator settings (mode, Manual commands, valve position, alarm limits) to the simulated `OatMill` tags; no screen controls real equipment or changes customer records.

## Screens

| Route | Purpose |
|---|---|
| `/` | One-second throughput, current shift output, line conditions and alerts |
| `/scada` | Plant overview: every process area as a live tile; click a tile to open its SCADA screen |
| `/scada/intake`, `/scada/cleaning`, `/scada/dehulling`, `/scada/kiln`, `/scada/flaking`, `/scada/cutting`, `/scada/milling`, `/scada/packing`, `/scada/utilities` | Process area drawings with live instruments, motors, silo levels, trends and read-only detail popups |
| `/production` | Mustry Resource Timeline with shift, day, hour and week navigation; click a batch for details |
| `/maintenance` | Mustry Calendar: cleaning, planned maintenance and inspections, repeating and single, with the built-in editor and an .ics export |
| `/performance` | Mustry Date Time Range Picker controlling historical charts and aggregate metrics |
| `/alarms` | Active alarms of the plant (Alarm Status Table) and the journal of what came and went (Alarm Journal Table); the header shows the number of active alarms on every page |
| `/notifications` | Alarm Notifications module: trip the kiln fan, take the first channel down, and see the message retried, rerouted to the on-call phone and acknowledged in the name of the person notified |
| `/integrations/observability` | Mustry Observability module: the gateway's health and the plant's own numbers as Prometheus metrics, the Grafana dashboards next to them, and the failures of the Notifications page arriving in both |
| `/integrations/nats` | NATS module: the plant publishes its line readings to a NATS broker; cut the link to the broker and see the readings wait on the gateway and arrive in order, with none missing |
| `/integrations/secrets` | Secrets module: cut the link to Vault and see a key still resolve from the module's cache while the same Vault without a cache fails, then rotate the key and see the new version picked up |
| `/integrations/amqp` | AMQP module: the ERP sends production orders through RabbitMQ; take the plant offline, keep sending, and see each order wait on the broker and arrive once when the plant is back |
| `/quality` | Mustry Data Grid for batches in the selected dates, with measurement and inspection details; the batch popup draws the batch's genealogy with the Mustry Branching Diagram |
| `/recipes` | Mustry Code Editor: a recipe as JSON, checked on the gateway against the line limits before it is saved |
| `/operator` | Completed-batch output entry alongside an independently scrolling Mustry Data Grid; in touch panel mode the numbers are entered with the Mustry On-Screen Keyboard |
| `/handover` | Mustry Rich Text Editor: the shift handover note, and the same note read-only with a checklist that can be ticked |
| `/team` | Mustry Schedule, Roster, User and Holiday Manager in a tab container, on demo records |
| `/trends` and below | PowerChart Ultra on the TimescaleDB historian and the SQL Historian |
| `/settings` | Theme, line colours (Mustry Color Picker), touch panel mode, the screensaver (Mustry Idle Guard) and a reset of the visitor's own changes |
| `/demo/health` | Telemetry age, retained history and continuity status |
| `/modules` | Module showcase: every Mustry Solutions module in the demo with the version and state the gateway reports, what it does here, and a link to each page where it is at work |

Legacy `/process`, `/oee` and `/demo/input-fields` links open SCADA, Performance and Batch output. The course observatory remains at `/observatory`. The component library is removed from the customer navigation and routes.

## Demonstration walkthrough

1. Watch the factory throughput and line readings change every second.
2. Open SCADA in the menu and drill down to a process group and area, or open the plant overview and click a tile. Click a blue stream link to follow the product to the next area, and click an instrument, motor, valve or silo for its faceplate: change its mode or alarm limits there and watch the drawing follow.
3. On Performance, choose a live preset or exact calendar dates and times. The selected range controls the database query. Manual selections stop following the clock.
4. Open Production planning, change between shift and week scales, and inspect a batch.
5. In Quality, choose older dates, select a batch, inspect its measurements and record a demo inspection.
6. In Batch output, select a completed batch and record its actual output and bag count. The record appears in the grid and remains after reloading. The form has no internal scrollbar.
7. On a SCADA faceplate, press Open in Trends: the instrument's tag opens as a pen in PowerChart Ultra, read from the TimescaleDB historian.
8. In Quality, inspect a batch and follow its genealogy from the deliveries to the pallets. Hover a step for its details; click one to open its SCADA screen.
9. On the Maintenance calendar, drag across a day to plan a job, drag a job to another day, and change one occurrence of a repeating job.
10. In Recipes, set the steaming temperature to 95 and save: the gateway refuses it and says why. Set it to 84 and it is saved as your version.
11. Under Shift team, write the handover and tick a step on the reading side; then open Shifts and people and add a contact to the person the Night shift roster warns about.
12. In Settings, give a line another colour and open Production planning, switch on touch panel mode and open Batch output, or set the screensaver to one minute and leave the mouse alone.

## Data lifecycle

The dedicated gateway timer runs every second even without a browser. It records deterministic, changing measurements for three lines and writes their latest values to the OatMakers memory tags. Tag-history popups query the same recorded source. A disconnected source shows unavailable readings rather than invented browser values.

Fine telemetry is retained for six hours. Minute history, orders and inspections are retained for the shorter of 90 days and three calendar months. First deployment seeds the retained history. Watermarks fill gaps after downtime, bounded by those retention windows. Database advisory locks prevent overlapping generators and repeated timestamps insert nothing.

One-second production quantities sum to their minute totals. Charts use fine data for recent ranges and minute data for older ranges, with at most approximately 900 plotted points. Line filters and explicit start/end timestamps are applied in SQL. Throughput and power are normalized by the represented duration. The overview emphasizes current operation; slower aggregate efficiency metrics are on Performance.

Batch output and quality are derived from the line-specific recorded production plan. A peak moisture excursion can require review despite an acceptable average. Requests and inspections are persistent demo records; repeated submission IDs cannot create duplicates.

## Mustry UI module

The pinned signed `third-party-modules/Mustry_UI-0.10.0.modl` is the release recorded in `third-party-modules/README.md`, together with its sha256. The module manifest marks it as free, so it does not rely on a trial license. `services/modules.json` registers it with its certificate fingerprint and licence hash.

Every component of the module has a place in the demo:

| Component | Where | What it does there |
|---|---|---|
| Date Time Range Picker | Performance, Line stops, Quality | Its output is the queried range |
| Data Grid | Quality, Batch output | Batches and recorded output |
| Resource Timeline | Production planning | The three lines over shifts, with stops and changeovers |
| Pan & Zoom View | every SCADA area | Holds the fixed-size drawing |
| Calendar | Maintenance calendar | Repeating and single jobs, edited in place; one change handler saves every edit |
| Branching Diagram | Batch details popup | Genealogy of the batch; a click opens the step's SCADA screen |
| Code Editor | Recipes | JSON with live validation; the gateway checks the values |
| Rich Text Editor | Shift handover | Edit mode and display mode on the same note, with a checklist |
| Schedule, Roster, User and Holiday Manager | Shifts and people | The admin family in a tab container |
| On-Screen Keyboard | Batch output, in touch panel mode | Numeric keypad instead of the operating system's keyboard |
| Color Picker | Settings | Line colours for the charts and the planning timeline |
| Idle Guard | Header dock, so on every page | Screensaver that follows the lines' state and rate |
| Toasts (`system.mustry.toast`) | the pages above | The result of every save |

The same map is in the demo itself: `/modules` (last in the menu, generated by `tools/demo/build_showcase.py`) has a card per component that opens its page, next to a card for each of the other Mustry modules.

The module has no chart renderer: the shared history view pairs its range picker with a styled native Perspective XY chart, and the Trends pages use PowerChart Ultra. The picker output, not a separate preset dropdown, defines the queried range.

The four managers show and edit demo records, not the gateway's users, schedules and rosters: their reference scripts write to the gateway's user source, which a public gateway must never offer. The handlers in `application.records` take the events as untrusted: names are checked, only known roles are kept, a password in an event is never read, and each manager's `props.config` is protected.

The Idle Guard hears the gateway's alarms: one at High priority or above wakes the screen, a Medium one pins a banner over the idle mode. Its `config.alarm.sources` is `*OatMill*`, so anonymous sessions only receive the labels of the plant's own alarms.

## Visitor records

The maintenance calendar, the team pages, the handover note and the recipes take free text on a public demo. What a visitor saves there is therefore shown back to that visitor only. The starting records are fixed in `application.records`; `oat_demo.visitor_record` (migration 000008) holds each visitor's versions on top: a changed record replaces the starting one of the same name, a deleted one hides it. A signed-in user is the visitor by user name, an anonymous session by its browser's device id. A visitor keeps at most 300 records of at most 32 kB and 1 MB in all, for 30 days after the last change; Settings has a reset. The table holds 5,000 records at most: beyond that the least recently changed go first. Line colours, touch panel mode and the screensaver are session properties and last as long as the session.

## Local development

`docker-compose.yaml` runs Ignition 8.3.8 at http://localhost:8088 (`admin` / `password`) and TimescaleDB on PostgreSQL 17 at `localhost:5432`. Run `scripts/setup.sh`: it starts the database, applies the migrations, starts the gateway with the repository bind-mounted and the modules from `third-party-modules/`, and fixes the first-boot identity. Set `GATEWAY_PORT` or `POSTGRES_PORT` in `.env` when those ports are taken.

After changing resources:

```sh
scripts/scan.sh
scripts/validate.sh
# pip install ignition-lint==0.4.0
ignition-lint check
python3 tests/demo/test_database.py
python3 tests/demo/test_records.py
python3 tests/demo/test_historian_benchmark.py
python3 tests/test_deploy_payload.py
```

Database tests use a disposable `_test` database. They check real SQL, exact history ranges, line filters, moving fine telemetry, quantity reconciliation, retention, idempotency and recovery after weeks or months offline. The payload test runs the release steps of the Deploy workflow against a throwaway repository. `build_views.py` regenerates the Perspective resources and `tools/demo/check_generated.py` verifies they are committed. The SCADA drawings are generated by `build_scada.py` and the pages around the other Mustry UI components by `build_mustry_pages.py`; rebuilding requires no external project checkout.

## Cloud deployment and recovery

Release through an immutable project tag and the `release.yaml` pin; the Deploy workflow applies it on the production runner. Migrations run first, recorded in `schema_migrations` like every other environment. The demo's database connection logs in as `ignition` with the referenced secret `POSTGRES_PASSWORD` from the `environment` file provider; on production the server stack mounts the database password at `/run/secrets/POSTGRES_PASSWORD` and the workflow keeps the `ignition` role aligned with it.

Projects and gateway configuration are replaced as a whole and loaded through the scan API, except what the gateway owns: its name, internal users, API token, keys and tag values. A changed module manifest, module binary or JAR restarts the gateway once; project-only changes use hot scans.

After a deploy the workflow verifies that the one-second heartbeat advances, retained history is populated and all seven public routes respond. A failure fails the run; nothing is restored automatically. Roll back by reverting the release PR.

The Deploy workflow's readiness job runs every six hours (and on demand with `readiness_only`). It reads database health directly and checks public routes, so it does not require a Web Dev license. The optional `/system/webdev/oatmakers/api/demo-health` endpoint also returns health where Web Dev is available. An HTTP route check alone does not validate rendering; release review additionally exercises the real screens in a browser.

For failures, inspect Actions, Demo health, database connection `OatmakersDemo`, secret provider `environment` and gateway logger `Oatmakers.Demo`. Restoring the connection lets the timer catch up automatically. The server's nightly gateway and database backups are managed by the server stack.

## Process SCADA

SCADA follows the oat from truck to pallet: intake and raw oat silos, cleaning,
dehulling, kilning, the three production lines (flaking, cutting, milling),
packing, and the steam and compressed air utilities. The sidebar menu is a
Perspective Menu Tree: SCADA drills down into its process groups and areas, and
the current page is highlighted.

Each area is a fixed 1740 by 910 drawing under `Pages/Scada/Drawings/`, embedded
in Mustry Pan & Zoom by its page `Pages/Scada/<Area>` (the overview is
`Pages/Scada/Overview`). The reusable SCADA views are templates under
`Templates/Hmi/`, grouped per UDT so each type keeps its screen templates and
its faceplate together:

| Folder | Views | `tagPath` of |
|---|---|---|
| `AnalogInput/` | `Instrument` (optional `colour` for controllers), `Trend`, `Faceplate` | an `AnalogInput` (`Trend` also takes a `Silo`) |
| `Motor/` | `Motor`, `Fan`, `RotaryValve`, `Pump`, `Faceplate` | a `Motor` |
| `Valve/` | `ControlValve`, `ShutoffValve`, `Faceplate` | a `Valve` |
| `Silo/` | `Silo` (plus `height`), `Faceplate` | a `Silo` |
| `ProcessArea/` | `AreaState`, `Tile` | a `ProcessArea` (`.../<Area>/Area`) |

`Stream` (`text`, `target` route, `width`) and the 27 `Equipment/*` outlines
(`tag`, `title`, `width`, `height`, `labelX`, `labelY`) carry no tags.

A live template only needs the full instance path, for example
`[default]OatMill/Flaking/TIC501`: it reads value, unit, decimals, kind and
alarm state from the instance's members through indirect tag bindings, and its
tag label is the last path element. The equipment outlines carry no tags.

All graphics are Perspective drawings (`ia.shapes.svg`), never images: the
piping is one drawing per area, live state binds to drawing element properties
(fill paint, path, width, viewBox), and every text is a Label component. The
session property `showLabels` (default on) shows or hides all labels; the Labels
switch in the header dock (`Docks/Header`, on every page next to the breadcrumb)
toggles it. Blue stream links navigate to the area
that supplies or receives the product; grey links leave the plant. The page
header has previous and next buttons in process order.

### Faceplates

Clicking an instrument, motor, valve or silo opens its faceplate
`Templates/Hmi/<UDT>/Faceplate` as a popup with the instance path. A faceplate shows the name,
description and full tag path, the live value with status, the operator
settings, the Manual commands, and a chart with time and value axes over a 1 h,
8 h or 24 h preset. Settings are staged: edit them, then press Write to send them
to the tag (Cancel takes the live values back). Manual commands act immediately
and are only enabled in Manual:

| Faceplate | Writes | Chart |
|---|---|---|
| `AnalogInput` | `LowLimit`, `HighLimit` | measured value and alarm limits |
| `Motor` | `Mode` (Auto, Manual, Off); Start and Stop in Manual (`ManualRun`) | motor current |
| `Valve` | `Mode`, `PositionSP` (control valves in Manual); Open and Close in Manual (`ManualOpen`) | valve position |
| `Silo` | `LowLimit`, `HighLimit` | level and limits |

The chart uses the recorded line history for the line measurements and the
same deterministic model that drives the tags elsewhere. Open in Trends leaves
the faceplate for `/trends/timescale?tag=<path>`, where PowerChart Ultra reads
the same member from the TimescaleDB historian over the last hour. Written settings act
at once: Off stops a drive or closes a valve, Manual hands it to the Start/Stop
or Open/Close commands whatever the process state, and a limit change switches
the alarm. Switching to Manual is bumpless: the Manual command starts from the
current running or open state.

### Tags

`[default]OatMill/<Area>` holds one UDT instance per instrument, drive, valve
and silo on the drawing, plus an `Area` instance with the area state. UDT
parameters are exposed as expression members, so templates and faceplates can
read them from the instance path:

| UDT | Process members | Settings (written from faceplates) | Parameter members |
|---|---|---|---|
| `OatMill/AnalogInput` | `PV`, `Alarm` | `LowLimit`, `HighLimit` | `Kind`, `Description`, `Unit`, `Decimals` |
| `OatMill/Motor` | `Running`, `Fault`, `Current` | `Mode`, `ManualRun` | `Description`, `Duty`, `RatedCurrent` |
| `OatMill/Valve` | `Open`, `Position` | `Mode`, `ManualOpen`, `PositionSP` | `Description` |
| `OatMill/Silo` | `Level`, `Content`, `Alarm` | `LowLimit`, `HighLimit` | `Description`, `Product`, `Capacity` |
| `OatMill/ProcessArea` | `State`, `Running`, `LastUpdate` | | `Title` |

### Alarms

The limits are Ignition alarms, not only a colour on the drawing. `PV` of an
`AnalogInput` and `Level` of a `Silo` carry a `High` and a `Low` alarm whose
setpoints are bound to the instance's `HighLimit` and `LowLimit`, so a limit
written from a faceplate moves the alarm; `Fault` of a `Motor` carries a
`Fault` alarm. Instruments alarm at Medium priority, silos at Low, drive
faults at High, each after five seconds outside its limit. Signals without
real limits carry placeholders of plus or minus 1e9 and never alarm. The line
measurements alarm by themselves when the simulation stops a line or holds its
product: temperature below 55 °C, moisture above 13.0 %.

The alarm journal `Plant` stores the events in the demo database
(`alarm_events`, `alarm_event_data`) for 90 days. The Alarms page shows the
active alarms and the journal, the header dock counts the active ones on
every page, and PowerChart Ultra's `timescale` configuration names the journal
for its alarm overlay. Acknowledging on the Alarms page is open to every
visitor, as the faceplate settings are.

### Alarm notifications

The Mustry Alarm Notifications module (`com.mustrysolutions.notify`) sends the
alarms that name the pipeline `oatmakers/Mill`: the `Fault` alarm of every
`Motor`, and the six alarms of `[default]OatMill/Notify/KilnTrip`, the staged
trip of kiln fan FN401. The Notifications page (`/notifications`) shows what
the module is for, a failure handled well:

1. **Trip the kiln fan** writes an end time to `Notify/TripUntil`; `KilnTrip`
   is true until then and raises its six alarms at once. The trip lasts 45
   seconds and the fan rests 30 seconds before the next one.
2. The pipeline waits 3 seconds and notifies the roster `ControlRoom` through
   the notification profile `ControlRoom`, so one trip is one message.
3. **Take the control room down** writes an end time to
   `Notify/ControlRoomDownUntil`: for three minutes that channel answers 503.
   The module tries three times, then falls back to the profile `OnCall`.
4. **Acknowledge as the shift lead** presents the one-time token of a delivered
   message to the module, which acknowledges the alarms in Ignition's alarm
   manager in the name of the notified user.

Both profiles are webhooks received by the gateway itself: the WebDev resource
`api/notify` of the project, which accepts loopback requests only and stores
every attempt with its answer in `oat_demo.notification` (migration 000009, the
newest 400). The acknowledgement token stays in that table; the page
acknowledges through `application.notify`, so a browser never sees a token.
The trip and the outage are shared by every visitor, as the plant is.

Three things here cannot be generated:

- The pipeline is a binary resource
  (`com.inductiveautomation.alarm-notification/alarm-pipelines/Mill/data.bin`)
  that only the Designer writes. It holds one Notification block: profile
  `ControlRoom`, roster `ControlRoom`, consolidation on with a delay of 3 and
  a frequency of 5 seconds. To change it, open the project in the Designer,
  edit the pipeline, save, and commit `data.bin` and its `resource.json`; a
  Designer save also rewrites the generated `page-config`, so run
  `tools/demo/build_views.py` afterwards.
- The module only delivers to a user who has a contact of the channel's type.
  That user is `shift.lead` in the user source `oncall`, which exists for this
  alone: it has no password and no role, and the identity provider signs
  people in from `default` only. It ships with the configuration; the
  gateway's own users in `default` still never do.
- The module is commercial. Without a licence it delivers during Ignition's
  two-hour trial and then stops, and the page shows alarms that reach nobody.

### Observability

The Mustry Observability module (`com.mustrysolutions.observability`) serves
the gateway's health as Prometheus metrics on port 9464 of the gateway: CPU,
memory, threads, uptime, Perspective sessions, alarms and more, with no
project code. Its settings are the gateway resource
`com.mustrysolutions.observability/settings`: metrics only, nothing is pushed
anywhere. The Observability page (`/integrations/observability`) shows them
next to the plant's own numbers:

1. A number of the plant is one line where the event already happens,
   `application.telemetry.count(...)` or `gauge(...)`: notification attempts
   by channel and answer (`application.notify`), links cut
   (`application.links`), throughput and producing state per line, orders and
   batch outputs (`application.demo`). `application.telemetry` calls the
   module's `system.observability.incCounter` and `setGauge` behind a guard,
   and only for the names and label keys in its `METRICS`, so a visitor cannot
   make a series grow.
2. Prometheus (`services/observability/prometheus/`) scrapes `ignition:9464`
   every 10 seconds, keeps three days or 200 MB, and evaluates the module's
   rule pack and one rule of the plant, `OatmakersNotificationAttemptsFailing`.
3. Grafana (`services/observability/grafana/`) shows the module's gateway and
   fleet dashboards and an Oatmakers plant dashboard, all provisioned
   read-only. Visitors are anonymous Viewers; nobody can sign in.
4. The page reads its numbers from the module's endpoint itself, through a
   gateway script that asks at most once in four seconds for all visitors, so
   they are there when Grafana is not. It shows the plant dashboard in a
   frame while Grafana answers, and a short note when it does not.

The page adds no way to break anything and no load. Its buttons are the kiln
fan trip and the control room outage of the Notifications page: the six
alarms, the failed attempts and the alert rule show up on the page and on the
dashboard within half a minute, and the rule is quiet again two minutes after
the last failed attempt. A link cut on another module's page is counted too.

Locally Grafana is on its own port (`GRAFANA_PORT`, default 3000, at
`/grafana/`) and the gateway learns it from `OATMAKERS_GRAFANA_PORT`. On
production the edge proxy serves it on the demo's own address under
`/grafana/`; `services/observability/README.md` has the route and the
hardening.

Two things to know:

- Counters start again at zero when the gateway restarts. The dashboards say
  "since the gateway started" for that reason.
- The module is commercial. Without a licence it exports during Ignition's
  two-hour trial and then stops; the page then says the module is not
  exporting and Grafana's panels go flat.

### NATS

The Mustry NATS module (`com.mustrysolutions.nats`, 1.0.0-rc.1, a prerelease)
connects the gateway to the `nats` service, one nats-server with JetStream.
The NATS page (`/integrations/nats`) shows its store and forward: the broker
cannot be reached and no reading is lost.

1. The gateway timer `PlantMessages` calls `application.messaging.tick()` every
   second. Every two seconds it publishes the reading of one production line
   (state, throughput, temperature, read from `[default]OatmakersDemo`) to the
   stream `OATMILL` with `system.nats.jetStreamPublish(..., storeAndForward=True)`
   on connection `Nats`. A reading carries a number, kept in
   `[default]OatMill/Nats/Published`, and the message id `reading-<number>`.
2. Connection `Nats` (`ignition/service-connector/Nats`) reaches the broker
   through `toxiproxy:4222`, the link `nats` of `application.links`, and has
   Store and Forward on, with a queue of at most 16 MB.
3. **Cut the link to the broker** takes that link down for 117 seconds. The
   module answers each publish with `queued` and writes the reading to its
   queue on the gateway's disk
   (`data/var/com.mustrysolutions.nats/store-and-forward/Nats/`). When the link
   is back it sends the queue, oldest first. **Bring the link back** ends the
   outage early.
4. Connection `NatsMonitor` goes straight to `nats:4222`. The page reads the
   stream with it, also while the link is cut: the newest readings, and for
   each the time between publishing and storing.

Missing is counted, not claimed. From the number of the oldest reading the
stream holds up to the last number published, every number has to be in the
stream or in the queue: `missing = published - oldest + 1 - readings in the
stream - readings waiting`. The three terms come from three places: the
gateway's counter, the broker, and the module's queue. The queue is read before
and after the stream, and a count taken while the queue is being sent is not
used, because a reading can then be in both. `tests/demo/test_nats.py` drops a
reading from the queue and sees it counted.

Order is read back, not claimed either. The gateway notes the first and the
last number it queued during an outage. Once the queue is empty again it reads
the stream backwards from its newest message (at most 400 messages, about 60
for one outage) and says how many of those numbers it found, whether they are
in the stream in the order they were published, and the longest wait.

The page also shows the module's Key-Value tags. The service connector `NatsKV`
(type `nats-kv-tags`) makes the bucket `oatmill` the tag provider `[NatsKV]`,
read-only. The gateway writes the state and the throughput of each line to the
bucket through `NatsMonitor`; the tags read it through the link, so they keep
their last value with quality `Bad_NotConnected` while it is cut. Writes to the
bucket are not queued: a value that could not be written is written on the
line's next turn.

What to know:

- The module has no function that makes a stream. `application.messaging` asks
  the JetStream API (`$JS.API.STREAM.CREATE.OATMILL`) through
  `system.nats.request` when the stream is missing, and makes the bucket with
  `system.nats.kvCreateBucket`. Both change nothing when they exist. The stream
  keeps 1,000 readings, at most a day old and 2 MB; the server stores at most
  64 MB.
- After an outage the module tries the broker again 1, 2, 4, 8 and 16 seconds
  after the attempt before, then every 30 seconds. The 117 seconds end just
  before the attempt of the second minute, so the queue is sent a few seconds
  after the link is back. After **Bring the link back** it can take up to 30
  seconds, and the page says so.
- The broker has no login. It has no host port and only the gateway reaches it.
- The tag provider `NatsKV` and its tag groups are written by the module when
  the connector starts. They are committed, because a deploy replaces the
  gateway's configuration with the repository's.
- The queue is on the gateway's disk, not in a gateway backup. The module's own
  page, Platform > System > NATS Store & Forward, lists it.
- The module is commercial. Without a licence it runs during Ignition's
  two-hour trial. After that, by its manual, a publish is refused and nothing
  is queued; the page then says that the module did not answer.

### Secrets

The Mustry Secrets module (`com.mustrysolutions.secrets`) adds secret provider
types to Ignition, among them HashiCorp Vault. A database connection, a device
or a script names such a provider and a secret, as it does for the built-in
providers. The Secrets page (`/integrations/secrets`) shows what the module
adds to that: a secret store that goes away, and a gateway that keeps working.

The service `vault` holds one made-up secret, `secret/demo/erp-api-key`: the
API key of a fictional ERP. It holds nothing of the demo itself; the database
password stays in the file provider `environment`. Two providers of the
module's Vault type read that key through the link `vault`
(`toxiproxy:8200`):

| Provider | Cache | When Vault does not answer | Rotation check |
|---|---|---|---|
| `VaultCached` | 30 seconds in memory, and an encrypted last-known-good copy on the gateway's disk | serves the last-known-good copy | asks Vault for the version number every 10 seconds |
| `VaultUncached` | none | fails (`STRICT`) | none |

`VaultUncached` is the same module with its cache switched off. It stands for
an integration that has none, and the page says so.

Something has to need the key for an outage to matter. The gateway timer
`SecretsProbe` (`application.vault.probe`) asks both providers for the key and
signs in to a stand-in ERP with it: `oat_demo.erp_sign_in` (migration 000012),
which only knows the SHA-256 of the keys it accepts. It runs every 5 seconds
while a Secrets page is open and once a minute otherwise.

1. **Cut the link to Vault** calls `application.links.cut('vault')`: two
   minutes without Vault. `VaultCached` keeps resolving the key, first from
   memory and then from its last-known-good copy, and the sign-in keeps
   working. `VaultUncached` fails at once. The page counts both.
2. **Restore the link** ends the outage early. The next read of either
   provider goes to Vault again.
3. **Rotate the key** writes a new random key to Vault and gives the ERP its
   hash: at most once in 30 seconds, and not while the link is down, because
   the gateway has no other way to Vault. `VaultUncached` reads the new
   version at once; `VaultCached` learns it from its rotation check. The ERP
   accepts the previous key for one more minute, as a rotation overlaps the
   two in practice.

Where a value came from, how old that copy is and which rotations were
noticed is not measured by the page: it is the module's own audit trail. Both
providers name the audit profile `Secrets`, which writes to
`oat_demo.secret_audit` (the newest 600 records). The module never records a
value, and the page never gets one: `application.vault` passes on the first
eight characters of the key's hash and nothing else.

What a visitor can reach is three fixed buttons; nothing is typed. The
gateway holds two Vault tokens, both files read by the provider `environment`:

| File in `/run/secrets/` | Who uses it | What Vault lets it do |
|---|---|---|
| `VAULT_READ_TOKEN` | the two providers | read `secret/demo/*` and its version numbers |
| `VAULT_ROTATE_TOKEN` | the rotate button | write `secret/demo/erp-api-key`; it cannot read it |

Vault runs in memory. Its start script (`ops/vault/start.sh`) initialises a
new Vault at every start, enables one KV v2 engine, writes those two policies,
creates the two tokens from the files and then revokes the root token: after
that nothing holds more rights on this Vault than the two tokens. A restart
forgets the key and its versions. The gateway notices that Vault and the ERP
no longer agree and writes a new key within a minute; until then both
providers fail, because the module never serves a copy of a secret that Vault
says does not exist. The service has no host port and sits on a network of its
own that only the proxy shares, so the gateway has no way to it but
`toxiproxy:8200`.

Three things to know:

- The module is commercial. Without a licence it reads from Vault during
  Ignition's two-hour trial; after that it serves cached values for 72 hours
  and then nothing, and the page shows two failing providers.
- The Vault provider has the cache built in. The module also has a provider
  type *Cached Provider*, which wraps another provider of the gateway; it is
  meant for providers without a cache of their own (the built-in Remote
  provider), and the module warns when it wraps its own Vault type, so the
  scene does not use it.
- A database connection resolves its password when it starts and then keeps
  its sessions, so an outage of the secret store shows first on what resolves
  again: a script, a reconnect, a gateway that restarts. That is why the scene
  uses a script that signs in every few seconds.

### AMQP order queue

The Mustry AMQP module (`com.mustrysolutions.amqp`) connects the gateway to
RabbitMQ (service `rabbitmq`). The page `/integrations/amqp` shows what it is
for: the ERP and the plant talk through a durable queue, and an Ignition Event
Stream consumes that queue with acknowledgements. While the plant is offline
the orders wait on the broker; when it is back, each one is processed once.

1. The gateway has two AMQP connections (service connectors). `ERP` goes
   straight to `rabbitmq:5672` and stands in for the ERP: it publishes the
   orders and reads the queue depth. `Plant` goes through
   `toxiproxy:5672`, the link `amqp` a visitor may cut.
2. **Send an order from the ERP** publishes one generated order (the next
   number, a product of the plant, whole pallets) to the exchange
   `oatmakers.erp`, mandatory and with a publisher confirm. The broker routes
   it to the durable queue `oatmakers.plant.orders`. One order every 2
   seconds from the page; nothing is sent while 25 orders wait. The ERP also
   sends one by itself every 20 seconds, up to 8 waiting.
3. The Event Stream `ErpOrders` of the project has the module's AMQP consumer
   as its source on the connection `Plant`: prefetch 8, one order at a time,
   acknowledged after the stream handled it, put back on failure (at most 3
   times). Its script handler calls `application.erp.receive`, which stores
   the order.
4. **Take the plant offline** cuts the link for two minutes. The orders wait
   on the broker. When the link is back, the module reconnects by itself
   and the stream takes the waiting orders in order. The module waits 1.5
   times longer after each failed try, so after a two-minute outage it can
   take up to a minute to notice that the link is back.

The page compares what the ERP sent (`oat_demo.erp_order_sent`) with what the
plant took from the queue (`oat_demo.plant_order`), order by order (migration
000011, the newest 100 of each). The order number is the key: an order the
broker delivers a second time, after a reconnect, is counted and kept once.
The page says how many orders wait, how many arrived twice, and whether one
arrived after a later one or went missing; it works this out from the two
lists. The outage is shared by every visitor, as the plant is.

The broker has one user, `oatmakers`. Its password is the file
`RABBITMQ_PASSWORD`, which RabbitMQ reads at its first start and both
connections reference through the `environment` secret provider. RabbitMQ
runs in 256 MB, blocks publishers above 180 MB, has no management plugin, no
host port, and caps every queue at 200 messages.

Nothing here is generated, and two things are easy to get wrong:

- The Event Stream is plain JSON
  (`com.inductiveautomation.eventstream/event-streams/ErpOrders/config.json`),
  written by hand; the Designer shows it with the module's source editor.
  Write each connection setting out in full in `service-connector/*/config.json`: a setting left out of the
  file is read as off or zero, not as the default the form shows. With
  Automatic Recovery off, a dropped connection never comes back
  (ignition-amqp-module issue #10).
- The module is commercial. Without a licence it runs during Ignition's
  two-hour trial and then closes its connections. The orders then stay on
  the broker, and the page shows the broker as not answering.

### Links a visitor may cut

The scenes of the other commercial modules (one page each under Integrations,
registered in `tools/demo/build_module_pages.py`) reach their broker or secret
store through the `toxiproxy` service, never directly. `application.links`
holds the links: for each one a proxy (created by the gateway when it is
missing) and a tag `[default]OatMill/Links/<Name>DownUntil` with the time its
outage ends. A page cuts a link by name for two minutes; the `DemoContinuity`
timer makes every proxy match its tag each second, so an outage ends by itself
and survives a restart of the proxy. The proxy's admin API has no login, so the
service has no host port and only that script calls it.

The `DemoContinuity` gateway timer writes the simulation into the process
members every second. It finds the instances by browsing `[default]OatMill`,
reads which model signal each carries from its `Signal` parameter, and respects
the written `Mode`, Manual commands and `PositionSP`. The line areas take throughput,
temperature, moisture, steam pressure and power from the recorded line
telemetry and follow the line state: a stopped line stops its drives and closes
its valves (in Auto). A plain tag property does not substitute UDT parameters,
so `engUnit` and `documentation` are bound to them explicitly.

The charted member of every instance (`PV`, `Current`, `Position`, `Level`: 131
tags) keeps its history in the TimescaleDB historian `Timescale`, at most one
sample every 10 seconds and one every 5 minutes while the value stands still.
The PowerChart Ultra configuration `timescale` lists `[default]OatMill` as a
browse root, so the tags can be found on the Trends pages. A gateway that runs
these tags for the first time stores the 24 hours before from the same model,
once, so that a trend does not start empty; it remembers a finished run in
`data/oatmakers-local/scada-history.json`. The historian `Timescale` deletes
what is older than 92 days (raw data, rollups and annotations), which bounds
this history and the line signals' alike.

`tools/demo/build_scada.py` generates the drawings, templates and faceplates
and, through `tools/demo/build_tags.py`, the UDT definitions and instances.
Change them, run `build_views.py` and commit the result. Initial alarm limits
are instance values of the `LowLimit` and `HighLimit` members; a gateway only
applies a changed initial value when it creates the tag.

Performance initializes its picker outputs and embedded range parameters before
bindings evaluate. Null or pending ranges return a valid empty chart. Error
overlays remain enabled. `tests/demo/test_view_startup.py` verifies startup states
and the transition to a valid history query.

## Recording completed-batch output

The Batch output page lists completed batches with recorded production history.
Product, line and completion time come from the selected batch. The operator
enters actual output in kg and a bag count; bulk output uses zero bags.

Migration 000006 stores these records in `oat_demo.batch_output`, separately from
planned orders and simulated telemetry. Database validation rejects unfinished
or unknown batches and invalid quantities. A batch can be recorded once;
retried submissions return the existing record instead of duplicating it.
The continuity timer prunes output records using the existing 90-day or
three-calendar-month retention window. Existing order records are preserved.
