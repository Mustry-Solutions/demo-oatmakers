"""The historian benchmark behind Trends/Speed: the same reads on both historians, timed.

start() runs it on a gateway thread; page() is all the page shows, from the last finished run.

Anyone who opens the public demo can press Run, on the gateway that serves the demo, so:
- No read brings more than MAX_VALUES stored values into the gateway's memory. The live feed stores a
  value per second and tag, so seven tags over 7 days are about 4 million. A raw read returns them
  all. With PostgreSQL the SQL Historian also loads them all for a trend, and averages them in the
  gateway: over 7 days that ran a gateway out of memory. Such a read is left out and the page says
  so. TimescaleDB averages in the database, from its rollups, so its trends have no such limit.
- What the historians hold is counted in the database, not read into the gateway.
- One run at a time, COOLDOWN between runs, and a slow read is repeated less often (BUDGET).
"""
import threading
import java.io
import java.lang
from java.lang import Exception as JavaException
from java.util import Date

LOG = system.util.getLogger('Oatmakers.HistorianBenchmark')
DB = 'OatmakersDemo'
PROVIDERS = ('Timescale', 'SQL')
NAMES = {'Timescale': 'TimescaleDB', 'SQL': 'SQL Historian'}
MINUTE = 60000
HOUR = 60 * MINUTE
DAY = 24 * HOUR

# A trend about 1000 pixels wide asks for the average of each pixel's slice of the range.
BUCKETS = 1000
ALL_LINES = None
# key, label, range, lines, signals (None: all seven of a line), kind of read
TREND = (
	('trend-1h', '1 hour', HOUR, 1, None, 'trend'),
	('trend-8h', '8 hours', 8 * HOUR, 1, None, 'trend'),
	('trend-1d', '1 day', DAY, 1, None, 'trend'),
	('trend-7d', '7 days', 7 * DAY, 1, None, 'trend'),
	('trend-30d', '30 days', 30 * DAY, 1, None, 'trend'),
	('trend-90d', '90 days', 90 * DAY, 1, None, 'trend'),
)
ONE_PEN = (
	('pen-1d', '1 day', DAY, 1, ('Temperature',), 'trend'),
	('pen-3d', '3 days', 3 * DAY, 1, ('Temperature',), 'trend'),
	('pen-7d', '7 days', 7 * DAY, 1, ('Temperature',), 'trend'),
)
PENS = (
	('pens-1', '1 pen', 8 * HOUR, 1, ('Temperature',), 'trend'),
	('pens-21', '21 pens', 8 * HOUR, ALL_LINES, None, 'trend'),
)
RAW = (
	('raw-1h', '1 hour', HOUR, 1, None, 'raw'),
	('raw-8h', '8 hours', 8 * HOUR, 1, None, 'raw'),
	('raw-1d', '1 day', DAY, 1, None, 'raw'),
)
CASES = TREND + ONE_PEN + PENS + RAW
# The feed stores at most a value per second and tag. Seven tags over a day: 604,800.
MAX_VALUES = 650000
# Months and years, which this demo does not keep: a tag with a value for every second of five years, on a
# separate gateway. Measured once, so a run does not change it. The SQL Historian held the last 13 months of it.
LONG = {
	'note': "Measured on 27 December 2026 with Ignition 8.3.10 (4 GB of memory), TimescaleDB Historian 1.0.25, TimescaleDB 2.30.2 and PostgreSQL 17. The bars show the median of three reads. TimescaleDB held five years of values and the SQL Historian, on plain PostgreSQL, the last 13 months. It was not given 5 years: for 1 year it already loads 31.5 million values into the gateway's memory.",
	'results': [
		{'key': 'long-week', 'label': '1 week', 'values': 604800, 'Timescale': {'median': 20.0, 'fastest': 16.0, 'slowest': 45.0, 'runs': 3}, 'SQL': {'median': 565.0, 'fastest': 478.0, 'slowest': 582.0, 'runs': 3}},
		{'key': 'long-month', 'label': '1 month', 'values': 2592000, 'Timescale': {'median': 36.0, 'fastest': 33.0, 'slowest': 44.0, 'runs': 3}, 'SQL': {'median': 2232.0, 'fastest': 2151.0, 'slowest': 2291.0, 'runs': 3}},
		{'key': 'long-quarter', 'label': '3 months', 'values': 7776000, 'Timescale': {'median': 85.0, 'fastest': 75.0, 'slowest': 106.0, 'runs': 3}, 'SQL': {'median': 6918.0, 'fastest': 6619.0, 'slowest': 7517.0, 'runs': 3}},
		{'key': 'long-year', 'label': '1 year', 'values': 31536000, 'Timescale': {'median': 112.0, 'fastest': 92.0, 'slowest': 161.0, 'runs': 3}, 'SQL': {'median': 27592.0, 'fastest': 26302.0, 'slowest': 28798.0, 'runs': 3}},
		{'key': 'long-5year', 'label': '5 years', 'values': 157680000, 'Timescale': {'median': 145.0, 'fastest': 135.0, 'slowest': 156.0, 'runs': 3}},
	],
}
RUNS = 5
MIN_RUNS = 3
# Once a case has taken this long it stops after MIN_RUNS, and after three times this long at once.
BUDGET = 15000
COOLDOWN = 10 * MINUTE
# The feed's newest values may still be on their way to the database.
SETTLE = MINUTE
# A run whose thread is gone (a gateway restart clears this state anyway) stops counting as running.
STALE = 20 * MINUTE

