"""Observability: the plant's own numbers next to the gateway's, and what the Observability page shows.

The Mustry Observability module serves the gateway's health as Prometheus metrics on port
9464, with no project code. A plant number is one line where the event already happens:

	application.telemetry.count('notification.attempts', {'channel': channel, 'answer': status})

count() and gauge() are the module's system.observability.incCounter and setGauge behind a
guard, because the scripts of the plant must keep running on a gateway without the module.
The names and their labels are fixed in METRICS. Anything else is not exported, so a metric
cannot grow with what a visitor does.

state() is what the page shows. The numbers come from the module's own endpoint, so they
are there without Prometheus and Grafana; the page only asks those two whether they answer.
Every answer is kept for a few seconds and shared by all visitors: however many people look
at the page, the gateway asks at most once in that time.
"""
import re
from java.lang import Exception as JavaException
from java.lang import System
from java.util.concurrent.locks import ReentrantLock

PREFIX = 'oatmakers.'
# name: the label keys it may carry. The values come from fixed sets where the metric is written.
METRICS = {
	'notification.attempts': ('channel', 'answer'),
	'links.cut': ('link',),
	'line.throughput.kg.per.hour': ('line',),
	'line.producing': ('line',),
	'orders.created': ('product',),
	'batch.outputs.recorded': (),
}

ENDPOINT = 'http://localhost:9464/metrics'
PROMETHEUS = 'http://prometheus:9090'
GRAFANA = 'http://grafana:3000/grafana'
RULE = 'OatmakersNotificationAttemptsFailing'
PLANT_DASHBOARD = '/d/oatmakers-plant/oatmakers-plant'
GATEWAY_DASHBOARD = '/d/mustry-obs-spike/ignition-gateway-overview'
CUSTOM = 'ignition_custom_oatmakers_'
ATTEMPTS = CUSTOM + 'notification_attempts_total'
WRITTEN_BY = [('notification', u'application.notify'), ('links', u'application.links'), ('', u'application.demo')]
LOG = system.util.getLogger('Oatmakers.Telemetry')
_SAMPLE = re.compile(r'^([A-Za-z_:][\w:]*)(?:\{(.*)\})?\s+(\S+)')
_LABEL = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')
_cache = {}
_lock = ReentrantLock()


def _labels(name, labels):
	return dict((key, unicode(labels[key])[:40]) for key in METRICS[name] if labels and labels.get(key) is not None)


def count(name, labels=None, amount=1):
	"""Add to a counter of the plant. Never raises."""
	try:
		if name in METRICS:
			system.observability.incCounter(PREFIX + name, amount, _labels(name, labels))
	except (Exception, JavaException):
		pass


def gauge(name, value, labels=None):
	"""Set a current value of the plant. Never raises."""
	try:
		if name in METRICS:
			system.observability.setGauge(PREFIX + name, float(value), _labels(name, labels))
	except (Exception, JavaException):
		pass


def _now():
	return system.date.toMillis(system.date.now())


def _kept(key, seconds, read):
	"""read(), at most once in `seconds` for all visitors together. A failure is kept as None, for as long."""
	_lock.lock()
	try:
		now = _now()
		kept = _cache.get(key)
		if kept and now - kept[0] < seconds * 1000:
			return kept[1]
		try:
			value = read()
		except (Exception, JavaException) as exc:
			LOG.debug('{0} did not answer: {1}'.format(key, exc))
			value = None
		_cache[key] = (now, value)
		return value
	finally:
		_lock.unlock()


def _get(url, params=None):
	response = system.net.httpClient(timeout=1500).get(url, params=params or {})
	if not response.good:
		raise ValueError('HTTP %s' % response.statusCode)
	return response


def parse(text):
	"""The samples of a Prometheus text page: (how many there are, {metric name: [(labels, value)]})."""
	series, samples = 0, {}
	for line in text.splitlines():
		if not line or line[0] == '#':
			continue
		found = _SAMPLE.match(line)
		if not found:
			continue
		series += 1
		name, labels, value = found.groups()
		try:
			samples.setdefault(name, []).append((dict(_LABEL.findall(labels or '')), float(value)))
		except ValueError:
			pass
	return series, samples


def _scrape():
	return parse(_get(ENDPOINT).text)


def _rule():
	"""The state of the alert rule in Prometheus: inactive, pending or firing."""
	groups = _get(PROMETHEUS + '/api/v1/rules', {'type': 'alert', 'rule_name[]': RULE}).json['data']['groups']
	return [rule['state'] for group in groups for rule in group['rules'] if rule['name'] == RULE][0]


def _grafanaUp():
	return _get(GRAFANA + '/api/health').json['database'] == 'ok'


def _browserBase():
	"""Where a browser finds Grafana. On production the edge proxy serves it on the demo's own
	address under /grafana/. A local stack publishes it on its own port, which compose tells the gateway."""
	port = System.getenv('OATMAKERS_GRAFANA_PORT') or ''
	return ('http://localhost:%d/grafana' % int(port)) if port.isdigit() else '/grafana'


