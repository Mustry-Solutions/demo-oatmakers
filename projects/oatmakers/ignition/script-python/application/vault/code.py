"""Secrets: one key in Vault, read through the Mustry Secrets module with and without its cache.

Vault (service `vault`) holds one made-up secret: the API key of a fictional ERP. The
module's provider type HashiCorp Vault is configured twice on the gateway, on the same
link (toxiproxy:8200, link `vault` of application.links):

  VaultCached    keeps a value 30 s in memory and an encrypted last-known-good copy on
                 disk, and asks Vault every 10 s whether the version changed
  VaultUncached  cache 0 s, policy STRICT: every read goes to Vault or fails

probe() runs on the SecretsProbe timer. It asks each provider for the key and signs in to
the stand-in ERP with it: oat_demo.erp_sign_in, which only knows the SHA-256 of the keys
it accepts. Where a value was served from and how old that copy is comes from the
module's own audit trail (audit profile `Secrets`, table oat_demo.secret_audit).

The key never leaves _sign_in() and _issue(): no page, log or tag gets it, only the first
eight characters of its hash. A visitor can press three fixed buttons and type nothing.
The gateway holds two Vault tokens, both files read by the `environment` provider: one
can only read the demo secrets, the other can only write this one key.
"""
import base64
import hashlib
import os
import re
from java.lang import Exception as JavaException

DATABASE = 'OatmakersDemo'
LINK = 'vault'
SECRET = 'erp-api-key'
LANES = (('cached', 'VaultCached'), ('plain', 'VaultUncached'))
CACHE_SECONDS, ROTATION_CHECK_SECONDS = 30, 10  # as configured on VaultCached
WRITE_URL = 'http://toxiproxy:8200/v1/secret/data/demo/' + SECRET
ROTATE_TOKEN = ('environment', 'VAULT_ROTATE_TOKEN')
WATCHED_SECONDS = 5    # between two probes while a page is open
IDLE_SECONDS = 60      # and while nobody looks
WATCH_SECONDS = 30     # a page counts as open this long after it last asked
ROTATE_REST_SECONDS = 30
HEAL_REST_SECONDS = 60  # doubles after every new key that did not help, up to an hour
SERVED = {'secret-read': u'Vault', 'secret-read-cached': u'Memory', 'secret-read-stale': u'Last good copy on disk', 'secret-read-failed': u'Nothing'}
ACTIONS = {'secret-read': u'Read from Vault', 'secret-read-cached': u'Served from memory', 'secret-read-stale': u'Served the last good copy',
	'secret-read-failed': u'Failed', 'secret-rotated': u'Rotation noticed', 'secret-evicted': u'Copy dropped'}
VERSION = re.compile(r'^v\d+( -> v\d+)?$')
LOG = system.util.getLogger('Oatmakers.Vault')


def _now():
	return system.date.toMillis(system.date.now())


def _memory():
	"""What the timer and the pages share. It is gone after a gateway restart, and that is fine."""
	return system.util.getGlobals().setdefault('oatmakers.vault', {
		'lanes': {}, 'watchedUntil': 0, 'probedAt': 0, 'issuedAt': 0, 'heals': 0, 'trimmedAt': 0, 'warnedAt': 0,
		'wasDown': False, 'counts': {'cached': [0, 0], 'plain': [0, 0]}, 'view': None, 'viewAt': 0})


def _hash(key):
	return hashlib.sha256(key.encode('utf-8')).hexdigest()


def _sign_in(provider):
	"""Ask a provider for the key and sign in to the ERP with it. Only the key's hash leaves this function."""
	result = {'resolved': False, 'accepted': False, 'newest': False, 'version': None, 'fingerprint': u''}
	try:
		with system.secrets.readSecretValue(provider, SECRET) as secret:
			digest = _hash(secret.getSecretAsString())
	except (Exception, JavaException) as exc:
		# During an outage this is what the page is about, so it is not a warning.
		LOG.debug('{0} gave no key: {1}'.format(provider, exc))
		return result
	result.update(resolved=True, fingerprint=digest[:8])
	try:
		for accepted, version, newest in system.db.runPrepQuery('SELECT accepted, vault_version, newest FROM oat_demo.erp_sign_in(?)', [digest], DATABASE):
			result.update(accepted=bool(accepted), version=version, newest=bool(newest))
	except (Exception, JavaException) as exc:
		LOG.warn('The stand-in ERP could not be asked: {0}'.format(exc))
	return result