# In the gateway's own data volume (not in the project): survives a restart, never committed.
REPORT_FILE = '/usr/local/bin/ignition/data/oatmakers-local/historian-benchmark.json'
# In the globals, not in this module: a project scan loads the module again during a run.
_state = system.util.getGlobals().setdefault('oatmakers.historianBenchmark', {})
_cache = {'modified': None, 'report': {}}
_lock = threading.Lock()


def _now():
	return system.date.toMillis(system.date.now())


# --- the measurement ------------------------------------------------------------------

def _read(kind, tags, start, end):
	if kind == 'raw':
		return system.historian.queryRawPoints(tags, Date(long(start)), Date(long(end)))
	# A state is text: its last value. Everything else is averaged.
	aggregates = ['LastValue' if t.endswith('/State') else 'Average' for t in tags]
	return system.historian.queryAggregatedPoints(tags, Date(long(start)), Date(long(end)), aggregates=aggregates,
		returnSize=BUCKETS)


def _timed(kind, tags, start, end):
	"""Milliseconds and the number of rows of one read."""
	began = java.lang.System.nanoTime()
	data = _read(kind, tags, start, end)
	return (java.lang.System.nanoTime() - began) / 1e6, data.getRowCount() if hasattr(data, 'getRowCount') else len(data)


def _median(values):
	ordered = sorted(values)
	middle = len(ordered) // 2
	return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2.0


def fits(case, provider):
	"""Whether this read stays under MAX_VALUES in the gateway's memory."""
	key, label, span, line, signals, kind = case
	if kind == 'trend' and provider == 'Timescale':
		return True
	return span // 1000 * len(application.historians.paths(provider, line, signals)) <= MAX_VALUES


_VALUES = """SELECT count(*) FROM historian_ts.tsdb_data d WHERE d.t_stamp >= ? AND d.t_stamp < ? AND d.tagid IN
	(SELECT id FROM historian_ts.tsdb_te WHERE retired IS NULL AND tag_path = ANY(string_to_array(?, ',')))"""


def _stored(case, end):
	"""How many values the range of a case holds, counted in the database."""
	tags = application.historians.paths('Timescale', case[3], case[4])
	row = system.db.runPrepQuery(_VALUES, [end - case[2], end, ','.join(t.split(']', 1)[1] for t in tags)], DB)
	return int(row.getValueAt(0, 0))


