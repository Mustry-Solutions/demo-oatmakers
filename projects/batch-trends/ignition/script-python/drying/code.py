"""Read-only drying records. All intervals are half-open and all clocks are UTC."""
import base64
import json
from datetime import datetime

_SIGNALS = (
    ('temperature', 'Temp/PV', u'°C', '#cc4e30'),
    ('setpoint', 'Temp/SP', u'°C', '#586984'),
    ('flow', 'AirFlow/PV', u'm³/h', '#1768c4'),
    ('humidity', 'Humidity/PV', '% RH', '#008477'),
)
_LANES = ('Step', 'Operation', 'Batch', 'Campaign')
_LEVELS = (('temperature', 'temp_hi'), ('humidity', 'rh_hi'))
# SQL supplies the rows. Keep the binding ids stable when the selected dryer changes.
_TAG_MEMBERS = dict((key, member) for key, member, unit, color in _SIGNALS)
_TAG_MEMBERS.update({
    'Step': 'Batch/Step', 'Operation': 'Batch/Operation',
    'Batch': 'Batch/Id', 'Campaign': 'Batch/Campaign',
    'temp_hi': 'Recipe/TempHi', 'rh_hi': 'Recipe/HumidityHi',
})

# The two recipe revisions apply on the run date, including for the same dryer.
_CATALOG = """
WITH recipes(recipe, product, dryer, target, airflow, peak_rh) AS (
    VALUES (1, 'Pear',  'D-02', 66, 1220, 77),
           (2, 'Apple', 'D-02', 69, 1340, 81),
           (3, 'Pear',  'D-01', 64, 1160, 78),
           (4, 'Apple', 'D-01', 68, 1280, 80)
), schedule(c, recipe, hour_offset) AS (
    -- Each dryer runs six campaigns. One hour of cleaning precedes its final campaign.
    VALUES (1,1,-6), (2,2,0), (5,1,6), (6,2,12), (9,1,18), (10,2,25),
           (3,3,-12), (4,4,-6), (7,3,0), (8,4,6), (11,3,12), (12,4,19)
), campaigns AS (
    SELECT r.*, c, TIMESTAMP '2026-11-26' + hour_offset * interval '1 hour' AS opened
    FROM recipes r JOIN schedule USING (recipe)
), runs AS (
    SELECT recipe, c, slot, 'B-'||(1000+c*10+slot) AS batch,
           opened + (slot-1)*interval '2 hours' AS started, slot AS variation
    FROM campaigns CROSS JOIN generate_series(1,3) slot
    UNION ALL
    -- Six consecutive qualification runs on each dryer, three per product.
    SELECT recipe, 0, 0, prefix||'0'||recipe,
           opened - interval '12 hours' + variation * interval '2 hours', variation
    FROM campaigns CROSS JOIN (VALUES ('G-',0), ('Q-',1), ('T-',2)) AS trials(prefix,variation)
    WHERE c <= 4
), history AS (
    SELECT r.*, product, dryer, target, airflow, peak_rh,
           started + interval '2 hours' AS ended,
           lead(started) OVER (PARTITION BY dryer ORDER BY started) AS next_start,
           rev, target + margin AS temp_hi, peak_rh + margin AS rh_hi,
           first_value(batch) OVER sequence AS golden,
           lag(batch,1) OVER sequence AS prior, lag(batch,2) OVER sequence AS older
    FROM runs r JOIN recipes USING (recipe) JOIN (VALUES
        (1, TIMESTAMP '2026-11-01', TIMESTAMP '2026-11-26', 5),
        (2, TIMESTAMP '2026-11-26', TIMESTAMP '2026-12-10', 3)
    ) AS limits(rev, valid_from, valid_to, margin)
    ON started >= valid_from AND started < valid_to
    WINDOW sequence AS (PARTITION BY recipe ORDER BY started)
)
"""

_BATCHES = """
SELECT batch, c, slot, product, dryer, rev, temp_hi, rh_hi, golden, prior, older,
       (extract(epoch FROM started)*1000)::bigint AS ms,
       (extract(epoch FROM ended)*1000)::bigint AS finish
FROM history WHERE dryer = (SELECT dryer FROM campaigns WHERE c = ?) ORDER BY started
"""

