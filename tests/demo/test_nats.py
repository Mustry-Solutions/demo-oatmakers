"""Checks of application.messaging, the scene behind the NATS page, without a gateway or a broker.

The module is Jython. It runs here with stand-ins for the Ignition `system` library and for
the Mustry NATS module: a clock, the tags, a broker with one bounded stream and one bucket,
a link that can be cut, and the store-and-forward queue that fills while it is.
"""
import sys
import types
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'projects/oatmakers/ignition/script-python/application/messaging/code.py'

clock = {'now': 1_800_000_000_000}
tags = {'[default]OatMill/Nats/Published': 0}
for number, (state, rate) in enumerate([('Running', 1681.4), ('Quality hold', 1386.0), ('Running', 1197.2)], 1):
    tags.update({'[default]OatmakersDemo/Line%d/State' % number: state, '[default]OatmakersDemo/Line%d/Throughput' % number: rate,
                 '[default]OatmakersDemo/Line%d/Temperature' % number: 82.14})
link = {'up': True, 'cuts': []}
broker = {'up': True, 'config': None, 'messages': [], 'sequence': 0, 'ids': set(), 'bucket': None, 'puts': [], 'requests': []}
queue = {'waiting': [], 'sent': 0, 'forwardDuringRead': False}
gateway_globals = {}


