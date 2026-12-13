"""Links a visitor may cut.

The gateway reaches the brokers and the secret store of the module scenes through
Toxiproxy (service `toxiproxy`), never directly. A scene's page can therefore take one of
those links down for a few minutes and show what its module does about it.

A link is one entry in LINKS and one tag [default]OatMill/Links/<Name>DownUntil
(tools/demo/build_tags.py, LINKS there): the tag holds the time the outage ends, so an
outage is shared by every visitor and ends by itself. reconcile() runs on the
DemoContinuity timer: it creates the proxies that are missing and makes each proxy match
its tag, so a restarted proxy or gateway comes back in the right state.

The proxy's admin API has no login. It is only reachable inside the stack's network, and
only from here, with these fixed actions: a visitor chooses a link by name and nothing else.
"""
from java.lang import Exception as JavaException

PROXY = 'http://toxiproxy:8474'
TAGS = '[default]OatMill/Links/'
DOWN_SECONDS = 120
# name: what the pages call it, where the gateway connects (toxiproxy:<port>) and where that leads.
LINKS = {
	'amqp': {'title': u'order broker', 'listen': '0.0.0.0:5672', 'upstream': 'rabbitmq:5672'},
	'nats': {'title': u'NATS broker', 'listen': '0.0.0.0:4222', 'upstream': 'nats:4222'},
	'vault': {'title': u'secret store', 'listen': '0.0.0.0:8200', 'upstream': 'vault:8200'},
}
LOG = system.util.getLogger('Oatmakers.Links')
_pause = {'until': 0}


def _now():
	return system.date.toMillis(system.date.now())


def _tag(link):
	return TAGS + link[:1].upper() + link[1:] + 'DownUntil'


def _until(link):
	return long(system.tag.readBlocking([_tag(link)])[0].value or 0)


def _client():
	return system.net.httpClient(timeout=1500)


def _set(link, enabled):
	response = _client().post('%s/proxies/%s' % (PROXY, link), data=system.util.jsonEncode({'enabled': bool(enabled)}),
		headers={'Content-Type': 'application/json'})
	if not response.good:
		raise ValueError('the proxy answered %s' % response.statusCode)


def cut(link, seconds=DOWN_SECONDS):
	"""Take a link down for a while. Returns (done, what to tell the visitor)."""
	if link not in LINKS:
		return False, u'There is no such link.'
	title, now = LINKS[link]['title'], _now()
	if now < _until(link):
		return False, u'The link to the %s is down already.' % title
	try:
		_set(link, False)
	except (Exception, JavaException) as exc:
		LOG.warn('The link {0} could not be cut: {1}'.format(link, exc))
		return False, u'The link to the %s could not be cut. Try again.' % title
	system.tag.writeBlocking([_tag(link)], [now + int(seconds) * 1000])
	application.telemetry.count('links.cut', {'link': link})
	return True, u'The link to the %s is down for %d minutes.' % (title, int(seconds) // 60)


def restore(link):
	"""Bring a link back before its outage ends. Returns (done, what to tell the visitor)."""
	if link not in LINKS:
		return False, u'There is no such link.'
	system.tag.writeBlocking([_tag(link)], [0])
	try:
		_set(link, True)
	except (Exception, JavaException) as exc:
		LOG.warn('The link {0} could not be restored: {1}'.format(link, exc))
		return False, u'The link to the %s comes back within a few seconds.' % LINKS[link]['title']
	return True, u'The link to the %s is back.' % LINKS[link]['title']


def state(link):
	"""For a page: is the link down, and for how long."""
	left = max(0, _until(link) - _now()) // 1000 if link in LINKS else 0
	return {'down': left > 0, 'secondsLeft': left,
		'text': (u'Down for another %d:%02d.' % (left // 60, left % 60)) if left else u'Up.'}


def reconcile():
	"""Make every proxy exist and match its tag. Called every second by application.demo.tick()."""
	now = _now()
	if not LINKS or now < _pause['until']:
		return
	try:
		proxies = system.util.jsonDecode(_client().get(PROXY + '/proxies').text)
		for link, spec in LINKS.items():
			enabled = now >= _until(link)
			if link not in proxies:
				created = _client().post(PROXY + '/proxies', headers={'Content-Type': 'application/json'}, data=system.util.jsonEncode(
					{'name': link, 'listen': spec['listen'], 'upstream': spec['upstream'], 'enabled': enabled}))
				if not created.good:
					raise ValueError('the proxy answered %s for %s' % (created.statusCode, link))
			elif bool(proxies[link].get('enabled')) != enabled:
				_set(link, enabled)
	except (Exception, JavaException) as exc:
		# No proxy, no scenes: look again in half a minute instead of every second.
		_pause['until'] = now + 30000
		LOG.warn('The link proxy is not reachable, the links stay as they are: {0}'.format(exc))
