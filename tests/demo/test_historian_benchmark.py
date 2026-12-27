"""Checks of application.historianBenchmark, the benchmark behind Trends/Speed, without a gateway.

The module is Jython. It runs here with stand-ins for the Ignition `system` library, the Java
classes it imports and the two historians.
"""
import json
import os
import sys
import tempfile
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / 'projects/oatmakers'
SOURCE = PROJECT / 'ignition/script-python/application/historianBenchmark/code.py'
DAY = 86400000

clock = {'ms': 1798300000000, 'nanos': 0}
reads, threads, globals_ = [], [], {}
speed = {'fails': False, 'SQL': lambda span, kind, tags: 20 + span / DAY * 100, 'Timescale': lambda span, kind, tags: 40}


class File:
    def __init__(self, path):
        self.path = str(path)

    def lastModified(self):
        return int(os.stat(self.path).st_mtime_ns) if os.path.exists(self.path) else 0

    def getParentFile(self):
        return File(Path(self.path).parent)

    def mkdirs(self):
        Path(self.path).mkdir(parents=True, exist_ok=True)


class Data:
    def __init__(self, rows):
        self.rows = rows

    def getRowCount(self):
        return len(self.rows) if isinstance(self.rows, list) else self.rows

    def getValueAt(self, row, column):
        value = self.rows[row]
        return value[column] if isinstance(value, dict) else value[column]


def read(kind, tags, start, end):
    provider = 'SQL' if '/SQL/' in tags[0] else 'Timescale'
    if speed['fails']:
        raise Exception('no database')
    ms = speed[provider](end - start, kind, tags)
    clock['nanos'] += int(ms * 1e6)
    clock['ms'] += int(ms)
    reads.append({'provider': provider, 'kind': kind, 'span': end - start, 'tags': len(tags)})
    if kind == 'raw' or provider == 'SQL':
        assert len(tags) * (end - start) / 1000 <= 650000, 'a read would bring too many values into the gateway'
    return Data(1000 if kind == 'trend' else int((end - start) / 1000))


