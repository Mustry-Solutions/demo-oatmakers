"""PowerChart Ultra: the same line signals in two historians.

[default]Historians/Timescale/LineN/<signal> historize to the Mustry TimescaleDB historian
"Timescale" (schema historian_ts of the demo database) and [default]Historians/SQL/LineN/<signal>
to Ignition's SQL Historian "SQL" (schema historian_sql, connection OatmakersHistorianSQL).

- tick(), from the HistorianFeed timer every second, creates the tags once and writes the
  newest one-second sample of oat_demo.live_sample into both trees, with the sample's own
  timestamp, so live values land in both historians. On a gateway whose historians are still
  empty it then runs setup() once (backfill, notes, one-second data, saved charts, speed
  reports) on a gateway thread.
- backfill() loads the recorded history (minute samples, then the one-second window) into both
  through system.historian.storeDataPoints, up to the moment the live feed started.
- notes() stores batch, changeover and stop notes through system.historian.storeAnnotations.
- counts() and benchmark() compare what the two historians hold and how fast they answer.
- liveTick(), from the LiveSignal timer every 200 ms, writes one simulated value to
  [default]Historians/Timescale/Live/Signal200ms for the live trend page.

The demo users alice, bob and carol are only created where OATMAKERS_PCU_DEMO_PASSWORD is
set (the local compose override): their password is published, so production never gets them.
"""
import threading
import time
import java.lang
from java.lang import Exception as JavaException
from java.util import Date
from com.inductiveautomation.ignition.common.model.values import BasicQualifiedValue, QualityCode

LOG = system.util.getLogger('Oatmakers.Historians')
DB = 'OatmakersDemo'
ROOT = '[default]Historians'
PROVIDERS = ('Timescale', 'SQL')
LINES = (1, 2, 3)
LINE_NAMES = {1: 'Rolling line 01', 2: 'Cutting line 02', 3: 'Milling line 03'}
SIGNAL_LABELS = {'GoodThroughput': 'good throughput'}
DAY = 86400000
# name, data type, unit, format, friendly name, value from a sample row covering `seconds`
SIGNALS = (
	('Temperature', 'Float8', u'°C', '0.0', 'temperature', lambda r, s: float(r['temperature'])),
	('Moisture', 'Float8', '%', '0.00', 'moisture', lambda r, s: float(r['moisture'])),
	('Pressure', 'Float8', 'bar', '0.00', 'pressure', lambda r, s: float(r['pressure'])),
	('Throughput', 'Float8', 'kg/h', '#,##0', 'throughput', lambda r, s: round(float(r['total_kg']) * 3600.0 / s, 3)),
	('GoodThroughput', 'Float8', 'kg/h', '#,##0', 'good throughput', lambda r, s: round(float(r['good_kg']) * 3600.0 / s, 3)),
	('Power', 'Float8', 'kW', '#,##0.0', 'power', lambda r, s: round(float(r['energy_kwh']) * 3600.0 / s, 3)),
	('State', 'String', '', '', 'state', lambda r, s: r['state']),
)
# tools/demo/build_tags.py reads SIGNALS, LINE_NAMES and the literals below to ship these
# tags as gateway resources (tag-definition/default/Historians). A deploy then finds them
# in place: tags it deletes and ensure() makes again get new historian entries, and every
# extra entry is one more lookup per pen in PowerChart Ultra. Change both together.
LINE_DOC = 'Fed every second from oat_demo.live_sample; history in the %s historian.'
LIVE_SINCE_TAG = {'name': '_LiveSince', 'tagType': 'AtomicTag', 'valueSource': 'memory', 'dataType': 'DateTime',
	'documentation': 'When the live feed first wrote these tags: backfill() stops here.'}
LIVE_SINCE = ROOT + '/_LiveSince'
# Each historian's store-and-forward engine (the SQL Historian uses its connection's).
ENGINES = {'Timescale': 'timescale', 'SQL': 'oatmakershistoriansql'}
MAX_PENDING = 200000
# The demo users' password comes from the local compose override, never from the project.
PASSWORD = java.lang.System.getenv('OATMAKERS_PCU_DEMO_PASSWORD')
USERS = (
	('alice', PASSWORD, 'Alice', 'Peeters', ['Operator']),
	('bob', PASSWORD, 'Bob', 'Janssens', ['Engineer']),
	('carol', PASSWORD, 'Carol', 'Maes', ['Engineer', 'Lead']),
)
_state = {'ready': False, 'last': {}, 'job': None}
_lock = threading.Lock()


def path(provider, line, signal):
	return '%s/%s/Line%d/%s' % (ROOT, provider, line, signal)


def paths(provider, line=None, signals=None):
	return [path(provider, n, s[0]) for n in ([line] if line else LINES) for s in SIGNALS
		if signals is None or s[0] in signals]


# --- setup --------------------------------------------------------------------------

def _tags(provider):
	folders = []
	for n in LINES:
		tags = []
		for name, dataType, unit, fmt, friendly, _ in SIGNALS:
			tag = {'name': name, 'tagType': 'AtomicTag', 'valueSource': 'memory', 'dataType': dataType,
				'historyEnabled': True, 'historyProvider': provider, 'historicalDeadbandStyle': 'Discrete',
				'historicalDeadband': 0.0, 'tooltip': '%s %s' % (LINE_NAMES[n], friendly),
				'documentation': LINE_DOC % provider}
			if unit:
				tag['engUnit'] = unit
			if fmt:
				tag['formatString'] = fmt
			tags.append(tag)
		folders.append({'name': 'Line%d' % n, 'tagType': 'Folder', 'tags': tags})
	return {'name': provider, 'tagType': 'Folder', 'tags': folders}


def _users():
	if not PASSWORD:
		return
	for role in ('Administrator', 'Operator', 'Engineer', 'Lead'):
		if role not in (system.user.getRoles('default') or []):
			system.user.addRole('default', role)
	for name, password, first, last, roles in USERS:
		if system.user.getUser('default', name) is not None:
			continue
		user = system.user.getNewUser('default', name)
		user.set('password', password)
		user.set('firstname', first)
		user.set('lastname', last)
		user.addRoles(roles)
		LOG.info('Local user %s: %s' % (name, system.user.addUser('default', user)))


def ensure():
	"""Make the trend tags where the shipped tag resources are missing (an older config)."""
	if not _state['ready']:
		_users()
	if not system.tag.exists(path(PROVIDERS[-1], LINES[-1], SIGNALS[-1][0])):
		system.tag.configure(ROOT[:ROOT.index(']') + 1], [{'name': ROOT.split(']')[1], 'tagType': 'Folder',
			'tags': [_tags(p) for p in PROVIDERS] + [dict(LIVE_SINCE_TAG)]}], 'm')
		# The live signal shares the same generated folder and has its own timer.
		_state['live'] = False
		LOG.info('Created %s for %s' % (ROOT, ', '.join(PROVIDERS)))
	_state['ready'] = True
	return True


# --- live feed ----------------------------------------------------------------------

