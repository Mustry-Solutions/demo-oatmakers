"""Read-only drying records. All intervals are half-open and all clocks are UTC."""
from datetime import datetime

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
    lanes = dict((name, []) for name in ('Step', 'Operation', 'Batch', 'Campaign'))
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
    for name in ('Step', 'Operation', 'Batch', 'Campaign'):
        pens[name] = dict(data=lanes[name],
                         states=dict((v, {'label': v, 'color': colors.get(v, '#526681')})
                                     for t, v in lanes[name]))
    return pens


def _quick(label, start, end):
    return {'label': label, 'from': _clock(start, '%Y-%m-%d %H:%M'), 'to': _clock(end, '%Y-%m-%d %H:%M')}


def load(campaign, slot, golden, previous, older):
    history = list(_query(_CATALOG + _BATCHES, [campaign]))
    batches = dict((r['batch'], r) for r in history)
    rows = [r for r in history if r['c'] == campaign]
    run = rows[slot-1]
    start, end = long(run['ms']), long(run['finish'])
    references = [run[key] for key, enabled in (('golden', golden), ('prior', previous),
                                               ('older', older)) if enabled]
    operations = []
    for row in _query(_CATALOG + _EVENTS, [run['batch'], run['dryer'], start, end]):
        if row['lane'] != 'Operation':
            continue
        if row['edge']:
            name, at = row['state'], row['ms']
        else:
            operations.append(u'%-10s %s - %s' % (name, _clock(at), _clock(row['ms'])))
    hot = humid = 0
    for row in _query(_CATALOG + _SAMPLES, [run['batch']]):
        hot += round(float(row['temperature']), 2) > run['temp_hi']
        humid += round(float(row['humidity']), 2) > run['rh_hi']

    def reference(key):
        name = run[key]
        return u'%s   /   %s' % (name, _clock(batches[name]['ms'], '%d %b %H:%M'))

    production = [r for r in history if r['c']]
    return {
        'heading': u"%s   /   %s   /   %s" % (run['batch'], run['product'], run['dryer']),
        'date': _clock(start, '%d %b %Y   %H:%M') + ' - ' + _clock(end) + ' UTC',
        'campaignTime': _clock(rows[0]['ms'], '%d %b %Y   %H:%M') + ' - ' + _clock(rows[-1]['finish']) + ' UTC',
        'batches': [u"%s       %s - %s" % (r['batch'], _clock(r['ms']), _clock(r['finish'])) for r in rows],
        'operations': operations, 'range': {'start': start, 'end': end},
        'offsets': [start - long(batches[k]['ms']) for k in references],
        'quick': [_quick('Selected batch', start, end),
                  _quick('Full campaign', rows[0]['ms'], rows[-1]['finish']),
                  _quick('Dryer history', production[0]['ms'], production[-1]['finish'])],
        'timeline': {'dryer': run['dryer'], 'references': references, 'start': start, 'end': end,
                     'runs': [dict((k, r[k]) for k in ('batch', 'ms', 'finish', 'temp_hi', 'rh_hi'))
                              for r in history]},
        'gold': 'Golden ' + reference('golden'), 'prior': reference('prior'), 'older': reference('older'),
        'limits': u"Recipe v%d    /    %.0f °C    /    %.0f %% RH" % (run['rev'], run['temp_hi'], run['rh_hi']),
        'hot': u'%.1f min above %.0f °C' % (hot*0.5, run['temp_hi']),
        'humid': u'%.1f min above %.0f %% RH' % (humid*0.5, run['rh_hi'])
    }


def plot(window):
    """Read the runs intersecting the chart, independently of the selected batch."""
    timeline = window['timeline']
    start = long(window['start'] or timeline['start'])
    end = long(window['end'] or timeline['end'])
    focused = timeline['start'] <= start < end <= timeline['end']
    visible = [r for r in timeline['runs'] if r['ms'] < end and r['finish'] > start]
    names = [r['batch'] for r in visible]
    if focused:
        names.extend(timeline['references'])
    sources = ','.join(names)
    pens = dict((key, {'data': []}) for key in ('temperature', 'setpoint', 'flow', 'humidity'))
    count = 0
    for row in _query(_CATALOG + _SAMPLES, [sources]):
        stamp = long(row['ms'])
        count += start <= stamp < end
        for key in pens:
            pens[key]['data'].append([stamp, round(float(row[key]), 2)])

    # A bound limit in 1.3 spans the entire plot. Never draw one across recipes.
    limits = set((r['temp_hi'], r['rh_hi']) for r in visible)
    for key, column in (('temperature', 'temp_hi'), ('humidity', 'rh_hi')):
        pens[key]['limits'] = dict(hi=visible[0][column], draw='both') if len(limits) == 1 else {}
    pens.update(_lanes(sources, timeline['dryer'], start, end))
    cleaning = 'Cleaning' in pens['Operation']['states']
    if focused:
        caption = 'Zoom out for adjacent batches or choose Dryer history in the time menu.'
    elif not visible:
        caption = ('Cleaning stop.' if cleaning else 'No production in this range.') + ' Click a batch to return.'
    else:
        caption = '%s   /   %d %s in view' % (timeline['dryer'], len(visible), 'batch' if len(visible) == 1 else 'batches')
        if cleaning:
            caption += '   /   1 h cleaning stop'
        if len(limits) > 1:
            caption += '   /   Limits vary by recipe'
        if timeline['references']:
            caption += '   /   Click a batch to resume comparison'
    return {'pens': pens, 'count': '%d points per signal' % count, 'caption': caption, 'focused': focused}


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