def measure(case, end):
	"""One case on the historians it fits(), taking turns, and changing who goes first."""
	key, label, span, line, signals, kind = case
	providers = tuple(p for p in PROVIDERS if fits(case, p))
	times = dict((p, []) for p in providers)
	row = {'key': key, 'label': label, 'kind': kind, 'values': _stored(case, end)}
	spent = 0
	for i in range(RUNS):
		if (i >= MIN_RUNS and spent > BUDGET) or spent > 3 * BUDGET:
			break
		for provider in (providers if i % 2 == 0 else tuple(reversed(providers))):
			tags = application.historians.paths(provider, line, signals)
			row['tags'] = len(tags)
			ms, rows = _timed(kind, tags, end - span, end)
			times[provider].append(ms)
			row[provider + 'Rows'] = rows
			spent += ms
	row['runs'] = len(times[providers[0]])
	for provider in providers:
		row[provider] = {'median': round(_median(times[provider]), 1), 'fastest': round(min(times[provider]), 1),
			'slowest': round(max(times[provider]), 1)}
	return row


_TIMESCALE_STORED = """SELECT hypertable_size('historian_ts.tsdb_data')
	+ COALESCE((SELECT sum(hypertable_size(format('%I.%I', materialization_hypertable_schema, materialization_hypertable_name)::regclass))
		FROM timescaledb_information.continuous_aggregates WHERE view_schema = 'historian_ts'), 0),
	(SELECT count(*) FROM historian_ts.tsdb_data)"""
# A table per month: query_to_xml() counts each of them.
_SQL_STORED = """SELECT COALESCE(sum(pg_total_relation_size(c.oid)), 0), COALESCE(sum((xpath('/row/n/text()',
		query_to_xml(format('SELECT count(*) AS n FROM %I.%I', n.nspname, c.relname), false, true, '')))[1]::text::bigint), 0)
	FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
	WHERE n.nspname = 'historian_sql' AND c.relkind = 'r' AND c.relname LIKE 'sqlt_data_%'"""


def stored():
	"""Bytes on disk (indexes, and TimescaleDB's rollups, included) and how many values they hold, counted. TimescaleDB
	holds more: the OatMill SCADA tags are stored there only. So compare the space per value, not the totals."""
	out = {}
	for provider, sql in (('Timescale', _TIMESCALE_STORED), ('SQL', _SQL_STORED)):
		row = system.db.runPrepQuery(sql, [], DB)
		out[provider] = {'bytes': int(row.getValueAt(0, 0) or 0), 'values': int(row.getValueAt(0, 1) or 0)}
	return out


def versions():
	"""What was measured, for the line under the results."""
	modules = system.util.getModules()
	found = dict((modules.getValueAt(i, 'Name'), str(modules.getValueAt(i, 'Version'))) for i in range(modules.getRowCount()))
	row = system.db.runPrepQuery("SELECT current_setting('server_version'), "
		"(SELECT extversion FROM pg_extension WHERE extname = 'timescaledb')", [], DB)
	return {'ignition': str(system.util.getVersion()).split(' ')[0], 'timescale': found.get('TimescaleDB Historian'),
		'postgres': str(row.getValueAt(0, 0)).split(' ')[0], 'timescaledb': row.getValueAt(0, 1)}


# --- one run at a time ------------------------------------------------------------------

def last():
	"""The last finished run, from REPORT_FILE."""
	try:
		modified = java.io.File(REPORT_FILE).lastModified()
		if modified != _cache['modified']:
			_cache['report'] = (system.util.jsonDecode(system.file.readFileAsString(REPORT_FILE)) or {}) if modified else {}
			_cache['modified'] = modified
	except (Exception, JavaException) as exc:
		LOG.warn('Could not read %s: %s' % (REPORT_FILE, exc))
	return _cache['report']