_NEWEST = ('SELECT s.* FROM oat_demo.line l CROSS JOIN LATERAL '
	'(SELECT * FROM oat_demo.live_sample x WHERE x.line_id = l.id ORDER BY x.at DESC LIMIT 1) s ORDER BY s.line_id')


def feed():
	rows = system.db.runPrepQuery(_NEWEST, [], DB)
	tags, values = [], []
	first = None
	for r in rows:
		n, at = r['line_id'], r['at']
		if _state['last'].get(n) == at.getTime():
			continue
		_state['last'][n] = at.getTime()
		first = at if first is None or at.before(first) else first
		for provider in PROVIDERS:
			for signal in SIGNALS:
				tags.append(path(provider, n, signal[0]))
				values.append(BasicQualifiedValue(signal[5](r, 1), QualityCode.Good, at))
	if not tags:
		return
	since = system.tag.readBlocking([LIVE_SINCE])[0]
	if since.value is None and first is not None:
		tags.append(LIVE_SINCE)
		values.append(first)
	system.tag.writeBlocking(tags, values, 2000)


def tick():
	try:
		ensure()
		feed()
	except (Exception, JavaException) as exc:
		LOG.warn('Historian feed: %s' % exc)
		return
	try:
		_setupOnce()
	except (Exception, JavaException) as exc:
		LOG.warn('Historians setup check: %s' % exc)


# --- backfill -----------------------------------------------------------------------

def _ms(value):
	return value.getTime() if hasattr(value, 'getTime') else long(value)


def liveSince():
	value = system.tag.readBlocking([LIVE_SINCE])[0].value
	return _ms(value) if value is not None else None


def pending(provider):
	base = '[System]Gateway/StoreAndForward/%s/' % ENGINES[provider]
	values = system.tag.readBlocking([base + 'TotalPendingCount', base + 'TotalQuarantinedCount'])
	return [v.value or 0 for v in values]


def _drain(provider, limit=0, timeout=3600):
	deadline = time.time() + timeout
	while time.time() < deadline:
		waiting, quarantined = pending(provider)
		if quarantined:
			raise Exception('%d points quarantined by the %s store-and-forward engine' % (quarantined, provider))
		if waiting <= limit:
			return
		time.sleep(1)
	raise Exception('%s store-and-forward did not drain in %d s' % (provider, timeout))


