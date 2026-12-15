"""Checks of the Observability scene without a gateway, Prometheus or Grafana.

application.telemetry is Jython. It runs here with stand-ins for the Ignition `system`
library: the module's scripting functions, a clock, and an HTTP client that answers for the
module's endpoint, Prometheus and Grafana. The last checks read the stack's files: what the
dashboards and the alert rule ask for must be what the scripts write, and Grafana must stay
a read-only window.
"""
import configparser
import json
import re
import sys
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'projects/oatmakers/ignition/script-python/application'
SOURCE = SCRIPTS / 'telemetry/code.py'
STACK = ROOT / 'services/observability'

PAGE = '''# HELP ignition_gateway_uptime_seconds Gateway uptime
# TYPE ignition_gateway_uptime_seconds gauge
ignition_gateway_uptime_seconds{otel_scope_name="com.mustrysolutions.observability"} 7500.0
ignition_gateway_cpu_utilization_ratio{otel_scope_name="x"} 0.074
ignition_gateway_memory_heap_used_bytes{otel_scope_name="x"} 5.24288E8
ignition_gateway_memory_heap_max_bytes{otel_scope_name="x"} 1.073741824E9
ignition_gateway_threads_count{otel_scope_name="x"} 181.0
ignition_perspective_sessions{otel_scope_name="x"} 2.0
ignition_alarms_events{otel_scope_name="x",priority="critical",state="active_unacked"} 1.0
ignition_alarms_events{otel_scope_name="x",priority="high",state="active_acked"} 3.0
ignition_alarms_events{otel_scope_name="x",priority="low",state="clear_acked"} 14.0
ignition_alarms_events{otel_scope_name="x",priority="low",state="clear_unacked"} 0.0
ignition_alarms_activations_total{otel_scope_name="x",priority="critical"} 2.0
ignition_alarms_activations_total{otel_scope_name="x",priority="high"} 6.0
ignition_custom_oatmakers_notification_attempts_total{answer="200",channel="control-room",otel_scope_name="x"} 4.0
ignition_custom_oatmakers_notification_attempts_total{answer="503",channel="control-room",otel_scope_name="x"} 3.0
ignition_custom_oatmakers_notification_attempts_total{answer="200",channel="on-call",otel_scope_name="x"} 1.0
ignition_custom_oatmakers_line_producing{line="1",otel_scope_name="x"} 1.0
ignition_custom_oatmakers_line_producing{line="2",otel_scope_name="x"} 0.0
ignition_custom_oatmakers_line_producing{line="3",otel_scope_name="x"} 1.0
ignition_custom_oatmakers_line_throughput_kg_per_hour{line="1",otel_scope_name="x"} 1515.0
ignition_custom_oatmakers_line_throughput_kg_per_hour{line="3",otel_scope_name="x"} 1260.4
target_info{host_name="gw",service_name="ignition-gateway"} 1
'''

clock = {'now': 1_000_000}
env = {}
sent = []       # what reached system.observability
calls = []      # the URLs the gateway asked
world = {'module': True, 'prometheus': 'firing', 'grafana': True, 'scripting': True}


def http_get(url, params=None):
    calls.append(url)
    if url.startswith('http://localhost:9464'):
        if not world['module']:
            raise IOError('connection refused')
        return SimpleNamespace(good=True, statusCode=200, text=PAGE)
    if url.startswith('http://prometheus:9090'):
        if world['prometheus'] is None:
            raise IOError('no route to host')
        assert params == {'type': 'alert', 'rule_name[]': 'OatmakersNotificationAttemptsFailing'}, params
        rule = {'name': 'OatmakersNotificationAttemptsFailing', 'state': world['prometheus']}
        return SimpleNamespace(good=True, statusCode=200, json={'data': {'groups': [{'rules': [rule]}]}})
    if url.startswith('http://grafana:3000/grafana/api/health'):
        return SimpleNamespace(good=world['grafana'], statusCode=200 if world['grafana'] else 502, json={'database': 'ok'})
    raise AssertionError('the gateway asked something it should not: ' + url)