def _total(samples, name, keep=None):
	return sum(value for labels, value in samples.get(name, []) if keep is None or keep(labels))


def _whole(value):
	text = '%d' % round(value)
	return re.sub(r'(?<=\d)(?=(\d{3})+$)', ',', text)


def _duration(seconds):
	minutes = int(seconds) // 60
	if minutes < 60:
		return u'%d min' % minutes
	if minutes < 48 * 60:
		return u'%d h %02d min' % (minutes // 60, minutes % 60)
	return u'%d days' % (minutes // 1440)


def _rows(samples):
	"""The plant's own series and the alarm series of the module, as the endpoint serves them."""
	rows = []
	for name in sorted(samples):
		custom = name.startswith(CUSTOM)
		if not custom and name not in ('ignition_alarms_events', 'ignition_alarms_activations_total'):
			continue
		source = u'The module, no code'
		if custom:
			source = u'One line in ' + [script for start, script in WRITTEN_BY if name[len(CUSTOM):].startswith(start)][0]
		for labels, value in sorted(samples[name], key=lambda sample: sorted(sample[0].items())):
			if not custom and value == 0:
				continue
			shown = u', '.join(u'%s="%s"' % item for item in sorted(labels.items()) if item[0] != 'otel_scope_name')
			rows.append({'id': name + '{' + shown + '}', 'metric': name, 'labels': shown, 'value': _whole(value), 'source': source})
	return rows


def state():
	"""Everything the Observability page shows."""
	result = dict(application.notify.status())
	scraped = _kept('module', 4, _scrape)
	rule = _kept('rule', 5, _rule)
	up = bool(_kept('grafana', 10, _grafanaUp))
	base = _browserBase()
	result.update({
		'exporting': scraped is not None, 'series': u'n/a', 'rows': [],
		'moduleText': u'Not exporting. Without a licence it stops when the two-hour trial ends.',
		'cpu': u'n/a', 'heap': u'n/a', 'threads': u'n/a', 'uptime': u'n/a', 'sessions': u'n/a', 'alarms': u'n/a', 'raised': u'n/a',
		'answered': u'n/a', 'unanswered': u'n/a', 'linksCut': u'n/a', 'producing': u'n/a', 'throughput': u'n/a', 'orders': u'n/a',
		'ruleText': {'inactive': u'Quiet.', 'pending': u'Pending.', 'firing': u'Firing.'}.get(rule, u'Not known: Prometheus does not answer.'),
		'grafanaUp': up,
		'grafanaText': u'' if up else u'Grafana does not answer right now, so its dashboards are not shown. The numbers above do not need it: they come from the module itself.',
		'embedUrl': (base + PLANT_DASHBOARD + '?kiosk=true&theme=light&refresh=10s&from=now-15m&to=now') if up else '',
		'plantUrl': base + PLANT_DASHBOARD, 'gatewayUrl': base + GATEWAY_DASHBOARD})
	if scraped is None:
		return result
	series, samples = scraped
	active = _total(samples, 'ignition_alarms_events', lambda labels: labels.get('state', '').startswith('active'))
	unacked = _total(samples, 'ignition_alarms_events', lambda labels: labels.get('state') == 'active_unacked')
	lines = samples.get(CUSTOM + 'line_producing', [])
	result.update({
		'series': _whole(series), 'rows': _rows(samples),
		'moduleText': u'Serving %s series.' % _whole(series),
		'cpu': u'%.1f %%' % (100 * _total(samples, 'ignition_gateway_cpu_utilization_ratio')),
		'heap': u'%s of %s MB' % (_whole(_total(samples, 'ignition_gateway_memory_heap_used_bytes') / 1048576.0),
			_whole(_total(samples, 'ignition_gateway_memory_heap_max_bytes') / 1048576.0)),
		'threads': _whole(_total(samples, 'ignition_gateway_threads_count')),
		'uptime': _duration(_total(samples, 'ignition_gateway_uptime_seconds')),
		'sessions': _whole(_total(samples, 'ignition_perspective_sessions')),
		'alarms': u'%s, %s not acknowledged' % (_whole(active), _whole(unacked)),
		'raised': _whole(_total(samples, 'ignition_alarms_activations_total')),
		'answered': _whole(_total(samples, ATTEMPTS, lambda labels: labels.get('answer') == '200')),
		'unanswered': _whole(_total(samples, ATTEMPTS, lambda labels: labels.get('answer') != '200')),
		'linksCut': _whole(_total(samples, CUSTOM + 'links_cut_total')),
		'producing': (u'%s of %d' % (_whole(sum(value for labels, value in lines)), len(lines))) if lines else u'n/a',
		'throughput': u'%s kg/h' % _whole(_total(samples, CUSTOM + 'line_throughput_kg_per_hour')),
		'orders': _whole(_total(samples, CUSTOM + 'orders_created_total') + _total(samples, CUSTOM + 'batch_outputs_recorded_total'))})
	return result