def stamp():
    return datetime.fromtimestamp(clock['now'] / 1000, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + '000Z'


def store(subject, payload, message_id):
    """The stream stores a message, unless it has that id already, and drops its oldest beyond the limit."""
    if message_id in broker['ids']:
        return None
    broker['ids'].add(message_id)
    broker['sequence'] += 1
    broker['messages'].append({'stream': 'OATMILL', 'subject': subject, 'sequence': broker['sequence'], 'data': dict(payload),
                               'timestamp': stamp(), 'headers': {'Nats-Msg-Id': message_id}})
    del broker['messages'][:-broker['config']['max_msgs']]
    return broker['sequence']


def forward(count=None):
    """What the module does when the broker is back: send the queue, oldest first."""
    while queue['waiting'] and link['up'] and count != 0:
        store(*queue['waiting'].pop(0))
        queue['sent'] += 1
        count = None if count is None else count - 1


def monitor():
    if not broker['up']:
        raise IOError("NATS connection 'NatsMonitor' is not connected")


def js_request(connection, subject, payload=None):
    monitor()
    broker['requests'].append(subject)
    if subject == '$JS.API.STREAM.CREATE.OATMILL' and broker['config'] not in (None, payload):
        return {'data': {'error': {'code': 400, 'err_code': 10058, 'description': 'stream name already in use with a different configuration'}}}
    broker['config'] = dict(payload)
    return {'data': {'config': payload}}


def js_publish(connection, subject, payload, messageId=None, expectedStream=None, storeAndForward=False):
    assert (connection, expectedStream, storeAndForward) == ('Nats', 'OATMILL', True)
    if not link['up'] or queue['waiting']:
        queue['waiting'].append((subject, payload, messageId))
        return {'queued': True, 'messageId': messageId, 'stream': None, 'sequence': None, 'duplicate': False}
    if broker['config'] is None:
        raise IOError('No JetStream stream captures subject %s' % subject)
    sequence = store(subject, payload, messageId)
    return {'queued': False, 'messageId': messageId, 'stream': 'OATMILL', 'sequence': sequence, 'duplicate': sequence is None}


def stream_info(connection, stream):
    monitor()
    if broker['config'] is None:
        raise IOError('No stream named OATMILL')
    if queue['forwardDuringRead']:
        forward(1)
    messages = broker['messages']
    return {'messages': len(messages), 'firstSequence': messages[0]['sequence'] if messages else broker['sequence'] + 1,
            'lastSequence': broker['sequence']}


def get_message(connection, stream, sequence, payloadFormat='AUTO'):
    monitor()
    return next((m for m in broker['messages'] if m['sequence'] == sequence), None)


def kv_bucket(connection, bucket, history=1, storage='FILE'):
    monitor()
    broker['bucket'] = broker['bucket'] or {}
    return {'bucket': bucket}


def kv_put(connection, bucket, key, value):
    monitor()
    broker['bucket'][key] = value
    broker['puts'].append(key)
    return len(broker['puts'])


def connection_info(name):
    return {'connected': link['up'], 'state': 'CONNECTED' if link['up'] else 'CONNECTING',
            'storeAndForward': {'messages': len(queue['waiting']), 'status': 'QUEUED' if queue['waiting'] else 'EMPTY',
                                'sent': queue['sent'], 'deadLetters': 0}}


def read_tags(paths):
    return [SimpleNamespace(value=(broker['bucket'] or {}).get(p[8:].replace('/', '.')) if p.startswith('[NatsKV]') else tags.get(p),
                            quality='Good' if link['up'] else 'Bad_NotConnected("The connection is down")') for p in paths]


def cut_link(name, seconds):
    link['cuts'].append((name, seconds))
    link['up'] = False
    return True, 'The link to the NATS broker is down for 1 minutes.'


def restore_link(name):
    link['up'] = True
    return True, 'The link to the NATS broker is back.'


system = SimpleNamespace(
    util=SimpleNamespace(getLogger=lambda name: SimpleNamespace(warn=lambda *a: None), getGlobals=lambda: gateway_globals),
    date=SimpleNamespace(now=lambda: clock['now'], toMillis=lambda value: value, fromMillis=lambda value: value,
                         format=lambda value, pattern: datetime.fromtimestamp(value / 1000, timezone.utc).strftime('%H:%M:%S')),
    tag=SimpleNamespace(readBlocking=read_tags, writeBlocking=lambda paths, values: tags.update(zip(paths, values))),
    nats=SimpleNamespace(isConnected=lambda name: broker['up'] if name == 'NatsMonitor' else link['up'], request=js_request,
                         jetStreamPublish=js_publish, getStreamInfo=stream_info, getMessage=get_message, getConnectionInfo=connection_info,
                         kvCreateBucket=kv_bucket, kvPut=kv_put))
application = SimpleNamespace(links=SimpleNamespace(
    cut=cut_link, restore=restore_link,
    state=lambda name: {'down': not link['up'], 'secondsLeft': 0, 'text': u'Up.' if link['up'] else u'Down for another 1:57.'}))


class Instant(object):
    def __init__(self, millis):
        self.millis = millis

    @staticmethod
    def parse(text):
        return Instant(int(datetime.strptime(text[:26] + 'Z', '%Y-%m-%dT%H:%M:%S.%fZ').replace(tzinfo=timezone.utc).timestamp() * 1000))

    def toEpochMilli(self):
        return self.millis


java = types.ModuleType('java'); java.lang = types.ModuleType('java.lang'); java.lang.Exception = Exception
java.time = types.ModuleType('java.time'); java.time.Instant = Instant
sys.modules.update({'java': java, 'java.lang': java.lang, 'java.time': java.time})
messaging = types.ModuleType('messaging')
messaging.__dict__.update(system=system, application=application, long=int, unicode=str)
exec(compile(SOURCE.read_text(), str(SOURCE), 'exec'), messaging.__dict__)


def check(ok, message):
    if not ok:
        raise AssertionError(message)
    print('ok', message)


def run(seconds):
    """The gateway timer: one tick a second."""
    for _ in range(seconds):
        clock['now'] += 1000
        messaging.tick()


def numbers():
    return [m['data']['number'] for m in broker['messages']]


broker['up'] = False
run(3)
check(broker['config'] is None and not queue['waiting'] and tags[messaging.COUNTER] == 0, 'nothing is published before the stream is known to exist')
check(messaging.state()['problem'] != u'' and messaging.state()['missingText'] == u'Nothing to compare yet', 'a broker that is away is reported, not raised')
broker['up'] = True
run(messaging.ENSURE_MS // 1000 + 1)
check(broker['config'] == messaging.STREAM_CONFIG and broker['bucket'] is not None, 'the gateway makes the stream and the bucket when they are missing')
check(broker['config']['max_msgs'] == 1000 and broker['config']['max_bytes'] <= 4 * 1024 * 1024 and broker['config']['discard'] == 'old', 'the stream is bounded')

run(12)
published = tags[messaging.COUNTER]
check(numbers() == list(range(1, published + 1)) and 6 <= published <= 8, 'a reading is published every two seconds, numbered from 1')
first = broker['messages'][0]
check(first['subject'] == 'oatmill.line1.reading' and first['headers']['Nats-Msg-Id'] == 'reading-1'
      and first['data'] == {'number': 1, 'line': 1, 'state': 'Running', 'rate': 1681, 'temperature': 82.1, 'at': first['data']['at']},
      'a reading says which line, its state, throughput and temperature, and carries a message id')
check([m['data']['line'] for m in broker['messages'][:4]] == [1, 2, 3, 1], 'the lines take turns')
check(broker['bucket'] == {'line1.state': 'Running', 'line1.rate': 1681, 'line2.state': 'Quality hold', 'line2.rate': 1386, 'line3.state': 'Running', 'line3.rate': 1197}
      and len(broker['puts']) == 6, 'the state and throughput of each line are written to the bucket, and only when they change')
state = messaging.state()
check(state['missingText'] == u'0' and state['waitingText'] == u'0' and state['connectionText'] == u'Connected to the broker.', 'with the link up nothing waits and nothing is missing')
check([row['number'] for row in state['rows']] == numbers()[::-1][:messaging.NEWEST] and state['rows'][0]['route'] == u'Direct', 'the page lists the newest readings of the stream, newest first')
check(state['bucket'][0] == {'key': 'line1.state', 'written': u'Running', 'tag': '[NatsKV]line1/state', 'value': u'Running', 'quality': u'Good'}, 'the page shows each key of the bucket next to its tag')

done, message = messaging.cut()
check(done and link['cuts'] == [('nats', messaging.DOWN_SECONDS)] and 100 <= messaging.DOWN_SECONDS <= 120, 'cutting takes the link of this scene down for about two minutes, and nothing else')
stored = len(broker['messages'])
run(20)
state = messaging.state()
waiting = len(queue['waiting'])
check(len(broker['messages']) == stored and waiting >= 9 and tags[messaging.COUNTER] == stored + waiting, 'while the link is cut the gateway keeps publishing and the stream stands still')
check(state['waitingText'] == str(waiting - 1) or state['waitingText'] == str(waiting), 'the page shows how many readings wait on the gateway')
check(state['missingText'] == u'0' and state['newestText'] == u'No. %d' % stored and state['down'] and state['bucket'][0]['quality'] == u'Bad_NotConnected',
      'during the outage nothing is missing: every number is in the stream or waiting')

messaging.restore()
check(messaging.state()['down'] is False and messaging.state()['connectionText'].startswith(u'Not connected yet'), 'after the link is back the page says the module is still to reconnect')
clock['now'] += 5000
forward()
run(2)
state = messaging.state()
check(numbers() == list(range(1, tags[messaging.COUNTER] + 1)), 'when the link is back the queue arrives in the order it was published')
check(state['missingText'] == u'0' and state['waitingText'] == u'0' and state['newestText'] == state['publishedText'], 'and the two numbers meet again')
check(u'That leaves 0 missing' in state['checkText'] and u'Counted from no. 1' in state['checkText'], 'the page says how missing is counted')
late = [row for row in state['rows'] if row['route'] == u'Queued first']
check(late and late[0]['waited'] != u'0:00' and all(row['waited'] == u'0:00' for row in state['rows'] if row['route'] == u'Direct'), 'a reading that came through the queue is marked and shows how long it waited')
first_queued, last_queued = stored + 1, stored + waiting
check(u'readings no. %d to no. %d waited on the gateway' % (first_queued, last_queued) in state['outageText']
      and u'All %d are in the stream, in the order they were published.' % (last_queued - first_queued + 1) in state['outageText']
      and u'The longest waited 0:2' in state['outageText'], 'once the queue is sent the page reads the outage back from the stream: all of it, in order')

messaging.cut()
run(6)
dropped = queue['waiting'].pop(1)[1]['number']
messaging.restore()
forward()
run(2)
state = messaging.state()
check(dropped not in numbers() and state['missingText'] == u'1', 'a reading that reaches neither the stream nor the queue is counted as missing')
check(u'2 of 3 are in the stream.' in state['outageText'], 'and the outage it belonged to says it did not arrive')
queue['waiting'].append(('oatmill.line1.reading', {'number': dropped, 'line': 1, 'state': 'Running', 'rate': 1, 'temperature': 1.0, 'at': clock['now']}, 'reading-%d' % dropped))
forward()
run(1)
check(messaging.state()['missingText'] == u'0', 'and no longer once it has arrived')

messaging.cut()
run(8)
link['up'] = True
queue['forwardDuringRead'] = True
messaging._latest['snapshot'] = dict(messaging._latest['snapshot'], missing=7)
run(1)
check(messaging.state()['missingText'] == u'7', 'a count taken while the queue is being sent is not used')
queue['forwardDuringRead'] = False
forward()
run(2)
check(messaging.state()['missingText'] == u'0', 'and taken again when the queue is at rest')

run(2 * messaging.STREAM_CONFIG['max_msgs'] + 40)
state = messaging.state()
check(len(broker['messages']) == 1000 and broker['messages'][0]['data']['number'] > 1 and state['missingText'] == u'0', 'a full stream drops its oldest readings and the count follows')
check(len(messaging._rows) == messaging.NEWEST and len(messaging._queued) <= 5001, 'what the gateway remembers stays bounded')

tags[messaging.COUNTER] = 0
messaging._run['number'] = 0
newest = numbers()[-1]
run(3)
check(numbers()[-1] > newest and numbers() == list(range(numbers()[0], numbers()[-1] + 1)), 'a gateway that lost its counter goes on from the newest number in the stream')

broker.update(config=None, messages=[], sequence=0, ids=set(), bucket=None)
run(messaging.ENSURE_MS // 1000 + 3)
check(broker['config'] == messaging.STREAM_CONFIG and broker['messages'] and messaging.state()['missingText'] == u'0', 'a broker that lost its stream gets it again, and the count starts from what it holds')
run(6)
check(sorted(broker['bucket']) == ['line1.rate', 'line1.state', 'line2.rate', 'line2.state', 'line3.rate', 'line3.state'], 'and a bucket that was made again gets every key again')
broker['config'] = dict(messaging.STREAM_CONFIG, max_msgs=5)
messaging._run.update(ready=False, ensureAt=0)
run(1)
check(broker['config'] == messaging.STREAM_CONFIG and broker['requests'][-1] == '$JS.API.STREAM.UPDATE.OATMILL', 'a stream with other limits is set to the limits of this file')

broker['up'] = link['up'] = False   # the broker itself is away, not only the link
counted = tags[messaging.COUNTER]
run(10)
broker['up'] = link['up'] = True
forward()
run(8)
check(tags[messaging.COUNTER] >= counted + 8 and numbers()[-1] == tags[messaging.COUNTER] and messaging.state()['missingText'] == u'0'
      and messaging._run['ready'], 'a broker that is away altogether is ridden out the same way')
tags['[default]OatmakersDemo/Line1/Throughput'] = 1500.0
broker['up'] = False
run(6)
check(broker['bucket']['line1.rate'] == 1681, 'the bucket has no queue: a value written while the broker is away does not arrive')
broker['up'] = True
run(6)
check(broker['bucket']['line1.rate'] == 1500, 'and is written on the next turn of that line')

messaging._latest['snapshot'] = dict(messaging._latest['snapshot'], setAside=2)
check(u'set them aside' in messaging.state()['problem'], 'readings the broker refused are reported')
clock['now'] += 60000
check(u'not running' in messaging.state()['problem'], 'a timer that stopped is reported')
again = types.ModuleType('messaging')
again.__dict__.update(system=system, application=application, long=int, unicode=str)
exec(compile(SOURCE.read_text(), str(SOURCE), 'exec'), again.__dict__)
check(again.state()['publishedText'] == messaging.state()['publishedText'] != u'No. 0', 'a page that loads the module anew reads what the timer last saw')
check(messaging.cut.__code__.co_argcount == 0 and messaging.restore.__code__.co_argcount == 0 and messaging.state.__code__.co_argcount == 0, 'the page can pass nothing to the gateway')
print('nats: all checks passed')