class Observability(object):
    def __getattr__(self, name):
        if not world['scripting'] or name not in ('incCounter', 'setGauge'):
            raise AttributeError(name)
        return lambda *args: sent.append((name,) + args)


class Lock(object):
    def lock(self): pass
    def unlock(self): pass


system = SimpleNamespace(
    util=SimpleNamespace(getLogger=lambda name: SimpleNamespace(debug=lambda *a: None, warn=lambda *a: None)),
    date=SimpleNamespace(now=lambda: clock['now'], toMillis=lambda value: value),
    net=SimpleNamespace(httpClient=lambda timeout: SimpleNamespace(get=http_get)),
    observability=Observability())
application = SimpleNamespace(notify=SimpleNamespace(status=lambda: {
    'tripped': False, 'canTrip': True, 'down': False, 'tripText': u'Running.', 'channelText': u'Answering.'}))

java = types.ModuleType('java')
java.lang = types.ModuleType('java.lang'); java.lang.Exception = Exception
java.lang.System = SimpleNamespace(getenv=lambda name: env.get(name))
java.util = types.ModuleType('java.util'); java.util.concurrent = types.ModuleType('java.util.concurrent')
java.util.concurrent.locks = types.ModuleType('java.util.concurrent.locks'); java.util.concurrent.locks.ReentrantLock = Lock
sys.modules.update({'java': java, 'java.lang': java.lang, 'java.util': java.util, 'java.util.concurrent': java.util.concurrent,
                    'java.util.concurrent.locks': java.util.concurrent.locks})
telemetry = types.ModuleType('telemetry')
telemetry.__dict__.update(system=system, application=application, long=int, unicode=str)
exec(compile(SOURCE.read_text(), str(SOURCE), 'exec'), telemetry.__dict__)


def check(ok, message):
    if not ok:
        raise AssertionError(message)
    print('ok', message)


def later(seconds):
    clock['now'] += seconds * 1000


# ---- writing a number ---------------------------------------------------------
telemetry.count('notification.attempts', {'channel': 'control-room', 'answer': 503, 'summary': 'six alarms'})
check(sent == [('incCounter', 'oatmakers.notification.attempts', 1, {'channel': 'control-room', 'answer': '503'})],
      'a counter is written with its prefix and only the labels it is registered with, as text')
telemetry.gauge('line.producing', True, {'line': 2})
check(sent[-1] == ('setGauge', 'oatmakers.line.producing', 1.0, {'line': '2'}), 'a gauge is written as a number')
telemetry.count('visitor.' + 'x' * 30, {'who': 'anyone'}); telemetry.gauge('batch.20261212', 1)
check(len(sent) == 2, 'a name that is not registered is not exported, so a metric cannot be made up at run time')
world['scripting'] = False
telemetry.count('links.cut', {'link': 'broker'}); telemetry.gauge('line.producing', 1, {'line': 1})
check(len(sent) == 2, 'on a gateway without the module, writing a number does nothing and does not raise')
world['scripting'] = True

# ---- reading the module's endpoint ---------------------------------------------
series, samples = telemetry.parse(PAGE)
check(series == 21 and samples['ignition_gateway_uptime_seconds'] == [({'otel_scope_name': 'com.mustrysolutions.observability'}, 7500.0)]
      and samples['ignition_gateway_memory_heap_max_bytes'][0][1] == 1073741824.0, 'the Prometheus text page is read: comments skipped, labels and values kept')

state = telemetry.state()
check((state['cpu'], state['heap'], state['uptime'], state['sessions'], state['series']) == ('7.4 %', '500 of 1,024 MB', '2 h 05 min', '2', '21'),
      'the gateway numbers come from the endpoint')
check((state['alarms'], state['raised']) == ('4, 1 not acknowledged', '8'), 'active alarms and alarms raised are counted from the module\'s own series')
check((state['answered'], state['unanswered'], state['producing'], state['throughput'], state['linksCut']) == ('5', '3', '2 of 3', '2,775 kg/h', '0'),
      'the plant numbers come from the series the scripts write')
