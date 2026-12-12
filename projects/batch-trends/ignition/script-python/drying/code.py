"""Read-only drying records. All intervals are half-open and all clocks are UTC."""
from datetime import datetime

# The two recipe revisions apply on the run date, including for the same dryer.
_CATALOG = """
WITH recipes(recipe, product, dryer, target, airflow, peak_rh) AS (
    VALUES (1, 'Pear',  'D-02', 66, 1220, 77),
           (2, 'Apple', 'D-02', 69, 1340, 81),
           (3, 'Pear',  'D-01', 64, 1160, 78),
           (4, 'Apple', 'D-01', 68, 1280, 80)
), campaigns AS (
    SELECT r.*, c, TIMESTAMP '2026-11-16 06:00' + c * interval '2 days' AS opened
    FROM recipes r CROSS JOIN generate_series(1,8) c WHERE (c-1)%4+1 = recipe
), runs AS (
    SELECT recipe, c, slot, 'B-'||(1000+c*10+slot) AS batch,
           opened + (slot-1)*interval '2 hours' AS started, slot AS variation
    FROM campaigns CROSS JOIN generate_series(1,3) slot
    UNION ALL
    -- Qualification runs before the first production campaign on each dryer.
    SELECT recipe, 0, 0, prefix||'0'||recipe, opened - age, variation
    FROM campaigns CROSS JOIN (VALUES
        ('G-', interval '1 day', 0), ('Q-', interval '12 hours', 1), ('T-', interval '6 hours', 2)
    ) AS trials(prefix,age,variation)
    WHERE c <= 4
), history AS (
    SELECT r.*, product, dryer, target, airflow, peak_rh,
           started + interval '2 hours' AS ended,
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
FROM history WHERE recipe = (SELECT recipe FROM campaigns WHERE c = ?) ORDER BY started
"""

_EVENTS = """
, intervals AS (
    SELECT batch, lane, label, t0, t1 FROM history
    CROSS JOIN LATERAL (VALUES
        -- Repeat the active campaign at each batch start for a standalone export.
        ('Campaign', CASE WHEN c=0 THEN 'Qualification' ELSE 'C-0'||c END, started,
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
    WHERE batch IN (?, ?, ?, ?)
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
    WHERE batch IN (?, ?, ?, ?)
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
        FROM campaigns ORDER BY c DESC
    """, [])
    return [{'value': r['c'], 'label': u"C-0%d   /   %s   /   %s   /   %s" %
             (r['c'], r['product'], r['dryer'], r['day'])} for r in rows]


def _lanes(selected, sources):
    lanes = dict((name, []) for name in ('Step', 'Operation', 'Batch', 'Campaign'))
    operations = []
    for row in _query(_CATALOG + _EVENTS, sources):
        lane, stamp, state = row['lane'], long(row['ms']), row['state']
        points = lanes[lane]
        if lane == 'Operation' and row['batch'] == selected and not row['edge']:
            operations.append(u'%-10s %s - %s' % (points[-1][1], _clock(points[-1][0]), _clock(stamp)))
        # Every interval closes in SQL. At a shared instant the next start
        # takes precedence on the chart. Retain the final end in the export.
        if points and points[-1][0] == stamp:
            points.pop()
        points.append([stamp, state])
    pens = {}
    colors = {'Preheat': '#c68336', 'Load': '#7286a0', 'Evaporate': '#087f80',
              'Taper': '#3869a8', 'Cool': '#6578b6', 'Unload': '#7286a0',
              'Condition': '#937148', 'Dry': '#306a7f', 'Finish': '#596796',
              'End': '#a5b2bf'}
    for name in ('Step', 'Operation', 'Batch', 'Campaign'):
        pens[name] = dict(data=lanes[name],
                         states=dict((v, {'label': v, 'color': colors.get(v, '#526681')})
                                     for t, v in lanes[name]))
    return pens, operations


def load(campaign, slot, golden, previous, older):
    history = list(_query(_CATALOG + _BATCHES, [campaign]))
    batches = dict((r['batch'], r) for r in history)
    rows = [r for r in history if r['c'] == campaign]
    run = rows[slot-1]
    start, end = long(run['ms']), long(run['finish'])
    sources = [run['batch'], run['golden'] if golden else None,
               run['prior'] if previous else None, run['older'] if older else None]
    lanes, operations = _lanes(run['batch'], sources)
    pens = dict((key, {'data': []}) for key in ('temperature', 'setpoint', 'flow', 'humidity'))
    pens['temperature']['limits'] = dict(hi=run['temp_hi'], draw='both')
    pens['humidity']['limits'] = dict(hi=run['rh_hi'], draw='both')
    hot = humid = 0
    for row in _query(_CATALOG + _SAMPLES, sources):
        stamp = long(row['ms'])
        for key in pens:
            pens[key]['data'].append([stamp, round(float(row[key]), 2)])
        if row['batch'] == run['batch']:
            hot += pens['temperature']['data'][-1][1] > run['temp_hi']
            humid += pens['humidity']['data'][-1][1] > run['rh_hi']

    def reference(key):
        name = run[key]
        return u'%s   /   %s' % (name, _clock(batches[name]['ms'], '%d %b %H:%M'))

    pens.update(lanes)
    return {
        'heading': u"%s   /   %s   /   %s" % (run['batch'], run['product'], run['dryer']),
        'date': _clock(start, '%d %b %Y   %H:%M') + ' - ' + _clock(end) + ' UTC',
        'campaignTime': _clock(rows[0]['ms'], '%d %b %Y   %H:%M') + ' - ' + _clock(rows[-1]['finish']) + ' UTC',
        'batches': [u"%s       %s - %s" % (r['batch'], _clock(r['ms']), _clock(r['finish'])) for r in rows],
        'operations': operations, 'range': {'start': start, 'end': end},
        'pens': pens, 'offsets': [start - long(batches[k]['ms']) for k in sources[1:] if k],
        'gold': 'Golden ' + reference('golden'), 'prior': reference('prior'), 'older': reference('older'),
        'limits': u"Recipe v%d    /    %.0f °C    /    %.0f %% RH" % (run['rev'], run['temp_hi'], run['rh_hi']),
        'hot': u'%.1f min above %.0f °C' % (hot*0.5, run['temp_hi']),
        'humid': u'%.1f min above %.0f %% RH' % (humid*0.5, run['rh_hi'])
    }


def visible_count(window):
    """Count regular 30 second samples of the selected batch inside the visible range."""
    start = long(window['batchStart'])
    left = max(0, (long(window['start']) - start + 29999) // 30000)
    right = min(240, (long(window['end']) - start) // 30000 + 1)
    return '%d points per signal' % max(0, right - left)


def comparisons(window):
    offsets = window['offsets']
    if not offsets or not window['start']:
        return []
    times = [long(window['start']) - long(offset) for offset in offsets]
    # On a reconnect the chart can apply compareTo before restoring its range.
    # Reissue the same instants as ISO text when its read starts too early.
    if window['earliest'] and long(window['earliest']) < min(times):
        return [_clock(t, '%Y-%m-%dT%H:%M:%S') + ('.%03dZ' % (t % 1000)) for t in times]
    return times