def query(sql, args, database):
    assert database == 'OatmakersDemo'
    if 'tag_path' in sql:
        assert args[2].startswith('Historians/Timescale/Line1/Temperature')
        return Data([[(args[1] - args[0]) // 1000 * len(args[2].split(','))]])
    if 'hypertable_size' in sql:
        return Data([[300 * 1024 ** 2, 30000000]])
    if 'pg_total_relation_size' in sql:
        return Data([[3000 * 1024 ** 2, 30000000]])
    return Data([['17.11 (Alpine)', '2.30.2']])


logger = SimpleNamespace(warn=lambda *a: None, info=lambda *a: None)
system = SimpleNamespace(
    db=SimpleNamespace(runPrepQuery=query),
    date=SimpleNamespace(now=lambda: clock['ms'], toMillis=lambda d: d, fromMillis=lambda ms: ms, format=lambda d, f: '26 December 2026'),
    file=SimpleNamespace(readFileAsString=lambda p: Path(p).read_text(), writeFile=lambda p, text: Path(p).write_text(text)),
    historian=SimpleNamespace(
        queryRawPoints=lambda tags, start, end: read('raw', tags, start, end),
        queryAggregatedPoints=lambda tags, start, end, aggregates, returnSize: read('trend', tags, start, end)),
    util=SimpleNamespace(getLogger=lambda name: logger, getGlobals=lambda: globals_, jsonEncode=json.dumps, jsonDecode=json.loads,
        getVersion=lambda: '8.3.8 (b2026071409)', getModules=lambda: Data([{'Name': 'TimescaleDB Historian', 'Version': '1.0.25.2'}]),
        invokeAsynchronous=lambda fn, description: threads.append(fn)))
signals = ('Temperature', 'Moisture', 'Pressure', 'Throughput', 'GoodThroughput', 'Power', 'State')
historians = SimpleNamespace(paths=lambda provider, line=None, only=None: [
    '[default]Historians/%s/Line%d/%s' % (provider, n, s) for n in ([line] if line else (1, 2, 3)) for s in signals if only is None or s in only])
java = types.ModuleType('java')
java.lang = types.ModuleType('java.lang')
java.lang.Exception = type('JavaException', (Exception,), {})
java.lang.System = SimpleNamespace(nanoTime=lambda: clock['nanos'])
java.io = types.ModuleType('java.io')
java.io.File = File
java.util = types.ModuleType('java.util')
java.util.Date = lambda ms: ms
sys.modules.update({'java': java, 'java.lang': java.lang, 'java.io': java.io, 'java.util': java.util})


def load():
    module = types.ModuleType('benchmark')
    module.__dict__.update({'system': system, 'application': SimpleNamespace(historians=historians), 'long': int})
    exec(compile(SOURCE.read_text(encoding='utf-8'), 'benchmark', 'exec'), module.__dict__)
    module.REPORT_FILE = REPORT
    return module


REPORT = str(Path(tempfile.mkdtemp()) / 'local/historian-benchmark.json')
bench = load()


def check(ok, message):
    assert ok, message
    print('PASS', message)


# What a visitor can start.
check(all(bench.fits(c, 'Timescale') for c in bench.CASES), 'TimescaleDB runs every case')
check([c[0] for c in bench.CASES if not bench.fits(c, 'SQL')] == ['trend-7d', 'trend-30d', 'trend-90d'], 'the SQL Historian is spared the trends that would fill the gateway\'s memory')
check(len({c[0] for c in bench.CASES}) == len(bench.CASES), 'every case has its own key')

empty = bench.page()
check(empty['canRun'] and not empty['hasResult'] and empty['tiles'] == [] and 'Not measured' in empty['status'], 'without a result the page says so and offers a run')
check(bench.start() and len(threads) == 1, 'a run starts on a thread')
check(not bench.start() and len(threads) == 1, 'a second visitor does not start another')
check(load().page()['running'], 'a project scan during the run does not forget it')
busy = bench.page()
check(busy['running'] and not busy['canRun'] and busy['status'] == 'Measuring: read 1 of %d.' % len(bench.CASES), 'the page shows where the run is')
threads.pop()()
counts = {p: sum(r['provider'] == p for r in reads) for p in bench.PROVIDERS}
check(counts == {'Timescale': 70, 'SQL': 55}, 'every other read runs on both')
first = [r['provider'] for r in reads[:4]]
check(first == ['Timescale', 'SQL', 'SQL', 'Timescale'], 'and take turns at going first')

page = bench.page()
json.dumps(page)
check(not page['running'] and not page['canRun'] and page['runText'] == 'Run again in 10 min', 'after a run the next one has to wait')
check(not bench.start(), 'also when the button is not used')
check([r['label'] for r in page['trend']] == ['1 hour', '8 hours', '1 day', '7 days', '30 days', '90 days'], 'the trend chart has a row for every range')
check([r['label'] for r in page['pens']] == ['1 pen', '7 pens', '21 pens'], 'the pens chart has 1, 7 and 21 pens')
check(max(r['sqlPct'] for r in page['trend']) == 100, 'the longest bar of a chart sets its scale')
last = page['onePen'][-1]
check(last['sqlText'] == '720 ms' and last['tsText'] == '40 ms' and last['verdict'] == u'TimescaleDB 18\u00d7 faster', 'a row says who is faster and by how much')
check(page['trend'][0]['verdict'] == u'SQL Historian 1.7\u00d7 faster', 'also when that is the SQL Historian')
month = page['trend'][-1]
check(month['sqlText'] == 'not run' and month['sqlPct'] == 0 and month['verdict'] == '', 'a read left out has no bar and no verdict')
check('7 days, 30 days and 90 days' in page['leftOut'] and '4.2 million, 18.1 million and 54.4 million values' in page['leftOut'], 'and the page says why')
check(bench._and(['a']) == 'a' and bench._and(['a', 'b']) == 'a and b', 'also when it is one range, or two')
check(len(page['tiles']) == 4 and page['tiles'][-1]['value'] == u'10\u00d7' and page['disk'][0]['tsText'] == '10.0 MB', 'disk space is compared per value held')
check(len(page['table']) == len(bench.CASES), 'the table has every read')
check(page['same'].endswith('the day: 86,400.') and 'and the SQL Historian 9.' in bench._same({'TimescaleRows': 5, 'SQLRows': 9}), 'the page says whether both returned the same values')
check(page['versions'].startswith('TimescaleDB Historian 1.0.25.2') and 'Ignition 8.3.8 ' in page['versions'] and 'PostgreSQL 17.11' in page['versions'], 'the versions are those of the run')
params = json.loads((PROJECT / 'com.inductiveautomation.perspective/views/Trends/SpeedRow/view.json').read_text())['params']
check(set(last) - {'instanceStyle', 'instancePosition'} == set(params), 'a row has the parameters of Trends/SpeedRow')

# Months and years: measured once, elsewhere, and shown from the start.
years = page['longRange']
check(years == empty['longRange'] and [r['label'] for r in years][-2:] == ['1 year', '5 years'], 'the long ranges are there before any run')
check(all(r['verdict'].startswith('TimescaleDB') for r in years[:-1]) and years[-1]['sqlText'] == 'not run', 'the SQL Historian has no bar over 5 years')
check(all(r['median'] >= r['fastest'] and r['median'] <= r['slowest'] for row in bench.LONG['results'] for r in (row.get('Timescale'), row.get('SQL')) if r), 'every median lies between its fastest and slowest read')
check(page['longNote'] and not [r for r in page['table'] if 'year' in r['read']], 'and the table of this gateway\'s run leaves them out')
view = json.loads((PROJECT / 'com.inductiveautomation.perspective/views/Trends/Speed/view.json').read_text())
check(set(view['custom']['page']) == set(page), 'the view starts with every value the page needs')

clock['ms'] += bench.COOLDOWN
check(bench.page()['canRun'], 'ten minutes later it may run again')
speed['fails'] = True
check(bench.start(), 'a run that fails starts')
threads.pop()()
failed = bench.page()
check('did not finish' in failed['note'] and 'no database' not in json.dumps(failed) and failed['trend'] == page['trend'], 'keeps the results before it, and does not show the error to visitors')
speed['fails'] = False
clock['ms'] += bench.COOLDOWN
bench.start()
bench.measure, keep = (lambda case, end: (_ for _ in ()).throw(KeyboardInterrupt())), bench.measure
try:
    threads.pop()()
except KeyboardInterrupt:
    pass
bench.measure = keep
check('did not finish' in bench.page()['note'] and not bench.page()['running'], 'also when it ends without an Exception, as out of memory does')

# A slow historian is asked less often.
clock['ms'] += bench.COOLDOWN
speed['SQL'] = lambda span, kind, tags: 6000 if span > DAY else 20
bench.start()
threads.pop()()
runs = {r['key']: r['runs'] for r in bench.last()['results']}
check(runs['trend-1h'] == 5 and runs['pen-7d'] == 3, 'a slow read is repeated three times, a quick one five')
speed['SQL'] = lambda span, kind, tags: 60000
reads.clear()
check(bench.measure(bench.CASES[0], clock['ms'])['runs'] == 1 and len(reads) == 2, 'and a very slow one is not repeated')