def _store(provider, line, rows, seconds, batch, progress):
	tags, values, stamps, qualities = [], [], [], []
	good = QualityCode.Good.getCode()

	def flush():
		if not tags:
			return
		result = system.historian.storeDataPoints(tags, values, stamps, qualities)
		codes = result if isinstance(result, (list, tuple)) else [result]
		if not all(q.isGood() for q in codes):
			raise Exception('storeDataPoints on %s failed: %s' % (provider, result))
		progress['points'] += len(tags)
		del tags[:], values[:], stamps[:], qualities[:]
		# Keep the engine's buffer bounded: wait while it is far behind.
		if pending(provider)[0] > MAX_PENDING:
			_drain(provider, MAX_PENDING // 4)

	for r in rows:
		at = r['at']
		for signal in SIGNALS:
			tags.append(path(provider, line, signal[0]))
			values.append(signal[5](r, seconds))
			stamps.append(at)
			qualities.append(good)
		if len(tags) >= batch:
			flush()
	flush()


_ROWS = {
	'sample': 'SELECT * FROM oat_demo.sample WHERE line_id = ? AND at >= ? AND at < ? ORDER BY at',
	'live_sample': 'SELECT * FROM oat_demo.live_sample WHERE line_id = ? AND at >= ? AND at < ? ORDER BY at',
}


def _rows(table, line, start, end):
	return system.db.runPrepQuery(_ROWS[table], [line, Date(long(start)), Date(long(end))], DB)


def backfill(days=90, providers=PROVIDERS, batch=10000):
	"""Stores the recorded history before the live feed started, through the historian API."""
	since = liveSince()
	if since is None:
		raise Exception('The live feed has not started yet')
	fine = _ms(system.db.runScalarPrepQuery('SELECT min(at) FROM oat_demo.live_sample', [], DB))
	start = since - days * DAY
	report = {'days': days, 'start': start, 'fineStart': fine, 'end': since, 'providers': {}}
	for provider in providers:
		progress = {'points': 0, 'started': system.date.toMillis(system.date.now())}
		report['providers'][provider] = progress
		_state['job'] = report
		for n in LINES:
			_store(provider, n, _rows('sample', n, start, min(fine, since)), 60, batch, progress)
			_store(provider, n, _rows('live_sample', n, fine, since), 1, batch, progress)
		progress['stored'] = system.date.toMillis(system.date.now())
		# Live values keep arriving at a few dozen points a second: drained is "almost empty".
		_drain(provider, 200)
		progress['drained'] = system.date.toMillis(system.date.now())
		progress['seconds'] = round((progress['drained'] - progress['started']) / 1000.0, 1)
		LOG.info('Backfill stored %d points in %s in %.1f s' % (progress['points'], provider, progress['seconds']))
	report['done'] = True
	return report


def startBackfill(days=90, providers=PROVIDERS):
	def run():
		try:
			backfill(days, providers)
		except (Exception, JavaException) as exc:
			LOG.warn('Backfill failed: %s' % exc)
			_state['job'] = dict(_state['job'] or {}, error=str(exc))
	system.util.invokeAsynchronous(run, description='Historians backfill')
	return {'started': True, 'days': days, 'providers': list(providers)}


def job():
	return _state['job']


def gaps(provider, days=14, minimum=300000, window=6 * 3600000):
	"""(start, end) ms of every stretch of at least `minimum` ms without a stored point, read from
	Line 1's temperature (stored with every sample), over the last `days` days. The local gateway
	stores nothing while the Mac sleeps or the stack is down."""
	end = system.date.toMillis(system.date.now())
	t = end - days * DAY
	last = None
	found = []
	while t < end:
		upto = min(t + window, end)
		data = system.historian.queryRawPoints([path(provider, 1, 'Temperature')], Date(long(t)), Date(long(upto)),
			returnFormat='Tall')
		stamps = sorted(system.date.toMillis(data.getValueAt(i, 'timestamp')) for i in range(data.getRowCount()))
		for s in stamps:
			if s < t:
				continue
			if last is not None and s - last >= minimum:
				found.append((last, s))
			last = s
		t = upto
	return found


def fillGaps(days=14, providers=PROVIDERS, batch=10000):
	"""Stores the simulation's samples into every gap gaps() finds: one-second samples where
	oat_demo.live_sample still has them, minute samples before that."""
	fine = _ms(system.db.runScalarPrepQuery('SELECT min(at) FROM oat_demo.live_sample', [], DB))
	report = {'days': days, 'providers': {}}
	for provider in providers:
		found = gaps(provider, days)
		progress = {'points': 0, 'gaps': [[a, b] for a, b in found]}
		report['providers'][provider] = progress
		for a, b in found:
			start = a + 1
			for n in LINES:
				if start < fine:
					_store(provider, n, _rows('sample', n, start, min(fine, b)), 60, batch, progress)
				if b > fine:
					_store(provider, n, _rows('live_sample', n, max(start, fine), b), 1, batch, progress)
		_drain(provider, 200)
		LOG.info('Gap fill stored %d points in %d gaps of %s' % (progress['points'], len(found), provider))
	return report


# --- notes --------------------------------------------------------------------------

def notes(days=3, providers=PROVIDERS):
	"""Batch starts, changeover and CIP windows and unplanned stops as historian annotations."""
	end = liveSince() or system.date.toMillis(system.date.now())
	start = end - days * DAY
	result = {}
	for provider in providers:
		tags, starts, ends, types, data = [], [], [], [], []
		for n in LINES:
			batches = system.db.runPrepQuery('SELECT * FROM oat_demo.plan_batches(?, ?, ?) ORDER BY starts',
				[Date(long(start)), Date(long(end)), n], DB)
			for b in batches:
				if b['starts'].getTime() < start or b['starts'].getTime() > end:
					continue
				tags.append(path(provider, n, 'Throughput'))
				starts.append(b['starts'])
				ends.append(None)
				types.append('note')
				data.append('Batch %s started' % b['reference'])
				if b['gap_minutes'] and b['ends'].getTime() < end:
					tags.append(path(provider, n, 'Temperature'))
					starts.append(b['ends'])
					ends.append(Date(b['ends'].getTime() + int(b['gap_minutes']) * 60000))
					types.append('range')
					data.append({'cip': 'CIP cleaning', 'changeover': 'Changeover', 'maintenance': 'Planned maintenance'}
						.get(b['gap_kind'], str(b['gap_kind']).capitalize()))
		result[provider] = system.historian.storeAnnotations(tags, starts, ends, types, data)
		result[provider] = {'notes': len(tags), 'result': str(result[provider])}
	return result


# --- saved charts -------------------------------------------------------------------

# A library of saved PowerChart Ultra charts per historian, written straight into the
# module's tables (configurations "timescale" and "sql"), with stars from the demo users so
# the Favourites list and "Most starred" have something to show. The module has no API to
# create charts outside a Perspective session, so this follows its own rules: 16 character
# ids, owner and visibility as the UI writes them, favourite ids as ChartStore.favouriteKey.
# The tables must exist: open a chart on /trends/timescale and /trends/sql once first.
# The statements per historian, written out for each configuration's table prefix (pcu_ts_, pcu_sql_).
CHART_SQL = {
	'Timescale': {
		'deleteFavourite': 'DELETE FROM pcu_ts_favourite WHERE chart_id = ?',
		'deleteChart': 'DELETE FROM pcu_ts_chart WHERE chart_id = ?',
		'insertChart': 'INSERT INTO pcu_ts_chart (chart_id, owner_source, owner_user, owner_name, title, folder, '
			'visibility, share_roles, chart_state, created_at, updated_at, updated_by, revision, deleted_at) '
			'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
		'insertFavourite': 'INSERT INTO pcu_ts_favourite (favourite_id, user_source, user_name, chart_id, created_at) '
			'VALUES (?, ?, ?, ?, ?)',
	},
	'SQL': {
		'deleteFavourite': 'DELETE FROM pcu_sql_favourite WHERE chart_id = ?',
		'deleteChart': 'DELETE FROM pcu_sql_chart WHERE chart_id = ?',
		'insertChart': 'INSERT INTO pcu_sql_chart (chart_id, owner_source, owner_user, owner_name, title, folder, '
			'visibility, share_roles, chart_state, created_at, updated_at, updated_by, revision, deleted_at) '
			'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
		'insertFavourite': 'INSERT INTO pcu_sql_favourite (favourite_id, user_source, user_name, chart_id, created_at) '
			'VALUES (?, ?, ?, ?, ?)',
	},
}
NAMES = {'admin': 'Gateway Admin', 'alice': 'Alice Peeters', 'bob': 'Bob Janssens', 'carol': 'Carol Maes'}
HOUR = 3600000


def _favouriteId(source, user, chartId):
	import hashlib, struct
	h = hashlib.sha256()
	for part in (source, user, chartId):
		data = part.encode('utf-8')
		h.update(struct.pack('>i', len(data)))
		h.update(data)
	return h.hexdigest()


def _pen(i, provider, n, signal, **extra):
	pen = {'id': 'p%d' % i, 'kind': 'tag', 'path': path(provider, n, signal), 'visible': True,
		'axis': 'auto', 'line': 'step' if signal == 'State' else 'linear'}
	if signal == 'State':
		pen['discrete'] = True
	# Without a name the legend, axes and x-trace show the raw tag path (Line1/GoodThroughput).
	pen['name'] = '%s %s' % (LINE_NAMES[n], SIGNAL_LABELS.get(signal, signal.lower()))
	pen.update(extra)
	return pen


def _calc(i, expr, name, unit, fmt, **extra):
	pen = {'id': 'c%d' % i, 'kind': 'calc', 'expr': expr, 'name': name, 'unit': unit, 'format': fmt,
		'visible': True, 'axis': 'auto', 'line': 'linear'}
	pen.update(extra)
	return pen


def _chart(pens, start, end, live=False, expr=None, **extra):
	chart = {'v': 1, 'pens': pens, 'start': long(start), 'end': long(end), 'live': live, 'spanLock': False,
		'stacked': True, 'compare': None, 'markers': 'auto', 'band': True, 'alarms': False, 'axes': {},
		'traces': [], 'notes': []}
	if expr:
		chart['expr'] = {'from': expr, 'to': 'now'}
	chart.update(extra)
	for n, pen in enumerate(chart['pens']):
		pen.setdefault('color', ('#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6',
			'#e34948')[n % 8])
	return chart


def _lastHold(provider, now):
	"""The newest finished quality hold of line 2 in this historian, at least an hour old: (start, end) ms.

	Read from the State history itself, not from the simulation's schedule: the chart has to show
	the hold, and the historian has gaps where the gateway was not running."""
	data = system.historian.queryRawPoints([path(provider, 2, 'State')], Date(long(now - 3 * DAY)), Date(long(now)),
		returnFormat='Tall')
	points = sorted((system.date.toMillis(data.getValueAt(i, 'timestamp')), data.getValueAt(i, 'value'))
		for i in range(data.getRowCount()))
	last = None
	for i, (t, value) in enumerate(points):
		if value == 'Quality hold' and (i == 0 or points[i - 1][1] != 'Quality hold'):
			ends = [u for u, v in points[i + 1:] if v != 'Quality hold']
			if ends and ends[0] - t <= 2 * HOUR and ends[0] < now - HOUR:
				last = (t, ends[0])
	return last or (now - 26 * HOUR, now - 26 * HOUR + 900000)


def chartLibrary(provider, now=None):
	"""(id, owner, folder, title, visibility, roles, state, starred by) for one historian."""
	now = now or system.date.toMillis(system.date.now())
	P = provider
	moistureLimits = {'hihi': 14.0, 'hi': 13.0, 'lo': 10.5, 'lolo': None, 'draw': 'both'}
	holdStart, holdEnd = _lastHold(provider, now)
	fast = _report('fast')
	fastEnd = fast.get('end') or now - HOUR
	everyone = ('admin', 'alice', 'bob', 'carol')
	return [
		('demoStartHere001', 'admin', '', 'Start here: the plant at a glance', 'everyone', [],
			_chart([_pen(1 + 3 * (n - 1) + k, P, n, s) for n in LINES for k, s in enumerate(('Throughput', 'Moisture', 'State'))],
				now - 24 * HOUR, now, True, 'now-24h'), everyone),
		('demoShiftAllLns1', 'carol', 'Shift handover', 'All lines, last 8 hours', 'everyone', [],
			_chart([_pen(n, P, n, 'State') for n in LINES] + [_pen(3 + n, P, n, 'Throughput') for n in LINES],
				now - 8 * HOUR, now, True, 'now-8h'), everyone),
		('demoMoistLimit01', 'carol', 'Quality', 'Moisture against the 13 % hold limit', 'everyone', [],
			_chart([_pen(n, P, n, 'Moisture', limits=moistureLimits if n == 2 else {}) for n in LINES]
				+ [_pen(4, P, 2, 'State')], now - 24 * HOUR, now, True, 'now-24h',
				axes={'%': {'min': 10.0, 'max': 15.0}}), everyone),
		('demoTodayVsYest1', 'carol', 'Production', 'Rolling line 01: today against yesterday and last week', 'roles',
			['Engineer', 'Lead'],
			_chart([_pen(1, P, 1, 'Throughput'), _pen(2, P, 1, 'Temperature')], now - 12 * HOUR, now, True, 'now-12h',
				compare='day', compareShifts=[7 * DAY]), ('admin', 'bob', 'carol')),
		('demoEnergyHour01', 'carol', 'Energy', 'Energy per hour, last 7 days', 'everyone', [],
			_chart([_pen(n, P, n, 'Power', style='bar', unit='kWh', name='%s energy' % LINE_NAMES[n],
				bars={'every': 1, 'unit': 'hour', 'value': 'avg'}) for n in LINES],
				now - 7 * DAY, now, True, 'now-7d', plotMode='pen'), ('admin', 'alice', 'carol')),
		('demoYieldLine02', 'carol', 'Quality', 'Cutting line 02 yield: good against total output', 'everyone', [],
			_chart([_pen(1, P, 2, 'Throughput', style='area'), _pen(2, P, 2, 'GoodThroughput', style='area'),
				_calc(1, '{p2} / {p1} * 100', 'Yield', '%', '0.0', limits={'lo': 97.0, 'lolo': 95.0, 'draw': 'line'})],
				now - 24 * HOUR, now, True, 'now-24h', axes={'%': {'min': 90.0, 'max': 100.0}}),
			('alice', 'bob', 'carol')),
		('demoSpecEnergy01', 'carol', 'Energy', 'Specific energy per line, kWh per tonne', 'everyone', [],
			_chart([_pen(2 * n - 1, P, n, 'Power', visible=False) for n in LINES]
				+ [_pen(2 * n, P, n, 'Throughput', visible=False) for n in LINES]
				+ [_calc(n, '{p%d} / {p%d} * 1000' % (2 * n - 1, 2 * n), '%s kWh/t' % LINE_NAMES[n], 'kWh/t', '0.0')
					for n in LINES], now - 3 * DAY, now, True, 'now-3d', onePlot=True, stacked=False),
			('admin', 'carol')),
		('demoDailyOut0001', 'carol', 'Production', 'Daily average output, last 30 days', 'everyone', [],
			_chart([_pen(n, P, n, 'Throughput', style='bar', name='%s daily average' % LINE_NAMES[n],
				bars={'every': 1, 'unit': 'day', 'value': 'avg'}) for n in LINES],
				now - 30 * DAY, now, True, 'now-30d', onePlot=True, stacked=False), ('alice', 'carol')),
		('demoRollerDrive1', 'carol', 'Maintenance', 'Roller drive at one-second resolution', 'everyone', [],
			_chart([{'id': 'p1', 'kind': 'tag', 'path': fastPath(P, 'Vibration'), 'visible': True, 'axis': 'auto',
				'line': 'linear', 'limits': {'hi': 2.6, 'hihi': 2.8, 'draw': 'band'}},
				{'id': 'p2', 'kind': 'tag', 'path': fastPath(P, 'MotorCurrent'), 'visible': True, 'axis': 'auto', 'line': 'linear'},
				{'id': 'p3', 'kind': 'tag', 'path': fastPath(P, 'RollerSpeed'), 'visible': True, 'axis': 'auto', 'line': 'linear'},
				_calc(1, 'derivative({p3}, 60)', 'Roller acceleration', 'rpm/min', '0.0', visible=False)],
				fastEnd - 15 * 60000, fastEnd, plotMode='pen'), ('bob',)),
		('demoLine01Stops1', 'carol', 'Production', 'Rolling line 01: stops and ramp-ups', 'everyone', [],
			_chart([_pen(1, P, 1, 'State'), _pen(2, P, 1, 'Throughput'), _pen(3, P, 1, 'Temperature'),
				_pen(4, P, 1, 'Power', axis='right')], now - 3 * DAY, now, True, 'now-3d'), ('carol',)),
		('demoHoldInvest01', 'bob', 'Investigations', 'Line 02 quality hold: what led up to it', 'private', [],
			_chart([_pen(1, P, 2, 'Moisture', limits=moistureLimits), _pen(2, P, 2, 'Temperature'),
				_pen(3, P, 2, 'Pressure', line='step'), _pen(4, P, 2, 'State')],
				holdStart - 90 * 60000, holdEnd + 60 * 60000, traces=[holdStart, holdEnd],
				notes=[{'id': 'n1', 't': holdStart, 't2': holdEnd, 'text': 'Quality hold: moisture above 13 %',
					'color': '#7b4fa0'},
					{'id': 'n2', 't': holdEnd, 'text': 'Moisture back under 13 %: line released', 'color': '#2e7d32'}],
				axes={'bar': {'min': 0.0, 'max': 3.0}}), ('bob',)),
		('demoBobScratch01', 'bob', '', 'Line 01 pressure (my scratch chart)', 'private', [],
			_chart([_pen(1, P, 1, 'Pressure', line='step'), _pen(2, P, 1, 'State')], now - 24 * HOUR, now, True,
				'now-24h', axes={'bar': {'min': 0.0, 'max': 3.0}}), ()),
		# Saved by carol through the chart's Save dialog; the Trends/Conditions page opens it by this id.
		# A condition and Chain View cannot be put in a view's `initial`, so the page needs a saved chart.
		('LTj2SHUbKVGeT8L5', 'carol', 'Production', 'Line 01 ramp-ups after a stop', 'everyone', [],
			_chart([_pen(1, P, 1, 'State', color='#e87ba4'), _pen(2, P, 1, 'Throughput', color='#2a78d6'),
				_pen(3, P, 1, 'Power', color='#eb6834'),
				{'id': 'k4', 'kind': 'cond', 'expr': '{State} = "Recovering"', 'name': 'Ramp-up after a stop',
					'inputs': [{'pen': 'p1', 'name': 'State'}], 'minMs': 120000, 'color': '#c8861d', 'visible': True,
					'axis': 'auto', 'line': 'step'}],
				now - 24 * HOUR, now, True, 'now-24h', view={'mode': 'chain', 'cond': 'k4', 'pick': {'last': 10}}),
			('carol',)),
	]


def charts(providers=PROVIDERS):
	"""Writes chartLibrary() into each historian's chart tables; earlier copies are replaced."""
	now = system.date.toMillis(system.date.now())
	result = {}
	for provider in providers:
		sql = CHART_SQL[provider]
		rows = chartLibrary(provider, now)
		for chartId in [r[0] for r in rows]:
			system.db.runPrepUpdate(sql['deleteFavourite'], [chartId], DB)
			system.db.runPrepUpdate(sql['deleteChart'], [chartId], DB)
		stars = 0
		for i, (chartId, owner, folder, title, visibility, roles, state, starred) in enumerate(rows):
			# Spread the update times so "newest first" lists them in this order.
			at = now - i * 60000
			system.db.runPrepUpdate(sql['insertChart'],
				[chartId, 'default', owner, NAMES[owner], title, folder, visibility, system.util.jsonEncode(roles),
				system.util.jsonEncode(state), at - 7 * DAY, at, owner, 1, 0], DB)
			for user in starred:
				system.db.runPrepUpdate(sql['insertFavourite'],
					[_favouriteId('default', user, chartId), 'default', user, chartId, at], DB)
				stars += 1
		result[provider] = {'charts': len(rows), 'stars': stars}
	LOG.info('Saved charts: %s' % result)
	return result


# --- comparison ---------------------------------------------------------------------

def rawCount(tag, start, end):
	data = system.historian.queryRawPoints([tag], Date(long(start)), Date(long(end)))
	return data.getRowCount()


def counts(signals=('Temperature', 'State'), lines=LINES, ranges=(1, 7, 30, 90)):
	"""Raw point counts per provider for the same tags over the last 1, 7, 30 and 90 days."""
	end = system.date.toMillis(system.date.now())
	out = []
	for n in lines:
		for s in signals:
			for d in ranges:
				row = {'line': n, 'signal': s, 'days': d}
				for provider in PROVIDERS:
					row[provider] = rawCount(path(provider, n, s), end - d * DAY, end)
				row['match'] = row[PROVIDERS[0]] == row[PROVIDERS[1]]
				out.append(row)
	return out


RANGES = (('1 hour', 3600000), ('1 day', DAY), ('7 days', 7 * DAY), ('30 days', 30 * DAY))


def _timed(fn):
	t = java.lang.System.nanoTime()
	data = fn()
	return (java.lang.System.nanoTime() - t) / 1e6, data


def _rows_in(data):
	return data.getRowCount() if hasattr(data, 'getRowCount') else len(data)


def benchmark(runs=5, line=1, signals=('Temperature', 'Moisture', 'Pressure', 'Throughput', 'GoodThroughput', 'Power', 'State'),
		buckets=1000):
	"""Times raw and aggregated reads of the same tags on both historians: median ms of `runs`.

	Raw: every stored point of the tags. Aggregated: `buckets` slices of the range with their
	average (the last value for the state), as a chart about that many pixels wide asks for. The providers take turns, so
	caching on the database server helps both alike."""
	end = system.date.toMillis(system.date.now())
	results = []
	for label, span in RANGES:
		start = end - span
		for kind in ('raw', 'aggregated'):
			row = {'range': label, 'kind': kind, 'tags': len(signals)}
			times = dict((p, []) for p in PROVIDERS)
			for i in range(runs):
				for provider in PROVIDERS:
					tags = paths(provider, line, signals)
					if kind == 'raw':
						fn = lambda: system.historian.queryRawPoints(tags, Date(long(start)), Date(long(end)))
					else:
						# Average for the numbers, the last value for the state text.
						aggs = ['LastValue' if t.endswith('/State') else 'Average' for t in tags]
						fn = lambda: system.historian.queryAggregatedPoints(tags, Date(long(start)), Date(long(end)),
							aggregates=aggs, returnSize=buckets)
					ms, data = _timed(fn)
					times[provider].append(ms)
					row[provider + 'Rows'] = _rows_in(data)
			for provider in PROVIDERS:
				ordered = sorted(times[provider])
				row[provider + 'Median'] = round(ordered[len(ordered) // 2], 1)
				row[provider + 'First'] = round(times[provider][0], 1)
			results.append(row)
	return results


# --- reports kept across gateway restarts -------------------------------------------

# In the gateway's own data volume (not in the project): survives a restart, never committed.
REPORT_FILE = '/usr/local/bin/ignition/data/oatmakers-local/historian-speed.json'


def _load():
	try:
		if system.file.fileExists(REPORT_FILE):
			return system.util.jsonDecode(system.file.readFileAsString(REPORT_FILE)) or {}
	except (Exception, JavaException) as exc:
		LOG.warn('Could not read %s: %s' % (REPORT_FILE, exc))
	return {}


def _save(key, report):
	data = _load()
	data[key] = report
	try:
		java.io.File(REPORT_FILE).getParentFile().mkdirs()
		system.file.writeFile(REPORT_FILE, system.util.jsonEncode(data))
	except (Exception, JavaException) as exc:
		LOG.warn('Could not write %s: %s' % (REPORT_FILE, exc))


def _report(key):
	if (_state.get(key) or {}).get('running'):
		return _state[key]
	return _state.get(key) or _load().get(key) or {'running': False}


def _run(key, work, report):
	"""Runs work(); its dict lands in _state[key] and, when it did not fail, in REPORT_FILE."""
	report = dict(report)
	try:
		report.update(work())
	except (Exception, JavaException) as exc:
		report['error'] = str(exc)
		LOG.warn('%s failed: %s' % (key, exc))
	report['running'] = False
	report['finished'] = system.date.toMillis(system.date.now())
	_state[key] = report
	if not report.get('error'):
		_save(key, report)
	return report


def _start(key, work, **info):
	"""Runs work() on a gateway thread, see _run()."""
	if (_state.get(key) or {}).get('running'):
		return _state[key]
	_state[key] = dict(info, running=True, started=system.date.toMillis(system.date.now()))
	report = _state[key]
	system.util.invokeAsynchronous(lambda: _run(key, work, report), description='Historians ' + key)
	return _state[key]


def _benchmarkWork(runs):
	rows = benchmark(runs)
	for r in rows:
		r['sqlVsTimescale'] = round(r['SQLMedian'] / r['TimescaleMedian'], 2) if r['TimescaleMedian'] else None
	return {'results': rows, 'counts': counts(signals=('Temperature', 'State'), lines=(1,), ranges=(1, 7, 30)),
		'compression': compression()}


def startBenchmark(runs=5):
	"""Runs benchmark() and counts() on a gateway thread; lastBenchmark() reports them."""
	return _start('benchmark', lambda: _benchmarkWork(runs), runs=runs)


def lastBenchmark():
	return _report('benchmark')


# --- one-second data ----------------------------------------------------------------

# A bigger store than the line signals: three tags sampled every second, in both historians.
FAST_ROOT = 'Fast'
FAST = (('Vibration', 'mm/s', '0.00'), ('MotorCurrent', 'A', '0.0'), ('RollerSpeed', 'rpm', '0'))


def fastPath(provider, signal):
	return '%s/%s/%s/%s' % (ROOT, provider, FAST_ROOT, signal)


def fastPaths(provider):
	return [fastPath(provider, s[0]) for s in FAST]


def ensureFast():
	for provider in PROVIDERS:
		if system.tag.exists(fastPath(provider, FAST[-1][0])):
			continue
		tags = [{'name': name, 'tagType': 'AtomicTag', 'valueSource': 'memory', 'dataType': 'Float8',
			'historyEnabled': True, 'historyProvider': provider, 'historicalDeadbandStyle': 'Discrete',
			'historicalDeadband': 0.0, 'engUnit': unit, 'formatString': fmt,
			'documentation': 'One-second history for the historian speed comparison (no live values).'}
			for name, unit, fmt in FAST]
		system.tag.configure('%s/%s' % (ROOT, provider), [{'name': FAST_ROOT, 'tagType': 'Folder', 'tags': tags}], 'm')


def _fastValue(i, t):
	import math
	s = t / 1000.0
	if i == 0:
		return round(2.0 + 0.6 * math.sin(s / 600.0) + 0.25 * math.sin(s / 7.0) + 0.05 * math.sin(s * 1.7), 3)
	if i == 1:
		return round(42.0 + 6.0 * math.sin(s / 3600.0) + 1.5 * math.sin(s / 45.0) + 0.3 * math.sin(s * 0.9), 2)
	return round(1450.0 + 30.0 * math.sin(s / 5400.0) + 4.0 * math.sin(s / 20.0), 1)


def fastBackfill(days=7, batch=30000, providers=PROVIDERS):
	"""Stores `days` of one-second samples of the FAST tags in both historians, up to an hour ago."""
	ensureFast()
	end = (system.date.toMillis(system.date.now()) // 1000) * 1000 - 3600000
	start = end - days * DAY
	good = QualityCode.Good.getCode()
	report = {'days': days, 'start': start, 'end': end, 'providers': {}}
	for provider in providers:
		progress = {'points': 0, 'started': system.date.toMillis(system.date.now())}
		report['providers'][provider] = progress
		_state['fast'] = dict(_state.get('fast') or {}, progress=report)
		names = fastPaths(provider)
		tags, values, stamps, qualities = [], [], [], []
		t = start
		while t < end:
			for i, name in enumerate(names):
				tags.append(name)
				values.append(_fastValue(i, t))
				stamps.append(Date(t))
				qualities.append(good)
			t += 1000
			if len(tags) >= batch or t >= end:
				result = system.historian.storeDataPoints(tags, values, stamps, qualities)
				codes = result if isinstance(result, (list, tuple)) else [result]
				if not all(q.isGood() for q in codes):
					raise Exception('storeDataPoints on %s failed: %s' % (provider, result))
				progress['points'] += len(tags)
				del tags[:], values[:], stamps[:], qualities[:]
				if pending(provider)[0] > MAX_PENDING:
					_drain(provider, MAX_PENDING // 4)
		_drain(provider, 200)
		progress['seconds'] = round((system.date.toMillis(system.date.now()) - progress['started']) / 1000.0, 1)
		LOG.info('One-second data: %d points in %s in %.1f s' % (progress['points'], provider, progress['seconds']))
	return report


def startFastBackfill(days=7):
	return _start('fast', lambda: fastBackfill(days), days=days)


# --- a 200 ms live signal -------------------------------------------------------------

# One simulated memory tag that changes five times a second, for the live trend page
# (Trends/Live): nothing is read from or written to a device. Live only: no history is
# stored, the chart draws it from the tag change subscription.
LIVE_FOLDER = 'Live'
LIVE_NAME = 'Signal200ms'
LIVE_PATH = '%s/Timescale/%s/%s' % (ROOT, LIVE_FOLDER, LIVE_NAME)
# Shipped as a resource too (see LINE_DOC).
LIVE_TAG = {'name': 'Signal200ms', 'tagType': 'AtomicTag', 'valueSource': 'memory', 'dataType': 'Float8',
	'historyEnabled': False,
	'engUnit': '%', 'formatString': '0.00', 'tooltip': 'Simulated signal, a new value every 200 ms',
	'documentation': 'Simulated: a slow wave with a fast ripple, written every 200 ms by the LiveSignal timer.'}


def ensureLive():
	if _state.get('live'):
		return
	# (Merged on every script load, so a change of these properties reaches an existing tag:
	# history is switched off on a tag that was made while it still stored its values.)
	created = not system.tag.exists(LIVE_PATH)
	system.tag.configure('%s/Timescale' % ROOT, [{'name': LIVE_FOLDER, 'tagType': 'Folder',
		'tags': [dict(LIVE_TAG)]}], 'm')
	if created:
		LOG.info('Created %s' % LIVE_PATH)
	_state['live'] = True


def liveValue(t):
	"""A 20 s wave with a 2 s ripple: every 200 ms sample differs clearly from the one before."""
	import math
	s = t / 1000.0
	return round(50.0 + 30.0 * math.sin(2 * math.pi * s / 20.0) + 8.0 * math.sin(2 * math.pi * s / 2.0), 2)


def liveTick():
	try:
		ensureLive()
		now = java.lang.System.currentTimeMillis()
		system.tag.writeBlocking([LIVE_PATH], [BasicQualifiedValue(liveValue(now), QualityCode.Good, Date(now))], 1000)
	except (Exception, JavaException) as exc:
		LOG.warn('Live signal: %s' % exc)


# --- where the time goes -------------------------------------------------------------

_PGSS = ("SELECT COALESCE(SUM(total_exec_time), 0), COALESCE(SUM(calls), 0) FROM pg_stat_statements "
	"WHERE query ~* '(tsdb_|sqlt_|sqlth_)' AND query ~* '^\\s*(select|with)' AND query !~* 'pg_stat_statements'")


def _dbTime():
	"""Total execution time (ms) of the historians' reads so far, from pg_stat_statements."""
	ds = system.db.runPrepQuery(_PGSS, [], DB)
	return float(ds.getValueAt(0, 0)), int(ds.getValueAt(0, 1))


def compression():
	"""The Timescale schema's chunks: how many are compressed, and the table sizes."""
	q = ("SELECT count(*), COALESCE(sum(CASE WHEN is_compressed THEN 1 ELSE 0 END), 0), "
		"pg_size_pretty(hypertable_size('historian_ts.tsdb_data')) FROM timescaledb_information.chunks "
		"WHERE hypertable_schema = 'historian_ts' AND hypertable_name = 'tsdb_data'")
	ds = system.db.runPrepQuery(q, [], DB)
	sql = system.db.runScalarPrepQuery("SELECT pg_size_pretty(sum(pg_total_relation_size(c.oid))::bigint) FROM pg_class c "
		"JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'historian_sql' AND c.relkind = 'r' "
		"AND c.relname LIKE 'sqlt_data_%'", [], DB)
	return {'chunks': int(ds.getValueAt(0, 0)), 'compressed': int(ds.getValueAt(0, 1)),
		'timescaleSize': ds.getValueAt(0, 2), 'sqlSize': sql}


ALL = ('Temperature', 'Moisture', 'Pressure', 'Throughput', 'GoodThroughput', 'Power', 'State')
# label, tags of a provider, days, raw or aggregated
CASES = (
	('Line 1, 7 tags, 30 days', lambda p: paths(p, 1), 30, 'raw'),
	('Line 1, 7 tags, 30 days', lambda p: paths(p, 1), 30, 'aggregated'),
	('3 lines, 21 tags, 7 days', lambda p: paths(p), 7, 'raw'),
	('3 lines, 21 tags, 90 days', lambda p: paths(p), 90, 'aggregated'),
	('1-second data, 3 tags, 1 day', fastPaths, 1, 'raw'),
	('1-second data, 3 tags, 7 days', fastPaths, 7, 'aggregated'),
)


def _read(kind, tags, start, end, buckets=1000):
	if kind == 'raw':
		return system.historian.queryRawPoints(tags, Date(long(start)), Date(long(end)))
	aggs = ['LastValue' if t.endswith('/State') else 'Average' for t in tags]
	return system.historian.queryAggregatedPoints(tags, Date(long(start)), Date(long(end)), aggregates=aggs,
		returnSize=buckets)


def profile(runs=3):
	"""Heavier reads on both historians: gateway time against database time.

	Gateway: system.historian.queryRawPoints / queryAggregatedPoints, median of `runs`.
	Database: the execution time pg_stat_statements records for the historian's own SELECTs
	during those reads, per read. The rest is Ignition's historian layer and the transfer."""
	end = system.date.toMillis(system.date.now())
	out = []
	for label, tagsOf, days, kind in CASES:
		row = {'case': label, 'kind': kind, 'days': days}
		start = end - days * DAY
		samples = dict((p, []) for p in PROVIDERS)
		for i in range(runs):
			for provider in PROVIDERS:
				tags = tagsOf(provider)
				row['tags'] = len(tags)
				before, calls = _dbTime()
				ms, data = _timed(lambda: _read(kind, tags, start, end))
				after, calls2 = _dbTime()
				samples[provider].append((ms, after - before, calls2 - calls))
				row[provider + 'Rows'] = _rows_in(data)
				data = None
		for provider in PROVIDERS:
			ordered = sorted(samples[provider])
			ms, db, calls = ordered[len(ordered) // 2]
			row[provider + 'Ms'] = round(ms, 1)
			row[provider + 'DbMs'] = round(min(db, ms), 1)
			row[provider + 'Queries'] = calls
		out.append(row)
	return out


def startProfile(runs=3, key='profile'):
	return _start(key, lambda: {'results': profile(runs), 'compression': compression()}, runs=runs)


def hasDbTime():
	"""profile() needs pg_stat_statements, which not every database server loads."""
	try:
		_dbTime()
		return True
	except (Exception, JavaException):
		return False


def lastProfile(key='profile'):
	return _report(key)


# --- the speed page -------------------------------------------------------------------

def _ratio(ts, sql):
	"""'Timescale 2.3x faster', 'SQL 1.6x faster' or 'About the same' (within 10 %)."""
	if not ts or not sql:
		return ''
	if max(ts, sql) / min(ts, sql) < 1.1:
		return 'About the same'
	if ts < sql:
		return 'Timescale %.1fx faster' % (sql / ts)
	return 'SQL %.1fx faster' % (ts / sql)


def _fmt(v):
	return '%s ms' % ('{:,.0f}'.format(v) if v >= 100 else '{:,.1f}'.format(v)) if v is not None else ''


def _pct(v, top):
	return round(100.0 * v / top, 1) if top else 0


def speedRows(report):
	"""The main table's rows: median ms of both historians with bars on one scale per row."""
	rows = []
	for r in (report or {}).get('results') or []:
		ts, sql = r.get('TimescaleMedian'), r.get('SQLMedian')
		top = max(ts or 0, sql or 0)
		rows.append({'range': r['range'], 'read': 'Raw' if r['kind'] == 'raw' else 'Aggregated',
			'tsText': _fmt(ts), 'sqlText': _fmt(sql), 'tsPct': _pct(ts, top), 'sqlPct': _pct(sql, top),
			'verdict': _ratio(ts, sql),
			'rows': '{:,}'.format(r.get('TimescaleRows') or 0) + (' / {:,}'.format(r.get('SQLRows') or 0)
				if r.get('SQLRows') != r.get('TimescaleRows') else '')})
	return rows


def coldRows(report):
	return [{'range': r['range'], 'read': 'Raw' if r['kind'] == 'raw' else 'Aggregated',
		'timescale': _fmt(r.get('TimescaleFirst')), 'sql': _fmt(r.get('SQLFirst'))}
		for r in (report or {}).get('results') or []]


def profileRows(report):
	"""Heavier reads: each bar splits into database time and the rest (Ignition and transfer)."""
	rows = []
	for r in (report or {}).get('results') or []:
		ts, sql = r.get('TimescaleMs'), r.get('SQLMs')
		top = max(ts or 0, sql or 0)
		tsDb, sqlDb = r.get('TimescaleDbMs') or 0, r.get('SQLDbMs') or 0
		rows.append({'case': r['case'], 'read': 'Raw' if r['kind'] == 'raw' else 'Aggregated',
			'tsText': _fmt(ts), 'sqlText': _fmt(sql),
			'tsDbText': 'database %s' % _fmt(tsDb), 'sqlDbText': 'database %s' % _fmt(sqlDb),
			'tsDbPct': _pct(tsDb, top), 'tsRestPct': _pct((ts or 0) - tsDb, top),
			'sqlDbPct': _pct(sqlDb, top), 'sqlRestPct': _pct((sql or 0) - sqlDb, top),
			'verdict': _ratio(ts, sql),
			'rows': '{:,}'.format(r.get('TimescaleRows') or 0) + (' / {:,}'.format(r.get('SQLRows') or 0)
				if r.get('SQLRows') != r.get('TimescaleRows') else '')})
	return rows


def compressionRows():
	"""Timescale with its older chunks compressed against the same reads uncompressed."""
	data = _load()
	off, on = (data.get('profileUncompressed') or {}), (data.get('profile') or {})
	before = dict(((r['case'], r['kind']), r) for r in off.get('results') or [])
	rows = []
	for r in on.get('results') or []:
		b = before.get((r['case'], r['kind']))
		if not b:
			continue
		rows.append({'case': '%s, %s' % (r['case'], r['kind']),
			'uncompressed': '%s (database %s)' % (_fmt(b['TimescaleMs']), _fmt(b['TimescaleDbMs'])),
			'compressed': '%s (database %s)' % (_fmt(r['TimescaleMs']), _fmt(r['TimescaleDbMs'])),
			'verdict': _ratio(r['TimescaleMs'], b['TimescaleMs']).replace('Timescale', 'Compressed').replace('SQL', 'Uncompressed')})
	return rows


def _winners(results, kind):
	"""'TimescaleDB is faster over 7 days (2.1x) and 30 days (2.2x)' style phrases for one read kind."""
	won = {'Timescale': [], 'SQL': [], 'same': []}
	for r in results:
		if r['kind'] != kind:
			continue
		ts, sql = r['TimescaleMedian'], r['SQLMedian']
		if not ts or not sql or max(ts, sql) / min(ts, sql) < 1.1:
			won['same'].append(r['range'])
		elif ts < sql:
			won['Timescale'].append('%s (%.1fx)' % (r['range'], sql / ts))
		else:
			won['SQL'].append('%s (%.1fx)' % (r['range'], ts / sql))

	def join(items):
		return items[0] if len(items) == 1 else ', '.join(items[:-1]) + ' and ' + items[-1]
	parts = []
	if won['Timescale']:
		parts.append('TimescaleDB is faster over ' + join(won['Timescale']))
	if won['SQL']:
		parts.append('the SQL Historian over ' + join(won['SQL']))
	if won['same']:
		parts.append('about the same over ' + join(won['same']))
	text = '; '.join(parts)
	return text[0].upper() + text[1:] + '.'


def speedHeadline(report, prof=None):
	"""A few short lines above the tables."""
	results = (report or {}).get('results') or []
	if not results:
		return 'No comparison yet: run it to see both historians side by side.'
	lines = ['Aggregated reads (what a trend asks for): ' + _winners(results, 'aggregated'),
		'Raw reads (every stored point): ' + _winners(results, 'raw')]
	rows = (prof or {}).get('results') or []
	raw = [r for r in rows if r['kind'] == 'raw' and r.get('TimescaleMs') and r.get('SQLMs')]
	if raw:
		share = [100.0 * (r[p + 'Ms'] - r[p + 'DbMs']) / r[p + 'Ms'] for r in raw for p in PROVIDERS]
		lines.append('Where the time goes: on raw reads %d to %d %% of the time is spent in Ignition (its historian layer and '
			'the transfer of the rows), not in PostgreSQL, and both historians do the same work in the database: an '
			'index scan of time partitions and a sort.' % (min(share), max(share)))
	agg = [r for r in rows if r['kind'] == 'aggregated' and r.get('TimescaleMs') and r.get('SQLMs')]
	if agg:
		best = max(agg, key=lambda r: r['SQLMs'] / r['TimescaleMs'])
		lines.append('TimescaleDB pulls ahead when there is much to aggregate: %s, %s against %s (%s).'
			% (best['case'], _fmt(best['TimescaleMs']), _fmt(best['SQLMs']), _ratio(best['TimescaleMs'], best['SQLMs'])))
	return '\n'.join(lines)


# --- first start ----------------------------------------------------------------------

# A gateway whose two historians are still empty (production, a new local stack) fills them
# once by itself: no one has to call api/historians. Each step only covers what is missing,
# so a setup that failed halfway, or was cut off by a restart, carries on where it stopped.
SETUP_RETRY = 30 * 60000
SETUP_STALE = 6 * HOUR
_setup = {'checked': 0}


def _holds(tag, start, end):
	data = system.historian.queryRawPoints([tag], Date(long(start)), Date(long(end)), returnFormat='Tall')
	return data.getRowCount() > 0


def _missing(since):
	"""What setup() still has to do, read from the historians themselves."""
	# The one-second data ends where the last fastBackfill() stopped.
	fastEnd = _report('fast').get('end')
	return {
		# backfill() starts 90 days before the live feed: look one day after that.
		'backfill': [p for p in PROVIDERS if not _holds(path(p, 1, 'Temperature'), since - 89 * DAY, since - 88 * DAY)],
		'fast': [p for p in PROVIDERS if not fastEnd or not system.tag.exists(fastPath(p, FAST[0][0]))
			or not _holds(fastPath(p, FAST[0][0]), fastEnd - DAY, fastEnd - DAY + 60000)],
	}


def setup():
	"""Backfill, notes and one-second data where a historian has none, then the saved charts and
	the speed page's reports."""
	since = liveSince()
	if since is None:
		raise Exception('The live feed has not started yet')
	missing = _missing(since)
	report = {'missing': missing}
	if missing['backfill']:
		report['backfill'] = backfill(90, missing['backfill'])
		report['notes'] = notes(3, missing['backfill'])
	if missing['fast']:
		_run('fast', lambda: fastBackfill(7, providers=missing['fast']), {'days': 7})
	report['charts'] = charts()
	_run('benchmark', lambda: _benchmarkWork(5), {'runs': 5})
	if hasDbTime():
		_run('profile', lambda: {'results': profile(3), 'compression': compression()}, {'runs': 3})
	return report


def setupReport():
	return _report('setup')


def _setupOnce():
	"""From tick(): starts setup() on a gateway thread when the historians still miss something.
	Checks at most every SETUP_RETRY; a finished setup is kept in REPORT_FILE and never runs again."""
	now = system.date.toMillis(system.date.now())
	if _setup.get('done') or now - _setup['checked'] < SETUP_RETRY:
		return
	_setup['checked'] = now
	if (_state.get('setup') or {}).get('running'):
		return
	saved = _load().get('setup') or {}
	if saved.get('finished') and not saved.get('error'):
		_setup['done'] = True
		return
	# A setup a script reload (a project scan) took the state of: its thread still runs.
	if saved.get('running') and now - (saved.get('started') or 0) < SETUP_STALE:
		return
	since = liveSince()
	if since is None:
		return
	missing = _missing(since)
	if not missing['backfill'] and not missing['fast']:
		_save('setup', {'finished': now, 'skipped': 'both historians already hold their history'})
		_setup['done'] = True
		return
	LOG.info('Historians setup: %s' % missing)
	started = dict(running=True, started=now)
	_save('setup', started)
	_state['setup'] = started

	def run():
		report = _run('setup', setup, started)
		if report.get('error'):
			# Kept, so the next check retries instead of waiting for SETUP_STALE.
			_save('setup', report)
	system.util.invokeAsynchronous(run, description='Historians setup')