def running(now=None):
	return bool(_state.get('running')) and (now or _now()) - _state.get('started', 0) < STALE


def wait(now=None):
	"""Milliseconds until the benchmark may run again."""
	now = now or _now()
	return max(0, max(_state.get('finished') or 0, last().get('finished') or 0) + COOLDOWN - now)


def run():
	"""Runs every case and keeps the result; the page shows the one before until this one is complete."""
	# Until it is complete: running out of memory is no Exception.
	_state['failed'] = True
	try:
		started, results = _now(), []
		end = started - SETTLE
		for i, case in enumerate(CASES):
			_state['step'] = i
			results.append(measure(case, end))
		report = {'started': started, 'results': results, 'stored': stored(), 'versions': versions(), 'finished': _now()}
		folder = java.io.File(REPORT_FILE).getParentFile()
		folder.mkdirs()
		system.file.writeFile(REPORT_FILE, system.util.jsonEncode(report))
		_state['failed'] = False
		LOG.info('Historian benchmark: %d reads compared in %d s' % (len(results), (report['finished'] - started) // 1000))
	except (Exception, JavaException) as exc:
		LOG.warn('The historian benchmark did not finish: %s' % exc)
	finally:
		_state['finished'] = _now()
		_state['running'] = False


def _claim():
	with _lock:
		now = _now()
		if running(now) or wait(now):
			return False
		_state.update({'running': True, 'started': now, 'step': 0})
		return True


def start():
	"""Starts a run on a gateway thread, unless one is running or the last one just finished."""
	if not _claim():
		return False
	system.util.invokeAsynchronous(run, description='Historian benchmark')
	return True


def runOnce():
	"""For the first start of an empty gateway: a run on the caller's thread when there is no result yet."""
	if not last() and _claim():
		run()


# --- the page ---------------------------------------------------------------------------

def _ms(value):
	if value >= 999.5:
		return ('%.1f s' if value >= 9995 else '%.2f s') % (value / 1000.0)
	return '%.0f ms' % value if value >= 9.95 else '%.1f ms' % value


def _bytes(value):
	for unit, size in (('GB', 1024.0 ** 3), ('MB', 1024.0 ** 2)):
		if value >= size:
			return ('%.0f %s' if value >= 100 * size else '%.1f %s') % (value / size, unit)
	return '%.0f kB' % (value / 1024.0)


def _count(value):
	return '%.1f million' % (value / 1e6) if value >= 1e6 else '{:,}'.format(value)


def _times(ratio):
	return (u'%.0f\u00d7' if ratio >= 9.95 else u'%.1f\u00d7') % ratio


def _compare(ts, sql):
	"""Who needs less and how many times less, or (None, 1) within 10 %."""
	if min(ts, sql) <= 0 or max(ts, sql) / float(min(ts, sql)) < 1.1:
		return None, 1
	return ('Timescale', sql / float(ts)) if ts < sql else ('SQL', ts / float(sql))


def _verdict(ts, sql, less='faster'):
	who, ratio = _compare(ts, sql)
	return u'%s %s %s' % (NAMES[who], _times(ratio), less) if who else 'About the same'


def _bars(label, sub, values, text, top, verdict, tips=('', '')):
	"""A row of Trends/SpeedRow. Every row of a chart shares one scale: `top` is its longest bar."""
	return dict({'label': label, 'sub': sub, 'verdict': verdict, 'instanceStyle': {'classes': ''}, 'instancePosition': {}},
		**dict((name + part, value) for name, v, tip in zip(('ts', 'sql'), values, tips)
			for part, value in (('Text', text(v)), ('Pct', round(100.0 * v / top, 2) if v and top else 0), ('Tip', tip))))


def _median_of(row, provider):
	return (row.get(provider) or {}).get('median')


def _difference(row):
	ts, sql = [_median_of(row, p) for p in PROVIDERS]
	return _verdict(ts, sql) if ts and sql else ''


def _tip(row, provider):
	r = row.get(provider)
	return '%s: median %s of %d reads, from %s to %s' % (NAMES[provider], _ms(r['median']), r.get('runs') or row['runs'], _ms(r['fastest']),
		_ms(r['slowest'])) if r else '%s: not run' % NAMES[provider]


def _rows(cases, results):
	"""cases: (key in the results, label) in the order of the chart."""
	found = [(label, results[key]) for key, label in cases if key in results]
	top = max([_median_of(r, p) or 0 for _, r in found for p in PROVIDERS] or [0])
	return [_bars(label, '%s values' % _count(r['values']), [_median_of(r, p) for p in PROVIDERS],
		lambda v: 'not run' if v is None else _ms(v), top, _difference(r), [_tip(r, p) for p in PROVIDERS])
		for label, r in found]


def _and(words):
	return ' and '.join([', '.join(words[:-1])] * (len(words) > 1) + words[-1:])


def _leftOut(results):
	"""Why the SQL Historian has no bar over the longest ranges."""
	rows = [r for r in (results.get(c[0]) for c in TREND) if r and not r.get('SQL')]
	if not rows:
		return ''
	return ('Not run on the SQL Historian: %s. With PostgreSQL it loads every value of the range into the gateway\'s memory and '
		'averages them there: %s values, more than is safe on this gateway. TimescaleDB averages in the database.') % (
		_and([r['label'] for r in rows]), _and([_count(r['values']) for r in rows]))


def _same(row):
	"""Whether both returned as many values, so that the comparison is a fair one."""
	if not row:
		return ''
	ts, sql = row['TimescaleRows'], row['SQLRows']
	if ts == sql:
		return 'Both returned the same number of values for the day: {:,}.'.format(ts)
	return 'For the day TimescaleDB returned {:,} values and the SQL Historian {:,}.'.format(ts, sql)


def _tile(label, ts, sql, text, less, same):
	who, ratio = _compare(ts, sql)
	return {'label': label, 'value': _times(ratio) if who else 'Equal',
		'unit': '%s with %s' % (less, 'TimescaleDB' if who == 'Timescale' else 'the SQL Historian') if who else same,
		'text': '%s against %s' % (text(ts), text(sql)), 'instanceStyle': {'classes': ''}, 'instancePosition': {}}


def _tiles(results, size):
	tiles = []
	for key, label in (('pen-7d', '7-day trend, 1 pen'), ('trend-1d', '1-day trend, 7 pens'), ('raw-1d', 'Every stored value of a day')):
		if key in results:
			ts, sql = [results[key][p]['median'] for p in PROVIDERS]
			tiles.append(_tile(label, ts, sql, _ms, 'faster', 'as fast on both'))
	if size:
		tiles.append(_tile('Disk space per million values', size['Timescale'], size['SQL'], _bytes, 'less', 'as large in both'))
	return tiles


def _perMillion(held):
	"""Bytes per million values in both, or None where one is still empty."""
	if not held or not all(held[p]['values'] and held[p]['bytes'] for p in PROVIDERS):
		return None
	return dict((p, held[p]['bytes'] * 1e6 / held[p]['values']) for p in PROVIDERS)


def _ago(then, now):
	minutes = (now - then) // MINUTE
	if minutes < 1:
		return 'just now'
	if minutes < 60:
		return '%d minute%s ago' % (minutes, '' if minutes == 1 else 's')
	if minutes < 24 * 60:
		return '%d hour%s ago' % (minutes // 60, '' if minutes < 120 else 's')
	return 'on ' + system.date.format(system.date.fromMillis(long(then)), 'd MMMM yyyy')


def _table(report):
	groups = [(TREND, 'Trend, 7 pens, %s'), (ONE_PEN, 'Trend, 1 pen, %s'), (PENS, 'Trend, %s, 8 hours'),
		(RAW, 'Every stored value, 7 tags, %s')]
	results = dict((r['key'], r) for r in report['results'])
	rows = []
	for cases, name in groups:
		for case in cases:
			r = results.get(case[0])
			if r:
				row = {'read': name % r['label'], 'values': '{:,}'.format(r['values']), 'runs': r['runs'], 'difference': _difference(r)}
				for p in PROVIDERS:
					row[p] = _ms(r[p]['median']) if r.get(p) else 'not run'
					row[p + 'Range'] = '%s to %s' % (_ms(r[p]['fastest']), _ms(r[p]['slowest'])) if r.get(p) else ''
				rows.append(row)
	return rows


def page():
	"""Everything Trends/Speed shows, polled by the view."""
	now, report = _now(), last()
	busy, pause = running(now), wait(now)
	step = min(_state.get('step') or 0, len(CASES) - 1)
	out = {'running': busy, 'canRun': not busy and not pause, 'hasResult': bool(report), 'progress': 0, 'note': '',
		'runText': 'Run the benchmark', 'status': 'Not measured yet: press Run.',
		'tiles': [], 'trend': [], 'leftOut': '',
		'longRange': _rows([(r['key'], r['label']) for r in LONG['results']], dict((r['key'], r) for r in LONG['results'])), 'longNote': LONG['note'],
		'onePen': [], 'pens': [], 'raw': [], 'same': '', 'disk': [], 'held': '', 'table': [], 'versions': ''}
	if report:
		seconds = (report['finished'] - report['started']) // 1000
		out['status'] = 'Measured %s, in %s.' % (_ago(report['finished'], now),
			'%d s' % seconds if seconds < 60 else '%d min %d s' % (seconds // 60, seconds % 60))
	if busy:
		out['runText'] = 'Running...'
		out['progress'] = round(100.0 * step / len(CASES))
		out['status'] = 'Measuring: read %d of %d.' % (step + 1, len(CASES))
	elif pause:
		minutes = int((pause + MINUTE - 1) // MINUTE)
		out['runText'] = 'Run again in %d min' % minutes
	if _state.get('failed') and not busy:
		out['note'] = 'The last run did not finish.' + (' These are the results of the run before it.' if report else '')
	if not report:
		return out
	results = dict((r['key'], r) for r in report['results'])
	size = _perMillion(report.get('stored'))
	out['tiles'] = _tiles(results, size)
	out['trend'] = _rows([c[:2] for c in TREND], results)
	out['leftOut'] = _leftOut(results)
	out['onePen'] = _rows([c[:2] for c in ONE_PEN], results)
	out['pens'] = _rows([PENS[0][:2], ('trend-8h', '7 pens'), PENS[1][:2]], results)
	out['raw'] = _rows([c[:2] for c in RAW], results)
	out['same'] = _same(results.get('raw-1d'))
	if size:
		held = report['stored']
		out['disk'] = [_bars('Per million', 'values', [size[p] for p in PROVIDERS], _bytes, max(size.values()),
			_verdict(size['Timescale'], size['SQL'], 'smaller'))]
		out['held'] = ('TimescaleDB holds %s values in %s, its rollups included. The SQL Historian holds %s '
			'values in %s. This demo stores its SCADA tags in TimescaleDB only, so the bars compare the space per million values.') % (
			_count(held['Timescale']['values']), _bytes(held['Timescale']['bytes']),
			_count(held['SQL']['values']), _bytes(held['SQL']['bytes']))
	out['table'] = _table(report)
	v = report.get('versions') or {}
	out['versions'] = u' \u00b7 '.join('%s %s' % (name, v[key]) for key, name in (('timescale', 'TimescaleDB Historian'),
		('ignition', 'Ignition'), ('timescaledb', 'TimescaleDB'), ('postgres', 'PostgreSQL')) if v.get(key))
	return out
