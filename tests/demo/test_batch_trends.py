"""Check the SQL-backed chart examples with the local demo's PostgreSQL container."""
import base64
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def stack_name():
    """The compose project, like scripts/lib.sh: environment, then .env, then the default."""
    if os.environ.get('COMPOSE_PROJECT_NAME'):
        return os.environ['COMPOSE_PROJECT_NAME']
    env = ROOT / '.env'
    for line in env.read_text().splitlines() if env.exists() else []:
        key, _, value = line.strip().partition('=')
        if key == 'COMPOSE_PROJECT_NAME' and value.strip('"\''):
            return value.strip('"\'')
    return 'oatmakers'


CONTAINER = os.environ.get('DEMO_TEST_CONTAINER', stack_name() + '-postgres')
PSQL = ['docker', 'exec', '-i', CONTAINER, 'psql', '-U', 'ignition'] if CONTAINER else ['psql']
drying = {'long': int}
exec((ROOT / 'projects/batch-trends/ignition/script-python/drying/code.py').read_text(), drying)


def query(sql, args):
    # The demo queries are self-contained CTEs. Let psql quote each parameter.
    params = []
    for i, arg in enumerate(args):
        sql = sql.replace('?', ":'p%d'" % i, 1)
        params.extend(['-v', 'p%d=%s' % (i, arg)])
    result = subprocess.check_output(PSQL + ['-XAt', '-v', 'ON_ERROR_STOP=1'] + params,
                                     input='SELECT json_agg(q) FROM (' + sql + ') q;', text=True)
    return json.loads(result) or []


def chart(link):
    assert link.startswith('#pcu=1.')
    return json.loads(base64.urlsafe_b64decode(link.split('.')[1] + '==='))


def plot(data, scope, earliest=None):
    start, end = data['ranges'][scope]
    result = drying['plot'](dict(timeline=data['timeline'], start=start, end=end, dataStart=earliest))
    assert result['start'] == (earliest or start) and result['end'] == end
    return result['pens']


drying['_query'] = query
data = drying['load'](5, 3, True, True, False)
assert data['batch'] == 'B-1053' and data['timeline']['references'] == ['G-01', 'B-1052']
history = plot(data, 'dryer')
limits = chart(data['examples']['limits'])
by_id = {p['id']: p['ref'] for p in limits['pens']}
# The chart must know the pen ids before SQL returns or its first link can save an empty chart.
view_file = ROOT / 'projects/batch-trends/com.inductiveautomation.perspective/views/Analysis/view.json'
workspace = json.loads(view_file.read_text())['root']['children'][1]
trend = next(c for c in workspace['children'] if c['meta']['name'] == 'Trend')
assert 'props.boundPens' not in trend['propConfig']
definitions = {}
for i, pen in enumerate(trend['props']['boundPens']):
    definitions[pen['id']] = pen
    for field in ('name', 'data', 'start', 'end'):
        path = trend['propConfig']['props.boundPens[%d].%s' % (i, field)]['binding']['config']['path']
        assert path == 'view.custom.plot.' + ('pens.%s.%s' % (pen['id'], field) if field in ('name', 'data') else field)
assert set(definitions) == set(history) == set(by_id.values())
# The chart follows the equipment even when a link keeps the same pen references.
for dryer, series in [('D-02', history), ('D-01', plot(drying['load'](3, 1, False, False, False), 'batch'))]:
    prefix = '[default]Drying/%s/' % dryer
    names = [series[key]['name'] for key in definitions]
    assert len(set(names)) == 10
    assert all(name.startswith(prefix) and not any(c.isspace() for c in name) for name in names)
    assert series['temperature']['name'] == prefix + 'Temp/PV'
    assert series['setpoint']['name'] == prefix + 'Temp/SP'
    assert series['flow']['name'] == prefix + 'AirFlow/PV'
levels = {p['ref']: by_id[p['limits']['pens']['hi']] for p in limits['pens'] if 'limits' in p}
assert levels == {'temperature': 'temp_hi', 'humidity': 'rh_hi'}
for signal, level in levels.items():
    assert definitions[level]['unit'] == definitions[signal]['unit']
    assert not definitions[level]['visible']
steps = history['temp_hi']['data']
assert [v for t, v in steps] == [71]*3 + [72]*3 + [69]*3 + [72]*3 + [69]*3 + [None] + [72]*3 + [None]
assert steps[16][0] - steps[15][0] == 3600000
brush, = limits['brushes']
assert [brush['start'], brush['end']] == [data['points'][i]['ms'] for i in (100, 140)]
assert sum(brush['start'] <= t <= brush['end'] for t, v in history['temperature']['data']) == 41

capsule = chart(data['examples']['capsule'])
view = capsule['view']
condition = next(p for p in capsule['pens'] if p['id'] == view['cond'])
assert view['mode'] == 'capsule' and condition['expr'] == '{Operation} = "Dry"'
assert by_id[condition['inputs'][0]['pen']] == 'Operation'
ref, = view['refs']
assert ref['name'] == 'Golden G-01'
pens = plot(data, 'campaign', ref['start'])
assert [ref['start'], 'Dry'] in pens['Operation']['data']
assert [ref['end'], 'Finish'] in pens['Operation']['data']
assert sum(ref['start'] <= t < ref['end'] for t, v in pens['temperature']['data']) == 160
start, end = data['ranges']['op1']
assert view['pick']['starts'] == [start]
times = drying['comparisons'](dict(focused=True, offsets=data['offsets'], start=start, earliest=None))
assert times[0] == ref['start']
zoom = plot(data, 'op1', min(times))
for at in times + [start]:
    assert sum(at <= t < at+end-start for t, v in zoom['temperature']['data']) == 160
print('PASS recipe levels, cleaning gap, brush, named Dry period and zoomed comparisons')
