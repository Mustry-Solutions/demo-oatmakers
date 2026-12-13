"""Checks of application.vault, the scene behind the Secrets page, without a gateway or a Vault.

The module is Jython. It runs here with stand-ins: a clock, a Vault that can be out of
reach, two secret providers (one that keeps a copy, one that does not), the stand-in ERP
and the module's audit table.
"""
import hashlib
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'projects/oatmakers/ignition/script-python/application/vault/code.py'

clock = {'now': 10_000_000}
store = {'key': None, 'version': 0, 'writes': [], 'takes': True}    # Vault
link = {'down': False}
copy = {}                                                            # what the cached provider last read
erp = []                                                             # (version, hash), newest last
audit, memory, queries, logged = [], {}, [], []


class Plaintext(object):
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.value = None

    def getSecretAsString(self):
        return self.value


def read_secret(provider, name):
    if provider == 'environment':
        return Plaintext({'VAULT_ROTATE_TOKEN': 'rotate-token\n'}[name])
    assert name == 'erp-api-key'
    if not link['down'] and store['key'] is not None:
        copy['key'] = store['key']
        audit.append((provider, 'secret-read', 'v%d' % store['version']))
        return Plaintext(store['key'])
    if provider == 'VaultCached' and link['down'] and 'key' in copy:
        audit.append((provider, 'secret-read-stale', 'Vault at http://toxiproxy:8200 is unreachable'))
        return Plaintext(copy['key'])
    audit.append((provider, 'secret-read-failed', "Secret 'erp-api-key' does not exist in Vault" if not link['down'] else 'unreachable'))
    raise IOError('no secret')


def vault_post(url, data=None, headers=None):
    store['writes'].append((url, headers))
    if link['down']:
        raise IOError('connection refused')
    if not store['takes'] or headers.get('X-Vault-Token') != 'rotate-token':
        return SimpleNamespace(good=False, statusCode=403, text='')
    store['key'] = json.loads(data)['data']['value']
    store['version'] += 1
    return SimpleNamespace(good=True, statusCode=200, text=json.dumps({'data': {'version': store['version']}}))


def run_query(sql, args, db):
    queries.append((sql, args))
    assert db == 'OatmakersDemo'
    if 'erp_issue_key' in sql:
        erp.append(tuple(args))
        return [[None]]
    if 'erp_sign_in' in sql:
        known = [version for version, digest in erp if digest == args[0]]
        newest = bool(erp) and erp[-1][1] == args[0]
        return [(newest or (len(erp) > 1 and erp[-2][1] == args[0]), known[-1] if known else None, newest)]
    if 'trim_secret_audit' in sql:
        return [[None]]
    if 'extract(epoch FROM now() - max(event_timestamp))' in sql:
        return [('VaultCached:erp-api-key', 42.7)]
    if 'FROM oat_demo.erp_key' in sql:
        return [(erp[-1][0], erp[-1][1][:8], 5.2)] if erp else []
    assert args == ['VaultCached:erp-api-key', 'VaultUncached:erp-api-key']
    return [(len(audit) - n, '10:00:00', action, provider + ':erp-api-key', value) for n, (provider, action, value) in enumerate(reversed(audit))][:60]


system = SimpleNamespace(
    util=SimpleNamespace(getLogger=lambda name: SimpleNamespace(warn=lambda *a: logged.append(a), info=lambda *a: None, debug=lambda *a: None),
                         getGlobals=lambda: memory, jsonEncode=json.dumps, jsonDecode=json.loads),
    date=SimpleNamespace(now=lambda: clock['now'], toMillis=lambda value: value),
    secrets=SimpleNamespace(readSecretValue=read_secret),
    db=SimpleNamespace(runPrepQuery=run_query),
    net=SimpleNamespace(httpClient=lambda timeout: SimpleNamespace(post=vault_post)))
application = SimpleNamespace(links=SimpleNamespace(state=lambda name: {'down': link['down'], 'secondsLeft': 0, 'text': u'Down.' if link['down'] else u'Up.'}))

java = types.ModuleType('java'); java.lang = types.ModuleType('java.lang'); java.lang.Exception = Exception
sys.modules.update({'java': java, 'java.lang': java.lang})
vault = types.ModuleType('vault')
vault.__dict__.update(system=system, application=application, long=int, unicode=str)
exec(compile(SOURCE.read_text(), str(SOURCE), 'exec'), vault.__dict__)


def check(ok, message):
    if not ok:
        raise AssertionError(message)
    print('ok', message)


def later(seconds):
    clock['now'] += seconds * 1000


def lanes():
    return {row['provider']: row for row in vault.state()['lanes']}


check(vault.state()['lanes'][0]['key'] == u'Not asked yet' and vault.state()['erpText'].startswith(u'No key yet'), 'before the first probe the page says so')