def _issue(memory, now):
	"""Write a new random key to Vault and tell the ERP its hash. Returns Vault's version of it, or None."""
	memory['issuedAt'] = now
	try:
		with system.secrets.readSecretValue(*ROTATE_TOKEN) as secret:
			token = secret.getSecretAsString().strip()
		key = base64.urlsafe_b64encode(os.urandom(32)).decode('ascii').rstrip('=')
		response = system.net.httpClient(timeout=4000).post(WRITE_URL, data=system.util.jsonEncode({'data': {'value': key}}),
			headers={'X-Vault-Token': token, 'Content-Type': 'application/json'})
		if not response.good:
			raise ValueError('Vault answered %s' % response.statusCode)
		version = int(system.util.jsonDecode(response.text)['data']['version'])
		system.db.runPrepQuery('SELECT oat_demo.erp_issue_key(?, ?)', [version, _hash(key)], DATABASE)
		return version
	except (Exception, JavaException) as exc:
		if now - memory['warnedAt'] >= 600000:
			memory['warnedAt'] = now
			LOG.warn('A new key could not be written to Vault: {0}'.format(exc))
		return None


def probe():
	"""Sign in through both providers. Called every five seconds by the SecretsProbe timer."""
	memory, now = _memory(), _now()
	every = WATCHED_SECONDS if now < memory['watchedUntil'] else IDLE_SECONDS
	if now - memory['probedAt'] < every * 1000 - 500:
		return
	memory['probedAt'] = now
	down = application.links.state(LINK)['down']
	if down and not memory['wasDown']:
		memory['counts'] = {'cached': [0, 0], 'plain': [0, 0]}
	memory['wasDown'] = down
	for lane, provider in LANES:
		result = memory['lanes'][lane] = _sign_in(provider)
		if down:
			count = memory['counts'][lane]
			count[0] += 1 if result['accepted'] else 0
			count[1] += 1
	# A Vault that restarted is empty, and a new database knows no key: write one. Never while
	# the link is cut, and ever more rarely when a new key does not help (no licence, no Vault).
	if memory['lanes']['plain']['accepted']:
		memory['heals'] = 0
	elif not down and now - memory['issuedAt'] >= min(HEAL_REST_SECONDS * 2 ** memory['heals'], 3600) * 1000:
		memory['heals'] = min(memory['heals'] + 1, 6)
		if _issue(memory, now) is not None:
			LOG.info('Vault and the stand-in ERP did not agree on a key, so a new one was written.')
			for lane, provider in LANES:
				memory['lanes'][lane] = _sign_in(provider)
	if now - memory['trimmedAt'] >= 60000:
		memory['trimmedAt'] = now
		try:
			system.db.runPrepQuery('SELECT oat_demo.trim_secret_audit()', [], DATABASE)
		except (Exception, JavaException) as exc:
			LOG.warn('The audit trail could not be trimmed: {0}'.format(exc))


