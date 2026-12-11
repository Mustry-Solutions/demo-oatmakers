"""Checks of application.records, the visitor records behind the Mustry UI pages, without a gateway.

The module is Jython. It runs here with stand-ins for the Ignition `system` library, the Java
classes it imports and the database functions of migration 000008.
"""
import datetime
import json
import re
import sys
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / 'projects/oatmakers'


class Calendar(object):
    HOUR_OF_DAY, MINUTE, SECOND, MILLISECOND, DAY_OF_MONTH, DAY_OF_WEEK, YEAR, MONTH = range(8)

    def __init__(self, at):
        self.at = at

    @staticmethod
    def getInstance():
        return Calendar(datetime.datetime(2026, 12, 11, 15, 30))   # a Friday

    def clone(self):
        return Calendar(self.at)

    def set(self, field, value):
        self.at = self.at.replace(**{{0: 'hour', 1: 'minute', 2: 'second', 3: 'microsecond'}[field]: value})

    def add(self, field, amount):
        assert field == Calendar.DAY_OF_MONTH
        self.at += datetime.timedelta(days=amount)

    def get(self, field):
        if field == Calendar.DAY_OF_WEEK:
            return self.at.isoweekday() % 7 + 1   # Sunday = 1, as in Java
        return {Calendar.YEAR: self.at.year, Calendar.MONTH: self.at.month - 1, Calendar.DAY_OF_MONTH: self.at.day}[field]


store, toasts = {}, []


def run_prep_query(sql, args, database):
    assert database == 'OatmakersDemo'
    if 'reset_visitor_records' in sql:
        who, kind, name = (list(args) + [None])[:3]
        gone = [key for key in store if key[0] == who and kind in (None, key[1]) and name in (None, key[2])]
        for key in gone:
            del store[key]
        result = len(gone)
    elif 'save_visitor_record' in sql:
        who, kind, name, body = args
        store[(who, kind, name)] = (body, 'true)' in sql)
        result = '{}'
    else:
        who, kind = args
        result = json.dumps([{'id': i, 'body': json.loads(body), 'deleted': deleted}
                             for (w, k, i), (body, deleted) in store.items() if (w, k) == (who, kind)])
    return [[result]]


logger = SimpleNamespace(warn=lambda *a: None, debug=lambda *a: None, info=lambda *a: None)
system = SimpleNamespace(
    db=SimpleNamespace(runPrepQuery=run_prep_query),
    util=SimpleNamespace(jsonDecode=json.loads, jsonEncode=lambda value: json.dumps(value), getLogger=lambda name: logger),
    mustry=SimpleNamespace(toast=lambda **kwargs: toasts.append(kwargs)))
for name, members in {'java': {}, 'java.lang': {'Exception': Exception}, 'java.util': {'Calendar': Calendar}}.items():
    module = types.ModuleType(name)
    module.__dict__.update(members)
    sys.modules[name] = module
records = types.ModuleType('records')
records.__dict__.update({'system': system, 'unicode': str, 'basestring': str, 'long': int})
exec(compile((PROJECT / 'ignition/script-python/application/records/code.py').read_text(), 'records', 'exec'), records.__dict__)


def session(device='device-1', user=None):
    return SimpleNamespace(props=SimpleNamespace(device=SimpleNamespace(identifier=device),
        auth=SimpleNamespace(authenticated=bool(user), user=SimpleNamespace(userName=user))))


def check(ok, message):
    assert ok, message
    print('PASS', message)


me, other = session(), session('device-2')
who = records.visitor(me)
check(who == 'device:device-1' and records.visitor(session(user='carol')) == 'user:carol', 'a visitor is the signed-in user, otherwise the browser')

# Starting records and the views that show them agree.
view = json.loads((PROJECT / 'com.inductiveautomation.perspective/views/Pages/Maintenance/view.json').read_text())
calendar = next(c for c in view['root']['children'] if c['meta']['name'] == 'Calendar')
categories = {c['id'] for c in calendar['props']['config']['categories']}
seeds = records.load('calendar', who)
check(len(seeds) >= 12 and all(e['category'] in categories for e in seeds), 'every starting calendar event has a category the calendar knows')
check(all(re.match(r'^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:00)?$', e['start']) and e['end'] >= e['start'] for e in seeds), 'starting calendar events have ordered dates')
check({e['start'][:10] for e in seeds if e['id'].startswith('job-')} <= {'2026-12-07', '2026-12-09', '2026-12-10', '2026-12-15'}, 'the single jobs sit in the current week')
team = records.team(me)
check(all(re.match(r'^(\d{1,2}:\d{2}-\d{1,2}:\d{2})(, \d{1,2}:\d{2}-\d{1,2}:\d{2})*$', s[d + 'Time']) for s in team['schedules'] for d in records.DAYS if s[d]), 'schedule hours are 24 h ranges')
people = {u['username'] for u in team['users']}
check(all(u['schedule'] in team['scheduleNames'] and set(u['roles']) <= set(team['roles']) for u in team['users']), 'every person has a known schedule and known roles')
check(all(set(r['users']) <= people for r in team['rosters']), 'rosters only name people of the directory')
check(any(not u['contactInfo'] for u in team['users']), 'one person has no contact details, for the roster warning')

