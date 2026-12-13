"""Checks of application.erp, the scene behind the AMQP page, without a gateway or a broker.

The module is Jython. It runs here with stand-ins for the Ignition `system` library: a clock,
a broker with one queue (system.amqp), the two order tables (system.db) and the links.
"""
import sys
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'projects/oatmakers/ignition/script-python/application/erp/code.py'

clock = {'now': 1_000_000}
broker = {'up': True, 'refuse': False, 'queue': [], 'published': [], 'plant': True}
db = {'next': 100001, 'sent': {}, 'plant': {}, 'seq': 0}
link = {'down': False, 'cuts': [], 'restores': []}


def get_queue_info(connection, queue):
    if not broker['up']:
        raise IOError('connection refused')
    return {'queue': queue, 'messageCount': len(broker['queue']), 'consumerCount': 1}


def publish(connection, exchange, key, message, headers, mandatory, confirm, timeout):
    if not broker['up'] or broker['refuse']:
        raise IOError('nack')
    broker['published'].append((connection, exchange, key, dict(message), mandatory, confirm))
    broker['queue'].append(dict(message))
    return True


def declare(*args):
    if not broker['up']:
        raise IOError('connection refused')


def run_query(sql, args, database):
    if 'erp_order_create' in sql:
        number = db['next']; db['next'] += 1
        db['sent'][number] = {'at': clock['now'], 'product': u'Rolled oats', 'kg': 1200, 'source': args[0]}
        return [(number, u'Rolled oats', 1200)]
    if 'plant_order_receive' in sql:
        number = args[0]
        if number in db['plant']:
            db['plant'][number]['deliveries'] += 1
        else:
            db['seq'] += 1
            db['plant'][number] = {'at': clock['now'], 'deliveries': 1, 'seq': db['seq']}
        return [[db['plant'][number]['deliveries']]]
    if 'LEFT JOIN oat_demo.plant_order' in sql:
        rows = []
        for number in sorted(db['sent'], reverse=True)[:100]:
            sent, got = db['sent'][number], db['plant'].get(number)
            rows.append((number, '10:00:00', sent['product'], sent['kg'], sent['source'], got is not None, '10:00:05' if got else '',
                         ((got['at'] if got else clock['now']) - sent['at']) // 1000, got['deliveries'] if got else 0, got['seq'] if got else 0))
        return rows
    raise AssertionError('unexpected query: ' + sql)


def run_update(sql, args, database):
    assert 'DELETE FROM oat_demo.erp_order_sent' in sql
    db['sent'].pop(args[0], None)


def deliver():
    """The Event Stream: the plant takes what waits on the broker, when it is connected."""
    if broker['plant'] and not link['down']:
        events, broker['queue'] = [SimpleNamespace(data=m) for m in broker['queue']], []
        erp.receive(events)


system = SimpleNamespace(
    util=SimpleNamespace(getLogger=lambda name: SimpleNamespace(warn=lambda *a: None)),
    date=SimpleNamespace(now=lambda: clock['now'], toMillis=lambda value: value),
    db=SimpleNamespace(runPrepQuery=run_query, runPrepUpdate=run_update),
    amqp=SimpleNamespace(getQueueInfo=get_queue_info, publish=publish, declareExchange=declare, declareQueue=declare, bindQueue=declare,
                         getConnectionInfo=lambda name: {'connected': broker['up'] and (name == 'ERP' or (broker['plant'] and not link['down']))}))


def cut(name):
    link['cuts'].append(name)
    if link['down']:
        return False, u'The link to the order broker is down already.'
    link['down'] = True
    return True, u'down'


def restore(name):
    link['restores'].append(name); link['down'] = False
    return True, u'back'


application = SimpleNamespace(links=SimpleNamespace(
    DOWN_SECONDS=120, cut=cut, restore=restore,
    state=lambda name: {'down': link['down'], 'secondsLeft': 90 if link['down'] else 0, 'text': ''}))

java = types.ModuleType('java'); java.lang = types.ModuleType('java.lang'); java.lang.Exception = Exception
sys.modules.update({'java': java, 'java.lang': java.lang})
erp = types.ModuleType('erp')
erp.__dict__.update(system=system, application=application, long=int, unicode=str)
exec(compile(SOURCE.read_text(), str(SOURCE), 'exec'), erp.__dict__)


def check(ok, message):
    if not ok:
        raise AssertionError(message)
    print('ok', message)


def later(ms):
    clock['now'] += ms


check(erp.state()['check'] == u'No orders yet.' and erp.state()['ok'], 'with no orders the page says so')

done, message = erp.send()
order = broker['published'][-1]
check(done and order[:3] == ('ERP', 'oatmakers.erp', 'order.created') and order[3] == {'orderNo': 100001, 'product': u'Rolled oats', 'quantityKg': 1200},
      'the ERP publishes a generated order on its own connection')
check(order[4] is True and order[5] is True, 'the publish is mandatory and waits for the broker to confirm it')
check(erp.send()[0] is False and len(broker['published']) == 1, 'a second order within the cooldown is refused')
deliver()
state = erp.state()
check((state['sent'], state['received'], state['waiting'], state['twice']) == (1, 1, 0, 0) and state['ok'], 'an order taken by the plant counts as received')
check(state['check'] == u'Every order sent has arrived, each one once, in the order they were sent.', 'the verdict is worked out from the order numbers')

check(erp.offline()[0] and link['cuts'] == ['amqp'] and erp.offline()[0] is False, 'the plant is taken offline through the link amqp, once')
for _ in range(3):
    later(erp.COOLDOWN_MS); erp.send()
deliver()
state = erp.state()
check(state['waiting'] == 3 and state['queueText'] == u'3' and state['ok'] and u'waiting on the broker until the plant is back' in state['check'],
      'while the plant is offline the orders wait on the broker')
check([o['state'] for o in state['orders'][:3]] == [u'Waiting on the broker'] * 3, 'each waiting order is shown as waiting')

check(erp.online()[0] and link['restores'] == ['amqp'], 'the plant comes back through the link amqp')
deliver()
state = erp.state()
check((state['sent'], state['received'], state['waiting'], state['outOfOrder']) == (4, 4, 0, 0) and state['ok'], 'when the plant is back it takes every waiting order, in order')

erp.receive([SimpleNamespace(data={'orderNo': 100004, 'product': u'Rolled oats', 'quantityKg': 1200})])
state = erp.state()
check(state['twice'] == 1 and state['received'] == 4 and state['orders'][0]['state'] == u'Received twice, kept once' and state['ok'],
      'an order the broker delivers again is counted, not stored twice')

stored = len(db['plant'])
erp.receive([SimpleNamespace(data=d) for d in ({'orderNo': 'x'}, {'orderNo': 7, 'product': u'Muesli', 'quantityKg': 5},
                                                {'orderNo': 8, 'product': u'Oat flour', 'quantityKg': 10 ** 9}, {}, 'text')])
check(len(db['plant']) == stored, 'a message that is not an order is dropped and not stored')

link['down'] = True
broker['queue'] = [{}] * erp.QUEUE_CAP
later(erp.COOLDOWN_MS); sent = len(db['sent'])
done, message = erp.send()
check(done is False and len(db['sent']) == sent and u'25 orders' in message, 'a visitor cannot make more orders wait than the cap')
broker['queue'] = []; link['down'] = False

broker['up'] = False
later(erp.COOLDOWN_MS)
check(erp.send()[0] is False and len(db['sent']) == sent, 'when the broker does not answer, no order is made')
broker['up'] = True; broker['refuse'] = True
later(erp.COOLDOWN_MS)
check(erp.send()[0] is False and len(db['sent']) == sent, 'an order the broker did not confirm is taken off the sent list')
broker['refuse'] = False

later(erp.SCHEDULE_MS); erp.tick(); sent = len(db['sent'])
later(1000); erp.tick()
check(len(db['sent']) == sent and db['sent'][max(db['sent'])]['source'] == 'schedule', 'the ERP sends an order by itself, not more often than its schedule')
deliver(); link['down'] = True
for _ in range(20):
    later(erp.SCHEDULE_MS); erp.tick()
check(len(broker['queue']) == erp.SCHEDULE_CAP, 'the ERP stops sending by itself at its own, lower cap')
link['down'] = False; deliver()

broker['up'] = False; published = len(broker['published'])
later(erp.SCHEDULE_MS); erp.tick()
broker['up'] = True
later(erp.SCHEDULE_MS); erp.tick()
check(len(broker['published']) == published, 'after a failed scheduled order the ERP pauses')
later(erp.PAUSE_MS); erp.tick()
check(len(broker['published']) == published + 1, 'and sends again after the pause')

deliver(); state = erp.state()
check(state['waiting'] == 0 and state['ok'], 'after all this every order sent has arrived')
db['sent'][db['next']] = {'at': clock['now'] - 60000, 'product': u'Oat flour', 'kg': 600, 'source': 'visitor'}; db['next'] += 1
state = erp.state()
check(state['ok'] is False and u'missing' in state['check'], 'an order that is neither on the broker nor received is reported missing')
del db['sent'][db['next'] - 1]

first, second = sorted(db['plant'])[-2:]
db['plant'][first]['seq'], db['plant'][second]['seq'] = db['plant'][second]['seq'], db['plant'][first]['seq']
state = erp.state()
check(state['outOfOrder'] == 1 and state['ok'] is False, 'an order that arrived after a later one is reported')
check('password' not in str(state).lower(), 'the page state carries no connection details')
print('amqp: all checks passed')