_EVENTS = """
, intervals AS (
    SELECT batch, lane, label, t0, t1 FROM history
    CROSS JOIN LATERAL (VALUES
        -- Repeat the active campaign at each batch start for a standalone export.
        ('Campaign', CASE WHEN c=0 THEN 'Qualification' ELSE 'C-'||lpad(c::text,2,'0')||' / '||product END, started,
            CASE WHEN c=0 THEN ended ELSE ended + (3-slot)*interval '2 hours' END),
        ('Batch', batch, started, ended),
        ('Operation', 'Condition', started, started + interval '20 minutes'),
        ('Operation', 'Dry', started + interval '20 minutes', started + interval '100 minutes'),
        ('Operation', 'Finish', started + interval '100 minutes', ended),
        ('Step', 'Preheat', started, started + interval '12 minutes'),
        ('Step', 'Load', started + interval '12 minutes', started + interval '20 minutes'),
        ('Step', 'Evaporate', started + interval '20 minutes', started + interval '65 minutes'),
        ('Step', 'Taper', started + interval '65 minutes', started + interval '100 minutes'),
        ('Step', 'Cool', started + interval '100 minutes', started + interval '115 minutes'),
        ('Step', 'Unload', started + interval '115 minutes', ended)
    ) AS periods(lane,label,t0,t1)
    WHERE batch = ANY(string_to_array(?, ','))
    UNION ALL
    SELECT batch, lane, label, ended, next_start FROM history
    CROSS JOIN (VALUES ('Step','Wash'), ('Operation','Cleaning'),
                       ('Batch','Idle'), ('Campaign','Changeover')) AS stop(lane,label)
    WHERE dryer = ? AND next_start > ended
      AND extract(epoch FROM next_start)*1000 > ? AND extract(epoch FROM ended)*1000 < ?
), events AS (
    SELECT batch, lane, edge, stamp, CASE WHEN edge = 0 THEN 'End' ELSE label END AS state
    FROM intervals CROSS JOIN LATERAL (VALUES (0,t1),(1,t0)) edges(edge,stamp)
)
SELECT batch, lane, state, edge, (extract(epoch FROM stamp)*1000)::bigint AS ms
FROM events ORDER BY stamp, edge
"""

_SAMPLES = """
, trace AS (
    SELECT batch, target, airflow, peak_rh, variation AS v, c*0.84 AS phase, i/2.0::float8 AS m,
           (extract(epoch FROM started)*1000)::bigint + i*30000 AS ms
    FROM history CROSS JOIN generate_series(0,239) i
    WHERE batch = ANY(string_to_array(?, ','))
), profile AS (
    SELECT *, least(1, m/12.0, greatest(0,(115-m)/15.0)) AS ramp,
           exp(-least(80,power((m-58)/6,2))) AS surge, greatest(0,m-20) AS drying
    FROM trace
)
SELECT batch, ms,
    23 + (target-23)*ramp + 0.62*sin(m*0.68+v) + 0.22*sin(m*2.7+phase)
       - (5+v)*exp(-least(80,power((m-15)/3,2))) + (v*v)*surge AS temperature,
    24 + (target-24)*ramp AS setpoint,
    airflow*(0.24 + 0.76*ramp - 0.016*v + 0.012*sin(m*0.55+v) + 0.009*cos(m*2.8+phase)
       - v*0.055*surge - 0.12*exp(-least(80,power((m-15)/4,2)))) AS flow,
    26 + (peak_rh-26)*least(1,greatest(0,(m-12)/8))*exp(-drying/(34+3*v))
       + 0.85*sin(m*0.48+v) + 0.24*cos(m*1.72+phase) + 2*v*exp(-least(80,power((m-20)/3,2)))
       + 3*v*surge AS humidity
FROM profile ORDER BY ms
"""