rows = state['rows']
check(all(r['metric'].startswith(('ignition_custom_oatmakers_', 'ignition_alarms_')) for r in rows) and len(rows) == 13
      and not any('clear_unacked' in r['labels'] for r in rows) and 'otel_scope_name' not in str(rows),
      'the grid lists the plant series and the alarm series that are not zero')
check({r['source'] for r in rows} == {'The module, no code', 'One line in application.notify', 'One line in application.demo'}, 'each row says where it comes from')
check(state['tripText'] == 'Running.' and state['canTrip'] is True, 'the trip and the channel of the Notifications page are part of the state')
check(state['ruleText'] == 'Firing.' and state['grafanaUp'] is True and state['grafanaText'] == '', 'the rule state is read from Prometheus, and Grafana answers')

# ---- at most one question in a few seconds, whoever looks ----------------------
before = len(calls)
for _ in range(50):
    telemetry.state()
check(len(calls) == before, 'fifty visitors in the same second cost no extra request')
later(4)
telemetry.state()
check(calls[before:] == ['http://localhost:9464/metrics'], 'after four seconds the endpoint is read once more, Prometheus and Grafana not yet')

# ---- where the browser finds Grafana -------------------------------------------
check(state['embedUrl'].startswith('/grafana/d/oatmakers-plant/') and 'kiosk' in state['embedUrl'] and state['gatewayUrl'] == '/grafana/d/mustry-obs-spike/ignition-gateway-overview',
      'without a port from compose, Grafana is on the demo\'s own address under /grafana/ (production)')
env['OATMAKERS_GRAFANA_PORT'] = '3588'
check(telemetry.state()['plantUrl'] == 'http://localhost:3588/grafana/d/oatmakers-plant/oatmakers-plant', 'a local stack names the port Grafana is published on')
env['OATMAKERS_GRAFANA_PORT'] = 'evil.example/'
check(telemetry.state()['plantUrl'].startswith('/grafana/'), 'anything but a port number is ignored')
env.clear()

# ---- when something does not answer ---------------------------------------------
world.update(grafana=False, prometheus=None)
later(11)
state = telemetry.state()
check(state['grafanaUp'] is False and state['embedUrl'] == '' and 'does not answer' in state['grafanaText'] and state['cpu'] == '7.4 %',
      'without Grafana the frame is not shown, a note says why, and the numbers are still there')
check(state['ruleText'].startswith('Not known'), 'without Prometheus the rule state is not known, and nothing fails')
before = len(calls)
later(2); telemetry.state()
check(len(calls) == before, 'a service that is down is not asked again at once')
world['module'] = False
later(11)
state = telemetry.state()
check(state['exporting'] is False and state['cpu'] == 'n/a' and state['rows'] == [] and 'Not exporting' in state['moduleText'] and state['tripText'] == 'Running.',
      'without the module\'s endpoint the page says so and keeps the trip buttons')
world.update(module=True, grafana=True, prometheus='inactive')
later(11)
check(telemetry.state()['ruleText'] == 'Quiet.' and telemetry.state()['exporting'], 'everything comes back by itself')

# ---- the scripts, the dashboards and the rule agree ------------------------------
written = {}
for script in SCRIPTS.glob('*/code.py'):
    for kind, name in re.findall(r"application\.telemetry\.(count|gauge)\('([^']+)'", script.read_text()):
        written[name] = kind
check(set(written) == set(telemetry.METRICS), 'every registered name is written by a script, and every name a script writes is registered')
exported = {'ignition_custom_oatmakers_' + name.replace('.', '_') + ('_total' if kind == 'count' else '') for name, kind in written.items()}
asked = set()
for file in [STACK / 'grafana/dashboards/oatmakers-plant.json', STACK / 'prometheus/rules/oatmakers.yml']:
    asked |= set(re.findall(r'ignition_custom_oatmakers_\w+', file.read_text()))
check(asked and asked <= exported, 'the plant dashboard and the alert rule only ask for series the scripts write')
check(telemetry.RULE in (STACK / 'prometheus/rules/oatmakers.yml').read_text()
      and telemetry.RULE in (STACK / 'grafana/dashboards/oatmakers-plant.json').read_text(), 'the page, the dashboard and Prometheus name the same alert rule')