# An empty Vault: the first probe finds no key and writes one.
vault.probe()
first = store['key']
check(store['version'] == 1 and erp == [(1, hashlib.sha256(first.encode()).hexdigest())], 'an empty Vault gets a key, and the ERP gets its hash and never the key')
check(len(first) >= 40 and store['writes'][0] == ('http://toxiproxy:8200/v1/secret/data/demo/erp-api-key', {'X-Vault-Token': 'rotate-token', 'Content-Type': 'application/json'}),
      'the key is random, and written through the proxy with the rotate token, stripped of its line break')

later(2); vault.probe()
check(store['version'] == 1 and len(audit) == 4, 'a page that is open keeps the probe at five seconds, not faster')
later(4); vault.probe()
state = vault.state()
both = lanes()
check(all(row['key'] == u'Resolved' and row['erp'] == u'Signed in' and row['version'] == u'v1' and row['fingerprint'] == erp[0][1][:8] for row in both.values()),
      'with Vault in reach both providers resolve the key and sign in')
check(first not in json.dumps(state) and erp[0][1] not in json.dumps(state) and not any(first in str(q) for q in queries),
      'neither the key nor its full hash reaches the page, and the key never reaches the database')
check(both['VaultCached']['from'] == u'Vault' and both['VaultCached']['age'] == u'42 s', 'where a value came from and its age are the module\'s own audit records')

# The link is cut: one provider answers from its copy, the other has nothing.
link['down'] = True
done, message = vault.rotate()
check(done is False and store['version'] == 1 and len(store['writes']) == 1, 'nobody rotates through a link that is down')
for _ in range(3):
    later(5); vault.probe()
state, both = vault.state(), lanes()
check(both['VaultCached']['erp'] == u'Signed in' and both['VaultCached']['from'] == u'Last good copy on disk', 'without Vault the cached provider still signs in, from its last good copy')
check(both['VaultUncached']['key'] == u'No key' and both['VaultUncached']['erp'] == u'No key, no sign-in' and both['VaultUncached']['from'] == u'Nothing', 'and the provider without a cache does not')
check(state['cachedDuring'] == u'3 of 3 sign-ins worked' and state['plainDuring'] == u'0 of 3 sign-ins worked' and state['canRotate'] is False, 'the outage is counted per provider')
check(store['version'] == 1 and len(store['writes']) == 1, 'a key that cannot be read during an outage is not replaced')
check(all(row['detail'] in (u'Vault did not answer', u'v1', u'Vault has no such key') for row in state['audit']) and u'toxiproxy' not in json.dumps(state['audit']),
      'the audit grid shows versions and fixed words, never the module\'s raw error text')

# The link is back: a rotation, and the ERP accepts the old key for a while.
link['down'] = False
later(vault.ROTATE_REST_SECONDS); vault.probe()
done, message = vault.rotate()
check(done and store['version'] == 2 and store['key'] != first and erp[-1][0] == 2 and u'version 2' in message, 'a rotation writes a new key to Vault and tells the ERP')
check(vault.rotate()[0] is False and store['version'] == 2, 'the key cannot be rotated again at once')
later(vault.ROTATE_REST_SECONDS)
check(vault.state()['canRotate'] and vault.rotate()[0] and store['version'] == 3, 'after half a minute it can')

store['takes'] = False
later(vault.ROTATE_REST_SECONDS)
done, message = vault.rotate()
check(done is False and store['version'] == 3 and len(erp) == 3 and len(logged) == 1, 'when Vault refuses the write nothing changes at the ERP, and it is logged')
store['takes'] = True

# A Vault that restarted is empty: the probe heals it, but ever more slowly when that does not help.
store.update(key=None, version=0)
writes = len(store['writes'])
later(vault.HEAL_REST_SECONDS); vault.probe()
check(store['version'] == 1 and erp[-1][0] == 1 and lanes()['VaultUncached']['erp'] == u'Signed in', 'a restarted Vault gets a new key by itself, and both providers sign in with it')
later(5); vault.probe()
check(len(store['writes']) == writes + 1, 'and then it is left alone')

store['takes'] = False; store.update(key=None)
attempts = []
for _ in range(240):                 # twenty minutes of probes
    later(5); vault.state(); before = len(store['writes']); vault.probe()
    if len(store['writes']) > before:
        attempts.append(clock['now'])
gaps = [(b - a) // 1000 for a, b in zip(attempts, attempts[1:])]
check(len(attempts) <= 6 and gaps == sorted(gaps) and gaps[-1] > gaps[0], 'a Vault that keeps refusing is asked ever more rarely')

later(120); before = len(audit); vault.probe(); later(30); vault.probe()
check(len(audit) == before + 2, 'when no page is open the probe runs once a minute')
check(any('trim_secret_audit' in sql for sql, args in queries), 'the audit trail is trimmed')
print('vault: all checks passed')
