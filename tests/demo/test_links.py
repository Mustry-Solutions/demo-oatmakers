"""Checks of application.links, the links a visitor may cut, without a gateway or a proxy.

Stand-ins: a clock, the end-time tags and a Toxiproxy admin API that records what it is told.
"""
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'projects/oatmakers/ignition/script-python/application/links/code.py'

clock = {'now': 5_000_000}
tags = {}
proxy = {'up': True, 'proxies': {}, 'calls': 0}
counted = []    # what application.telemetry was asked to count


class Client(object):
    def _answer(self, status, body=''):
        return SimpleNamespace(good=200 <= status < 300, statusCode=status, text=json.dumps(body))

    def get(self, url):
        proxy['calls'] += 1
        if not proxy['up']:
            raise IOError('connection refused')
        return self._answer(200, proxy['proxies'])

    def post(self, url, data=None, headers=None):
        proxy['calls'] += 1
        if not proxy['up']:
            raise IOError('connection refused')
        body, name = json.loads(data), url.rsplit('/', 1)[1]
        if name == 'proxies':
            proxy['proxies'][body['name']] = body
            return self._answer(201, body)
        if name not in proxy['proxies']:
            return self._answer(404)
        proxy['proxies'][name].update(body)
        return self._answer(200, proxy['proxies'][name])


system = SimpleNamespace(
    util=SimpleNamespace(getLogger=lambda name: SimpleNamespace(warn=lambda *a: None), jsonEncode=json.dumps, jsonDecode=json.loads),
    date=SimpleNamespace(now=lambda: clock['now'], toMillis=lambda value: value),
    tag=SimpleNamespace(readBlocking=lambda paths: [SimpleNamespace(value=tags.get(p, 0)) for p in paths],
                        writeBlocking=lambda paths, values: tags.update(zip(paths, values))),
    net=SimpleNamespace(httpClient=lambda timeout: Client()))

java = types.ModuleType('java'); java.lang = types.ModuleType('java.lang'); java.lang.Exception = Exception
sys.modules.update({'java': java, 'java.lang': java.lang})
links = types.ModuleType('links')
application = SimpleNamespace(telemetry=SimpleNamespace(count=lambda name, labels=None, amount=1: counted.append((name, labels))))
links.__dict__.update(system=system, application=application, long=int, unicode=str)
exec(compile(SOURCE.read_text(), str(SOURCE), 'exec'), links.__dict__)
SCENE_LINKS = dict(links.LINKS)
links.LINKS.clear()   # the checks below use a link of their own


def check(ok, message):
    if not ok:
        raise AssertionError(message)
    print('ok', message)


check({name: spec['upstream'] for name, spec in SCENE_LINKS.items()} == {'amqp': 'rabbitmq:5672', 'nats': 'nats:4222', 'vault': 'vault:8200'}, 'the scenes register their links')
links.reconcile()
check(proxy['calls'] == 0, 'without links the proxy is never called')
links.LINKS['broker'] = {'title': u'broker', 'listen': '0.0.0.0:4222', 'upstream': 'nats:4222'}
TAG = '[default]OatMill/Links/BrokerDownUntil'

links.reconcile()
check(proxy['proxies']['broker'] == {'name': 'broker', 'listen': '0.0.0.0:4222', 'upstream': 'nats:4222', 'enabled': True}, 'a missing proxy is created, up')
check(links.cut('vault')[0] is False and links.restore('vault')[0] is False and links.state('vault')['down'] is False, 'a link that is not in LINKS cannot be cut')

done, message = links.cut('broker')
check(done and proxy['proxies']['broker']['enabled'] is False and tags[TAG] == clock['now'] + links.DOWN_SECONDS * 1000, 'cutting disables the proxy at once and sets when it ends')
check(links.cut('broker')[0] is False and links.state('broker') == {'down': True, 'secondsLeft': 120, 'text': u'Down for another 2:00.'}, 'a link that is down cannot be cut again')

proxy['proxies']['broker']['enabled'] = True   # the proxy restarted and forgot
links.reconcile()
check(proxy['proxies']['broker']['enabled'] is False, 'a proxy that forgot the outage is put down again')
clock['now'] += links.DOWN_SECONDS * 1000
links.reconcile()
check(proxy['proxies']['broker']['enabled'] is True and links.state('broker')['down'] is False, 'the outage ends by itself')

links.cut('broker')
check(links.restore('broker')[0] and proxy['proxies']['broker']['enabled'] is True and tags[TAG] == 0, 'a link can be brought back early')

proxy['up'] = False
check(links.cut('broker')[0] is False and tags[TAG] == 0, 'when the proxy is away nothing is marked as cut')
check(counted == [('links.cut', {'link': 'broker'})] * 2, 'each cut is counted once for the Observability page; a refused or failed cut is not')
links.reconcile(); calls = proxy['calls']
links.reconcile(); clock['now'] += 5000; links.reconcile()
check(proxy['calls'] == calls, 'an unreachable proxy is left alone for half a minute')
proxy['up'] = True; clock['now'] += 30000; links.reconcile()
check(proxy['calls'] > calls, 'and then tried again')
listens = [spec['listen'] for spec in SCENE_LINKS.values()]
check(all(set(spec) == {'title', 'listen', 'upstream'} for spec in SCENE_LINKS.values()) and len(set(listens)) == len(listens),
      'every link of a scene names its title and upstream, and has its own port on the proxy')
print('links: all checks passed')