def rotate():
	"""The Rotate button: a new key in Vault. Returns (done, what to tell the visitor)."""
	memory, now = _memory(), _now()
	if application.links.state(LINK)['down']:
		return False, u'Vault cannot be reached, so nobody can rotate the key now. Restore the link first.'
	rest = memory['issuedAt'] + ROTATE_REST_SECONDS * 1000 - now
	if rest > 0:
		return False, u'The key was rotated a moment ago. Try again in %d seconds.' % (rest // 1000 + 1)
	version = _issue(memory, now)
	if version is None:
		return False, u'Vault did not take a new key. Try again in half a minute.'
	return True, u'Vault holds version %d of the key now. VaultCached asks for the version every %d seconds.' % (version, ROTATION_CHECK_SECONDS)


def _age(seconds):
	seconds = int(seconds)
	return (u'%d s' % seconds) if seconds < 120 else (u'%d min' % (seconds // 60))


def _detail(action, value):
	"""What an audit row says next to its action. The module's own text is only passed on when it is a version."""
	value = value or u''
	if VERSION.match(value):
		return value
	if action == 'secret-read-cached':
		return u'Younger than %d s' % CACHE_SECONDS
	if action in ('secret-read-stale', 'secret-read-failed'):
		lowered = value.lower()
		if 'licens' in lowered:
			return u'The module has no licence'
		if 'does not exist' in lowered or 'deleted' in lowered or 'destroyed' in lowered:
			return u'Vault has no such key'
		return u'Vault did not answer'
	return u''


def _view():
	"""The audit trail and the ERP's newest key, read from the database."""
	view = {'audit': [], 'served': {}, 'fresh': {}, 'erp': None}
	targets = ['%s:%s' % (provider, SECRET) for _lane, provider in LANES]
	rows = system.db.runPrepQuery("""
		SELECT audit_events_id, to_char(event_timestamp AT TIME ZONE 'Europe/Brussels', 'HH24:MI:SS'), action, action_target, action_value
		  FROM oat_demo.secret_audit WHERE action_target IN (?, ?) ORDER BY audit_events_id DESC LIMIT 60""", targets, DATABASE)
	for id_, at, action, target, value in rows:
		provider = target.split(':', 1)[0]
		if action in SERVED:
			view['served'].setdefault(provider, action)
		view['audit'].append({'id': id_, 'at': at, 'provider': provider, 'action': ACTIONS.get(action, action), 'detail': _detail(action, value)})
	for target, seconds in system.db.runPrepQuery("""
		SELECT action_target, extract(epoch FROM now() - max(event_timestamp)) FROM oat_demo.secret_audit
		 WHERE action IN ('secret-read', 'secret-rotated') AND action_target IN (?, ?) GROUP BY action_target""", targets, DATABASE):
		view['fresh'][target.split(':', 1)[0]] = max(0, int(seconds))
	for version, fingerprint, seconds in system.db.runPrepQuery(
		'SELECT vault_version, left(key_hash, 8), extract(epoch FROM now() - issued_at) FROM oat_demo.erp_key ORDER BY id DESC LIMIT 1', [], DATABASE):
		view['erp'] = (version, fingerprint, max(0, int(seconds)))
	return view


def _lane(lane, provider, result, view):
	"""One row of the page's comparison."""
	served, fresh = view['served'].get(provider), view['fresh'].get(provider)
	row = {'provider': provider, 'cache': (u'%d s in memory, last good copy on disk' % CACHE_SECONDS) if lane == 'cached' else u'None',
		'key': u'No key', 'version': u'', 'fingerprint': u'', 'from': u'Nothing', 'age': u'', 'erp': u'No key, no sign-in'}
	if not result:
		row.update(key=u'Not asked yet', **{'from': u'', 'erp': u''})
	elif result['resolved']:
		row.update(key=u'Resolved', fingerprint=result['fingerprint'], version=(u'v%d' % result['version']) if result['version'] is not None else u'',
			erp=(u'Signed in' if result['newest'] else u'Signed in with the previous key') if result['accepted'] else u'Refused: this key is out of date')
		row['from'] = SERVED.get(served if served != 'secret-read-failed' else None, u'')
		if fresh is not None:
			row['age'] = _age(fresh)
	return row


def state():
	"""Everything the Secrets page shows. A page that asks also keeps the probe at five seconds."""
	memory, now = _memory(), _now()
	memory['watchedUntil'] = now + WATCH_SECONDS * 1000
	link = application.links.state(LINK)
	if memory['view'] is None or now - memory['viewAt'] >= 1500:
		memory['viewAt'] = now
		try:
			memory['view'] = _view()
		except (Exception, JavaException) as exc:
			LOG.warn('The audit trail could not be read: {0}'.format(exc))
	view = memory['view'] or {'audit': [], 'served': {}, 'fresh': {}, 'erp': None}
	rest = max(0, memory['issuedAt'] + ROTATE_REST_SECONDS * 1000 - now) // 1000
	erp, counts = view['erp'], memory['counts']

	def during(lane):
		worked, tried = counts[lane]
		return (u'%d of %d sign-ins worked' % (worked, tried)) if tried else u'No outage yet'
	return {
		'down': link['down'], 'linkText': link['text'], 'canRotate': not link['down'] and rest == 0,
		'erpText': (u'Version %d, fingerprint %s, written %s ago' % (erp[0], erp[1], _age(erp[2]))) if erp else u'No key yet. One is written within a minute.',
		'cachedDuring': during('cached'), 'plainDuring': during('plain'),
		'lanes': [_lane(lane, provider, memory['lanes'].get(lane), view) for lane, provider in LANES],
		'audit': view['audit']}