uids = {json.loads(f.read_text())['uid'] for f in (STACK / 'grafana/dashboards').glob('*.json')}
check(uids == {'oatmakers-plant', 'mustry-obs-spike', 'mustry-obs-fleet'} and telemetry.PLANT_DASHBOARD.split('/')[2] in uids and telemetry.GATEWAY_DASHBOARD.split('/')[2] in uids,
      'the page links to dashboards that are provisioned')
check('loki' not in ''.join(f.read_text() for f in (STACK / 'grafana/dashboards').glob('*.json')).lower(), 'no provisioned dashboard needs Loki')

# ---- Grafana stays a read-only window, Prometheus stays inside --------------------
ini = configparser.ConfigParser(interpolation=None)
ini.read(STACK / 'grafana/grafana.ini')
wanted = {('auth.anonymous', 'enabled'): 'true', ('auth.anonymous', 'org_role'): 'Viewer', ('auth', 'disable_login'): 'true',
          ('auth', 'disable_login_form'): 'true', ('auth.basic', 'enabled'): 'false', ('users', 'allow_sign_up'): 'false',
          ('users', 'allow_org_create'): 'false', ('users', 'viewers_can_edit'): 'false', ('explore', 'enabled'): 'false',
          ('snapshots', 'enabled'): 'false', ('snapshots', 'external_enabled'): 'false', ('public_dashboards', 'enabled'): 'false',
          ('metrics', 'enabled'): 'false', ('unified_alerting', 'enabled'): 'false', ('plugins', 'plugin_admin_enabled'): 'false',
          ('server', 'serve_from_sub_path'): 'true', ('security', 'content_security_policy'): 'true',
          ('security', 'admin_password'): '$__file{/run/secrets/GRAFANA_ADMIN_PASSWORD}', ('analytics', 'reporting_enabled'): 'false'}
wrong = {key: ini.get(*key, fallback=None) for key, value in wanted.items() if ini.get(*key, fallback=None) != value}
check(not wrong, 'grafana.ini: anonymous Viewer only, no login of any kind, no Explore, no snapshots, nothing public but the dashboards %s' % (wrong or ''))
check('frame-ancestors $__env{GRAFANA_FRAME_ANCESTORS}' in ini.get('security', 'content_security_policy_template'), 'only the demo may show Grafana in a frame')
provider = (STACK / 'grafana/provisioning/dashboards/dashboards.yaml').read_text()
check('allowUiUpdates: false' in provider and 'disableDeletion: true' in provider and 'editable: false' in (STACK / 'grafana/provisioning/datasources/prometheus.yaml').read_text(),
      'dashboards and the data source cannot be changed in the browser')

compose = (ROOT / 'docker-compose.yaml').read_text()


def service(name):
    return re.search(r'\n  %s:\n(.*?)(?=\n  [a-z-]+:\n|\n  # ----|\nnetworks:)' % name, compose, re.S).group(1)


check('ports:' not in service('prometheus') and 'web.enable-admin-api' not in compose and 'web.enable-lifecycle' not in compose,
      'Prometheus has no host port and no admin or lifecycle API')
check(all(flag in service('prometheus') for flag in ('--storage.tsdb.retention.time=3d', '--storage.tsdb.retention.size=200MB', '--query.timeout=10s', '--query.max-samples=')),
      'Prometheus keeps three days or 200 MB and refuses a heavy query')
check(all(re.search(r'limits:\s+memory: \d+M', service(name)) for name in ('prometheus', 'grafana')), 'both services have a memory limit')
check('${GRAFANA_PORT:-3000}:3000' in service('grafana') and 'GF_SECURITY_ADMIN_PASSWORD' not in compose, 'Grafana\'s host port is configurable and no password is in the compose file')
settings = json.loads((ROOT / 'services/config/resources/core/com.mustrysolutions.observability/settings/config.json').read_text())
check(settings['prometheusEnabled'] and settings['prometheusPort'] == 9464 and not settings['otlpEnabled'] and not settings['exportLogs']
      and not settings['exportModuleInventory'], 'the module serves metrics for Prometheus and pushes nothing anywhere')
print('telemetry: all checks passed')