def _query(sql, args):
    # Both historian and application connections exist. Use the demo application pool.
    pools = system.db.getConnections()
    pool, = [r['Name'] for r in pools if r['Name'].endswith('Demo')]
    return system.db.runPrepQuery(sql, args, pool)


def _clock(ms, fmt='%H:%M'):
    return datetime.utcfromtimestamp(ms / 1000.0).strftime(fmt)


def campaigns():
    rows = _query(_CATALOG + """
        SELECT c, product, dryer, to_char(opened,'DD Mon') AS day
        FROM campaigns ORDER BY dryer, opened
    """, [])
    return [{'value': r['c'], 'label': u"C-%02d   /   %s   /   %s   /   %s" %
             (r['c'], r['product'], r['dryer'], r['day'])} for r in rows]


def _lanes(sources, dryer, start, end):
    lanes = dict((name, []) for name in _LANES)
    for row in _query(_CATALOG + _EVENTS, [sources, dryer, start, end]):
        lane, stamp, state = row['lane'], long(row['ms']), row['state']
        points = lanes[lane]
        # At coincident ends and starts the next state wins. Keep the final end.
        if points and points[-1][0] == stamp:
            points.pop()
        points.append([stamp, state])
    pens = {}
    colors = {'Preheat': '#c68336', 'Load': '#7286a0', 'Evaporate': '#087f80',
              'Taper': '#3869a8', 'Cool': '#6578b6', 'Unload': '#7286a0',
              'Condition': '#937148', 'Dry': '#306a7f', 'Finish': '#596796',
              'Changeover': '#916a3e', 'Cleaning': '#916a3e', 'Idle': '#97a3ad',
              'Wash': '#997140', 'End': '#a5b2bf'}
    for _, state in lanes['Campaign']:
        if state.endswith('Pear'):
            colors[state] = '#267563'
        elif state.endswith('Apple'):
            colors[state] = '#685796'
    for _, state in lanes['Batch']:
        if state.startswith('B-'):
            colors[state] = {'1': '#466b85', '2': '#35506c', '3': '#59758d'}[state[-1]]
    for name in _LANES:
        pens[name] = dict(data=lanes[name],
                         states=dict((v, {'label': v, 'color': colors.get(v, '#526681')})
                                     for t, v in lanes[name]))
    return pens


def _quick(label, start, end):
    return {'label': label, 'from': _clock(start, '%Y-%m-%d %H:%M'), 'to': _clock(end, '%Y-%m-%d %H:%M')}


def _period(start, end):
    clock = '%H:%M:%S' if start % 60000 or end % 60000 else '%H:%M'
    end_fmt = clock if _clock(start, '%Y%m%d') == _clock(end, '%Y%m%d') else '%d %b ' + clock
    return _clock(start, '%d %b ' + clock) + ' - ' + _clock(end, end_fmt) + ' UTC'