# A visitor's changes lie on top of the starting records and stay with that visitor.
event = lambda action, body, **extra: SimpleNamespace(action=action, event=body, **extra)
job = {'id': 'evt-1', 'title': 'Dust filter', 'start': '2026-12-19', 'end': '2026-12-19', 'allDay': True, 'category': 'maintenance', 'description': ''}
check(records.calendarChange(me, event('create', job)) and any(e['id'] == 'evt-1' for e in records.load('calendar', who)), 'a created event is saved')
check(not any(e['id'] == 'evt-1' for e in records.load('calendar', records.visitor(other))), 'and another visitor does not see it')
toolbox = records.find('calendar', who, 'toolbox')
single = dict(toolbox, id='toolbox-x', title='With the insurer', start='2026-12-14T14:00:00', end='2026-12-14T14:30:00')
records.calendarChange(me, event('edit', single, scope='occurrence', seriesId='toolbox', occurrenceDate='2026-12-14'))
check(records.find('calendar', who, 'toolbox')['rrule']['exdate'] == ['2026-12-14'] and 'rrule' not in records.find('calendar', who, 'toolbox-x'), 'one changed occurrence leaves the series and becomes a single event')
records.calendarChange(me, event('delete', {'id': 'roll-gap-x'}, scope='series', seriesId='roll-gap'))
check(records.find('calendar', who, 'roll-gap') is None and records.find('calendar', records.visitor(other), 'roll-gap'), 'a deleted starting series is hidden for that visitor only')
check(not records.calendarChange(me, event('create', dict(job, id='evt-2', start=''))), 'an event without a date is refused')

named = lambda **fields: SimpleNamespace(**fields)
check(records.holidaySave(me, named(holiday={'name': 'Open day', 'date': '2027-06-12', 'repeatAnnually': False}, isNew=True)), 'a holiday is saved')
check(not records.holidaySave(me, named(holiday={'name': 'Open day', 'date': '2027-06-13'}, isNew=True)), 'a new record cannot replace one of that name')
check(not records.holidaySave(me, named(holiday={'name': 'Line\nbreak', 'date': '2027-06-13'}, isNew=True)) and not records.holidaySave(me, named(holiday={'name': 'No date', 'date': 'soon'}, isNew=True)), 'a bad name or date is refused')
records.scheduleSave(me, named(schedule=dict(records.find('schedule', who, 'Always'), name='Round the clock'), isNew=False, oldName='Always'))
names = [s['name'] for s in records.load('schedule', who)]
check('Round the clock' in names and 'Always' not in names, 'a rename saves the new name and removes the old one')
records.userSave(me, named(user={'username': 'new.person', 'firstName': 'New', 'roles': ['Operator', 'Administrator'], 'contactInfo': [{'contactType': 'email', 'value': 'n@oatmakers.example'}]}, isNew=True, password='secret'))
person = records.find('user', who, 'new.person')
check(person['roles'] == ['Operator'] and 'secret' not in json.dumps(list(store.values())), 'a person keeps only known roles, and a password in the event is never stored')
records.rosterDelete(me, named(name='Night shift'))
check(records.find('roster', who, 'Night shift') is None, 'a roster can be deleted')

released = records.RECIPES[0]['recipe']
check(records.recipeProblems(released, released) == [], 'a released recipe passes its own checks')
hot = json.loads(json.dumps(released)); hot['steaming']['temperature_c'] = 95.5
refused = records.saveRecipe(me, 'rolled-oats', json.dumps(hot))
check(not refused['ok'] and 'steaming.temperature_c' in refused['messages'][0] and records.recipe(me, 'rolled-oats')['changed'] is False, 'a value outside the line limits is refused and nothing is stored')
check(not records.saveRecipe(me, 'rolled-oats', '{"product": ')['ok'] and not records.saveRecipe(me, 'rolled-oats', json.dumps(dict(released, product='Muesli')))['ok'], 'broken JSON and another product are refused')
hot['steaming']['temperature_c'] = 84.5
check(records.saveRecipe(me, 'rolled-oats', json.dumps(hot))['ok'] and '84.5' in records.recipe(me, 'rolled-oats')['code'] and records.recipe(me, 'rolled-oats')['changed'], 'a recipe within the limits is saved as the visitor\'s version')
check(list(json.loads(records.recipe(me, 'steel-cut-oats')['code']))[:4] == ['product', 'line', 'version', 'released'], 'a recipe reads in its own key order')
options = {o['value'] for o in records.recipeOptions()}
page = json.loads((PROJECT / 'com.inductiveautomation.perspective/views/Pages/Recipes/view.json').read_text())
dropdown = next(c for c in page['root']['children'] if c['meta']['name'] == 'RecipeFilters')['children'][0]
check({o['value'] for o in dropdown['props']['options']} == options, 'the recipe page offers exactly the released recipes')

check(records.saveHandover(me, '<p>Mine</p>') and records.handover(me)['content'] == '<p>Mine</p>' and records.handover(other)['content'] == records.HANDOVER, 'a handover note is the visitor\'s own')
check(not records.saveHandover(me, 'x' * 20001), 'a handover note over 20,000 characters is refused')
check(records.reset(me) and records.handover(me)['content'] == records.HANDOVER and records.find('schedule', who, 'Always'), 'reset returns a visitor to the starting records')
check(all(t['type'] in ('success', 'info', 'warning', 'error') for t in toasts) and len(toasts) > 10, 'every outcome is told with a toast of a known type')
