"""Checks of application.notify, the scene behind the Notifications page, without a gateway.

The module is Jython. It runs here with stand-ins for the Ignition `system` library: two
tags that hold an end time, a clock, the notification table and the module's acknowledge route.
"""
import sys
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'projects/oatmakers/ignition/script-python/application/notify/code.py'

clock = {'now': 1_000_000}
tags = {'[default]OatMill/Notify/TripUntil': 0, '[default]OatMill/Notify/ControlRoomDownUntil': 0}
stored, updates, acks = [], [], {'status': 200, 'tokens': []}
counted = []    # what application.telemetry was asked to count


def run_query(sql, args, db):
    if 'record_notification' in sql:
        stored.append(args)
        return [[1]]
    if 'SELECT ack_token' in sql:
        return [row for row in [('token-7', False)] if args == [7]] + [row for row in [('token-8', True)] if args == [8]]
    return [(2, '09:31:16', 'on-call', 200, 1, '6 alarms', 'Kiln/FN401', 'Critical', 6, 'shift.lead', False, True),
            (1, '09:31:14', 'control-room', 503, 1, '6 alarms', 'Kiln/FN401', 'Critical', 6, 'shift.lead', False, False)]


def http_get(url, params):
    acks['tokens'].append(params['token'])
    return SimpleNamespace(statusCode=acks['status'])


system = SimpleNamespace(
    util=SimpleNamespace(getLogger=lambda name: SimpleNamespace(warn=lambda *a: None)),
    date=SimpleNamespace(now=lambda: clock['now'], toMillis=lambda value: value),
    tag=SimpleNamespace(readBlocking=lambda paths: [SimpleNamespace(value=tags[p]) for p in paths],
                        writeBlocking=lambda paths, values: tags.update(zip(paths, values))),
    db=SimpleNamespace(runPrepQuery=run_query, runPrepUpdate=lambda sql, args, db: updates.append(args)),
    net=SimpleNamespace(httpClient=lambda timeout: SimpleNamespace(get=http_get)))

java = types.ModuleType('java'); java.lang = types.ModuleType('java.lang'); java.lang.Exception = Exception
sys.modules.update({'java': java, 'java.lang': java.lang})
notify = types.ModuleType('notify')
application = SimpleNamespace(telemetry=SimpleNamespace(count=lambda name, labels=None, amount=1: counted.append((name, labels))))
notify.__dict__.update(system=system, application=application, long=int, unicode=str)
exec(compile(SOURCE.read_text(), str(SOURCE), 'exec'), notify.__dict__)


def check(ok, message):
    if not ok:
        raise AssertionError(message)
    print('ok', message)


body = {'summary': '6 alarms', 'eventId': 'e1', 'displayPath': 'Kiln/FN401', 'priority': 'Critical', 'count': '6', 'recipient': 'shift.lead', 'ackToken': 't'}
check(notify.receive('control-room', body) == 200 and stored[-1][:2] == ['control-room', 200] and stored[-1][6] == 6, 'a channel that is up answers 200 and the attempt is stored')
check(notify.receive('teams', body) == 400 and notify.receive('on-call', 'text') == 400 and len(stored) == 1, 'an unknown channel or a body that is not an object is refused and not stored')
check(counted == [('notification.attempts', {'channel': 'control-room', 'answer': 200})], 'a stored attempt is counted once for the Observability page, a refused one is not')

done, message = notify.breakChannel()
check(done and notify.receive('control-room', body) == 503 and notify.receive('on-call', body) == 200, 'a channel taken down answers 503, the other channel still answers')
check(notify.breakChannel()[0] is False, 'a channel that is down cannot be taken down again')
clock['now'] += notify.DOWN_SECONDS * 1000
check(notify.receive('control-room', body) == 200 and notify.state()['down'] is False, 'the channel heals by itself')

check(notify.trip()[0] and notify.state()['tripped'] and notify.trip()[0] is False, 'a trip cannot be stacked on a running trip')
clock['now'] += notify.TRIP_SECONDS * 1000 + 1000
state = notify.state()
check(state['tripped'] is False and state['canTrip'] is False and notify.trip()[0] is False, 'after a trip the fan rests before the next one')
clock['now'] += notify.TRIP_REST_SECONDS * 1000
check(notify.state()['canTrip'] and notify.trip()[0], 'after the rest the fan can be tripped again')

state = notify.state()
check((state['delivered'], state['failed'], state['rescued']) == (1, 1, 1) and [m['id'] for m in state['inbox']] == [2], 'the page counts attempts, and only delivered messages are in the inbox')
check('ackToken' not in str(state) and 'token' not in str(state), 'the acknowledgement token never reaches the page')

check(notify.acknowledge(7)[0] and acks['tokens'] == ['token-7'] and updates == [['token-7']], 'acknowledging presents the token of the message to the module')
check(notify.acknowledge(8)[0] is False and notify.acknowledge(99)[0] is False and notify.acknowledge(None)[0] is False and acks['tokens'] == ['token-7'], 'an acknowledged, unknown or missing message is not presented')
acks['status'] = 422
check(notify.acknowledge(7)[0] is False and updates == [['token-7']], 'an alarm that is gone is not marked acknowledged')
print('notify: all checks passed')