def _duration(ms):
    minutes, seconds = divmod(ms // 1000, 60)
    if not minutes and seconds:
        return '%d s' % seconds
    return '%d min' % minutes if not seconds else '%d min %d s' % (minutes, seconds)


def _excursion(samples, key, limit):
    above = [r['ms'] for r in samples if r[key] > limit]
    events = sum(i == 0 or t - above[i-1] > 30000 for i, t in enumerate(above))
    return {'duration': _duration(len(above)*30000), 'events': events, 'peak': max(r[key] for r in samples),
            'start': above[0] if above else None, 'end': above[-1]+30000 if above else None}


def load(campaign, slot, golden, previous, older):
    history = list(_query(_CATALOG + _BATCHES, [campaign]))
    batches = dict((r['batch'], r) for r in history)
    rows = [r for r in history if r['c'] == campaign]
    run = rows[slot-1]
    start, end = long(run['ms']), long(run['finish'])
    choices = [('golden', golden), ('prior', previous), ('older', older)]
    references = [run[key] for key, enabled in choices if enabled]
    production = [r for r in history if r['c']]
    ranges = {'batch': [start, end], 'campaign': [rows[0]['ms'], rows[-1]['finish']],
              'dryer': [production[0]['ms'], production[-1]['finish']]}
    operations = []
    for row in _query(_CATALOG + _EVENTS, [run['batch'], run['dryer'], start, end]):
        if row['lane'] != 'Operation':
            continue
        if row['edge']:
            name, at = row['state'], row['ms']
        else:
            ranges['op%d' % len(operations)] = [at, row['ms']]
            operations.append(u'%-10s %s - %s' % (name, _clock(at), _clock(row['ms'])))

    samples = dict((r['batch'], []) for r in rows)
    for key, _ in choices:
        samples[run[key]] = []
    for row in _query(_CATALOG + _SAMPLES, [','.join(samples)]):
        point = dict((k, round(float(row[k]), 2)) for k in ('temperature', 'setpoint', 'flow', 'humidity'))
        point['ms'] = long(row['ms'])
        samples[row['batch']].append(point)
    heat = dict((k, _excursion(points, 'temperature', batches[k]['temp_hi'])) for k, points in samples.items())
    points = samples[run['batch']]

    def summary(key, stats, limit, unit):
        label = u"%s above %d %s   /   Peak %.2f" % (stats['duration'], limit, unit, stats['peak'])
        if stats['start'] is not None:
            ranges[key] = [max(start, stats['start']-240000), min(end, stats['end']+240000)]
            if stats['events'] > 1:
                label = u"%s total above %d %s   /   %d events   /   Peak %.2f   ↗" % (
                    stats['duration'], limit, unit, stats['events'], stats['peak'])
            else:
                label += u"   /   %s - %s   ↗" % (_clock(stats['start'], '%H:%M:%S'), _clock(stats['end'], '%H:%M:%S'))
        return label

    def reference(key, title):
        name = run[key]
        batch = batches[name]
        return u"%s  %s    /    %s\n%.2f °C peak   /   %s above %d °C" % (
            title, name, _clock(batch['ms'], '%d %b %H:%M'), heat[name]['peak'],
            heat[name]['duration'], batch['temp_hi'])

    hot = summary('hot', heat[run['batch']], run['temp_hi'], u'°C')
    humid = summary('humid', _excursion(points, 'humidity', run['rh_hi']), run['rh_hi'], '% RH')
    styles = dict((key, 'BtLine%d' % (references.index(run[key])+1) if enabled else '')
                  for key, enabled in choices)
    return {
        'examples': _examples(ranges, run, batches[run['golden']]),
        'styles': styles,
        'heading': u"%s   /   %s   /   %s" % (run['batch'], run['product'], run['dryer']),
        'batch': run['batch'], 'campaignTime': _period(*ranges['campaign']),
        'batchLabel': u"Batches     /     Time above %d °C" % run['temp_hi'],
        'batches': [u"%s   %s - %s   %s" % (r['batch'], _clock(r['ms']), _clock(r['finish']),
                                               heat[r['batch']]['duration']) for r in rows],
        'operations': operations, 'ranges': ranges,
        'points': points, 'times': [{'label': _clock(p['ms'], '%H:%M:%S'), 'value': i}
                                   for i, p in enumerate(points)],
        'offsets': [start - long(batches[k]['ms']) for k in references],
        'quick': [_quick(label, *ranges[key]) for key, label in
                  (('batch', 'Selected batch'), ('campaign', 'Full campaign'), ('dryer', 'Dryer history'))],
        'timeline': {'dryer': run['dryer'], 'references': references, 'start': start, 'end': end,
                     'ranges': ranges, 'runs': [dict((k, r[k]) for k in ('batch', 'ms', 'finish', 'temp_hi', 'rh_hi'))
                                                 for r in history]},
        'gold': reference('golden', 'Golden'), 'prior': reference('prior', 'Previous'),
        'older': reference('older', 'Earlier'),
        'limits': u"%s   /   Recipe v%d" % (run['batch'], run['rev']),
        'hot': hot, 'humid': humid, 'hasHot': 'hot' in ranges, 'hasHumid': 'humid' in ranges
    }


def _examples(ranges, run, golden):
    # PCU links carry chart pen ids. A bound pen's own limits only accept numbers,
    # and a condition defined through props.view.inputs can only add tag paths.
    pens = [dict(id='p%d' % i, kind='bound', ref=key, color=color)
            for i, (key, name, unit, color) in enumerate(_SIGNALS, 1)]
    pens.extend(dict(id='p%d' % i, kind='bound', ref=key, line='step')
                for i, key in enumerate(_LANES, len(pens)+1))
    ids = dict((p['ref'], p) for p in pens)
    for i, (signal, key) in enumerate(_LEVELS, len(pens)+1):
        pen = dict(id='p%d' % i, kind='bound', ref=key, visible=False, line='step')
        pens.append(pen)
        ids[signal]['limits'] = dict(draw='both', pens={'hi': pen['id']})

    def link(scope, **options):
        start, end = ranges[scope]
        chart = dict(options, pens=pens, start=start, end=end, stacked=True)
        return '#pcu=1.' + base64.urlsafe_b64encode(json.dumps(chart).encode('utf-8')).decode('ascii').rstrip('=')

    # Range includes both endpoints. Start with the same samples as Measure A/B.
    limits = link('dryer', brushes=[dict(start=run['ms'] + 50*60000, end=run['ms'] + 70*60000)])
    pens.append(dict(id='k1', kind='cond', name='Drying', expr='{Operation} = "Dry"',
                     inputs=[dict(name='Operation', pen=ids['Operation']['id'])]))
    # Apply the same operation offsets to the earlier qualification run.
    offset = run['ms'] - golden['ms']
    start, end = ranges['op1']
    reference = dict(name='Golden ' + golden['batch'], start=start-offset, end=end-offset)
    capsule = link('campaign', view=dict(mode='capsule', cond='k1',
                   pick={'starts': [start]}, refs=[reference]))
    return dict(limits=limits, capsule=capsule)


def focus(view, target, slot=None):
    if slot is not None:
        view.custom.slot = slot
    view.custom.target = target
    # Alternate equivalent ranges so clicking the same button also resets a manual zoom.
    view.custom.recenter = not view.custom.recenter


def toggle(view, key):
    # A paused overlay stays selected when clicked to return to the batch.
    enabled = getattr(view.custom, key)
    if not view.custom.plot.focused:
        focus(view, 'batch')
        if enabled:
            return
    setattr(view.custom, key, not enabled)


def requested_range(value):
    ranges = value['ranges']
    target = value['target']
    start, end = ranges[target] if target in ranges else ranges['batch']
    if value['recenter']:
        return {'from': _clock(start, '%Y-%m-%d %H:%M:%S'), 'to': _clock(end, '%Y-%m-%d %H:%M:%S')}
    return {'start': start, 'end': end}


def measure(value):
    # The chart's native brush is independent. Include both explicitly chosen readings.
    points = value['points']
    a, b = int(value['a']), int(value['b'])
    span = points[min(a, b):max(a, b)+1]
    rows = []
    for key, name, unit, color in _SIGNALS:
        label = u'%s (%s)' % (name, unit)
        series = [p[key] for p in span]
        first, last = points[a][key], points[b][key]
        rows.append({'Signal': label, 'A': '%.2f' % first, 'B': '%.2f' % last,
                     'B - A': '%+.2f' % (last-first), 'Min': '%.2f' % min(series),
                     'Max': '%.2f' % max(series), 'Mean': '%.2f' % (sum(series)/len(series)),
                     'Count': len(series)})
    return {'rows': rows, 'duration': _duration(span[-1]['ms']-span[0]['ms']),
            'markers': [{'time': points[i]['ms'], 'text': label, 'color': '#00675f'}
                        for i, label in ((a, 'A'), (b, 'B'))]}


def plot(window):
    """Read the runs intersecting the chart, independently of the selected batch."""
    timeline = window['timeline']
    start = long(window['start'] or timeline['start'])
    end = long(window['end'] or timeline['end'])
    focused = timeline['start'] <= start < end <= timeline['end']
    visible = [r for r in timeline['runs'] if r['ms'] < end and r['finish'] > start]
    names = [r['batch'] for r in visible]
    # dataStart also covers comparisons and named periods pinned in Capsule Time.
    earliest = min(start, long(window['dataStart'] or start))
    runs = [r for r in timeline['runs'] if r['ms'] < end and r['finish'] > earliest]
    sources = ','.join(r['batch'] for r in runs)
    pens = dict((key, {'data': []}) for key, name, unit, color in _SIGNALS)
    count = 0
    for row in _query(_CATALOG + _SAMPLES, [sources]):
        stamp = long(row['ms'])
        count += start <= stamp < end
        for key in pens:
            pens[key]['data'].append([stamp, round(float(row[key]), 2)])

    lanes = _lanes(sources, timeline['dryer'], earliest, end)
    operations = lanes['Operation']['data']
    cleaning = any(state == 'Cleaning' and t < end and operations[i+1][0] > start
                   for i, (t, state) in enumerate(operations[:-1]))
    pens.update(lanes)
    limits = set((r['temp_hi'], r['rh_hi']) for r in visible)
    for signal, key in _LEVELS:
        # Keep the ordinary batch's numeric fallback. The example links use
        # these stepped pens instead, with no level during a stop or after a run.
        if len(limits) == 1 and not cleaning and visible[0]['ms'] <= start and end <= visible[-1]['finish']:
            pens[signal]['limits'] = dict(hi=visible[0][key], draw='both')
        else:
            pens[signal]['limits'] = {}
        steps = []
        for i, run in enumerate(runs):
            steps.append([run['ms'], run[key]])
            if i+1 == len(runs) or run['finish'] < runs[i+1]['ms']:
                steps.append([run['finish'], None])
        pens[key] = {'data': steps}
    for key, pen in pens.items():
        pen['name'] = '[default]Drying/%s/%s' % (timeline['dryer'], _TAG_MEMBERS[key])
    scope = next((k for k, pair in timeline['ranges'].items() if pair[0] == start and pair[1] == end), 'custom')
    paused = bool(timeline['references']) and not focused
    if focused:
        heading = visible[0]['batch']
        caption = 'Drag with Range for Count and Beyond. Click, then Ctrl+click for two pins. Measure A/B uses exact samples.'
        if timeline['references']:
            starts = dict((r['batch'], r['ms']) for r in timeline['runs'])
            caption = 'Overlay starts (UTC)     ' + '     /     '.join(
                '%s at %s' % (name, _clock(starts[name] + start - timeline['start'], '%d %b %H:%M:%S'))
                for name in timeline['references'])
    elif not visible:
        heading = 'Cleaning' if cleaning else 'No production'
        caption = 'No production in this range. Choose Batch to return.'
    else:
        heading = names[0] if len(visible) == 1 else '%d batches' % len(visible)
        caption = 'Select a batch to inspect its operations and compare from the start.'
        if cleaning:
            caption = 'Includes a 1 h cleaning stop.   ' + caption
        if len(limits) > 1:
            caption = 'Use Recipe limits + Range to see limits by batch.   ' + caption
    if paused:
        caption = ('Includes a 1 h cleaning stop.   ' if cleaning else '') + 'Comparison paused. Choose Batch to resume.'
    return {'pens': pens, 'start': earliest, 'end': end, 'count': '%d points per signal in view' % count, 'caption': caption,
            'focused': focused, 'scope': scope, 'paused': paused, 'period': _period(start, end),
            'heading': heading + '   /   ' + timeline['dryer']}


def comparisons(window):
    offsets = window['offsets']
    if not window['focused'] or not offsets or not window['start']:
        return []
    times = [long(window['start']) - long(offset) for offset in offsets]
    # On a reconnect the chart can apply compareTo before restoring its range.
    # Reissue the same instants as ISO text when its read starts too early.
    if window['earliest'] and long(window['earliest']) < min(times):
        return [_clock(t, '%Y-%m-%dT%H:%M:%S') + ('.%03dZ' % (t % 1000)) for t in times]
    return times
