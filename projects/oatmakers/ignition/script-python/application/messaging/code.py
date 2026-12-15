"""Plant messages over NATS, and what happens to them when the broker cannot be reached.

The gateway timer PlantMessages publishes a reading of one production line every two
seconds to the JetStream stream OATMILL, with the Mustry NATS module, on connection `Nats`.
That connection reaches the broker through the link `nats` of application.links, which a
visitor may cut, and has store and forward on: while the broker cannot be reached the
module keeps the readings in a queue on the gateway's disk and sends them, in order, when
it is back.

Connection `NatsMonitor` goes straight to the broker, not through the link. The NATS page
reads the stream with it, also while the link is cut, and the gateway makes the stream and
the Key-Value bucket with it when they are missing. The bucket `oatmill` holds the state
and the throughput of each line; the module shows it as the tag provider [NatsKV].

A visitor only cuts and restores the link. Nothing a visitor types or chooses reaches the
broker.

After an outage the module tries the broker again 1, 2, 4, 8 and 16 seconds after the one
before, then every 30 seconds. cut() therefore takes the link down for a little under two
minutes: it is back shortly before the attempt of the second minute.
"""
from java.lang import Exception as JavaException
from java.time import Instant

PUBLISH = 'Nats'
MONITOR = 'NatsMonitor'
LINK = 'nats'
STREAM = 'OATMILL'
SUBJECT = 'oatmill.line%d.reading'
BUCKET = 'oatmill'
PROVIDER = '[NatsKV]'
COUNTER = '[default]OatMill/Nats/Published'
LINE_TAGS = '[default]OatmakersDemo/Line%d/'
LINES = {1: u'Rolling line 01', 2: u'Cutting line 02', 3: u'Milling line 03'}
PUBLISH_MS = 2000
ENSURE_MS = 15000
NEWEST = 8
DOWN_SECONDS = 117
# A publish gets its answer from the stream within the connection's request timeout (2 s) or
# is queued, so a reading stored later than this after it was published came from the queue.
QUEUED_MS = 2500
# The stream is bounded: the newest 1,000 readings, at most a day old, at most 2 MB.
STREAM_CONFIG = {'name': STREAM, 'description': 'Line readings of the Oatmakers plant', 'subjects': ['oatmill.>'],
	'retention': 'limits', 'storage': 'file', 'discard': 'old', 'num_replicas': 1, 'allow_direct': True,
	'max_msgs': 1000, 'max_bytes': 2 * 1024 * 1024, 'max_msg_size': 4096,
	'max_age': 24 * 3600 * 1000000000, 'duplicate_window': 300 * 1000000000}
DIFFERENT_CONFIG = 10058  # JetStream: the stream exists with other settings
LOG = system.util.getLogger('Oatmakers.Messaging')
EMPTY = {'at': 0, 'published': 0, 'newest': None, 'waiting': 0, 'missing': None, 'held': 0, 'oldest': None,
	'connected': False, 'broker': False, 'forwarded': 0, 'setAside': 0, 'rows': [], 'written': {}, 'problem': u'', 'outage': None}
# The readings of one outage are read back from the stream once its queue is sent; an outage
# queues about 60 (117 s, one every 2 s). Beyond this many the stream is not read further.
OUTAGE_READS = 400

_run = {'ready': False, 'ensureAt': 0, 'publishAt': 0, 'turn': 0, 'number': 0, 'warnedAt': 0}
_first = {'sequence': 0, 'number': None}
_rows = {}
_bucket = {}
_queued = set()  # numbers the module said it put in the queue
_outage = {'first': None, 'last': None}  # the numbers queued since the queue was last empty
# What the timer last saw, for the page. Kept in the gateway's globals, not in this module:
# a project save loads this module anew, and a page must never read a copy the timer left.
_latest = system.util.getGlobals().setdefault('Oatmakers.Messaging', {'snapshot': EMPTY})


def _now():
	return system.date.toMillis(system.date.now())


def _warn(text):
	"""At most one warning a minute: the timer runs every second."""
	now = _now()
	if now >= _run['warnedAt'] + 60000:
		_run['warnedAt'] = now
		LOG.warn(text)


def _published():
	"""The number of the last reading the gateway published."""
	return max(long(system.tag.readBlocking([COUNTER])[0].value or 0), _run['number'])


def _ensure():
	"""Make the stream and the bucket when they are missing. Both calls change nothing when they exist."""
	if not system.nats.isConnected(MONITOR):
		return False
	# The module has no function that makes a stream, so this asks the JetStream API itself.
	answer = system.nats.request(MONITOR, '$JS.API.STREAM.CREATE.' + STREAM, STREAM_CONFIG)['data']
	if answer.get('error') and answer['error'].get('err_code') == DIFFERENT_CONFIG:
		answer = system.nats.request(MONITOR, '$JS.API.STREAM.UPDATE.' + STREAM, STREAM_CONFIG)['data']
	if answer.get('error'):
		raise ValueError('the broker refused stream %s: %s' % (STREAM, answer['error'].get('description')))
	system.nats.kvCreateBucket(MONITOR, BUCKET, history=1, storage='FILE')
	_bucket.clear()  # a bucket that was made again is empty: write every key again
	return True


def _publish(now):
	"""Publish the reading of the next line, and write its state and throughput to the bucket."""
	line = sorted(LINES)[_run['turn'] % len(LINES)]
	_run['turn'] += 1
	base = LINE_TAGS % line
	state, rate, temperature = [q.value for q in system.tag.readBlocking([base + 'State', base + 'Throughput', base + 'Temperature'])]
	if state is None:
		return  # the simulation has not written its tags yet
	number = _published() + 1
	reading = {'number': number, 'line': line, 'state': unicode(state), 'rate': int(round(rate or 0)),
		'temperature': round(float(temperature or 0), 1), 'at': now}
	# Stored by the stream, or queued on disk when the broker cannot be reached. The message id
	# lets the stream drop a reading it already has, should the queue send one twice.
	answer = system.nats.jetStreamPublish(PUBLISH, SUBJECT % line, reading, messageId='reading-%d' % number,
		expectedStream=STREAM, storeAndForward=True)
	_run['number'] = number
	if answer.get('queued'):
		if len(_queued) > 5000:
			_queued.clear()
		_queued.add(number)
		_outage['first'] = _outage['first'] or number
		_outage['last'] = number
	system.tag.writeBlocking([COUNTER], [number])
	try:
		for key, value in (('line%d.state' % line, reading['state']), ('line%d.rate' % line, reading['rate'])):
			if _bucket.get(key) != value:
				system.nats.kvPut(MONITOR, BUCKET, key, value)
				_bucket[key] = value
	except (Exception, JavaException) as exc:
		# The bucket is written straight to the broker, without a queue: a value that could not
		# be written is written on the line's next turn. A broker that answers has lost the bucket.
		if system.nats.isConnected(MONITOR):
			_run['ready'] = False
		_warn('The bucket {0} could not be written: {1}'.format(BUCKET, exc))


def _clock(millis):
	return system.date.format(system.date.fromMillis(long(millis)), 'HH:mm:ss')


def _row(message):
	"""One reading as the stream holds it, for the page."""
	data = message['data'] if hasattr(message['data'], 'get') else {}
	stored = Instant.parse(message['timestamp']).toEpochMilli()
	at = long(data.get('at') or stored)
	waited = max(0, stored - at)
	queued = data.get('number') in _queued or waited >= QUEUED_MS
	return {'sequence': long(message['sequence']), 'number': data.get('number'), 'line': LINES.get(data.get('line'), u''),
		'state': data.get('state') or u'', 'rate': data.get('rate'), 'published': _clock(at), 'stored': _clock(stored),
		'route': u'Queued first' if queued else u'Direct', 'waited': u'%d:%02d' % (waited // 60000, waited // 1000 % 60)}


def _observe(now):
	"""Read the queue on the gateway and the stream on the broker, and compare the two."""
	last = dict(EMPTY, **_latest['snapshot'])
	connection = system.nats.getConnectionInfo(PUBLISH)
	queue = connection['storeAndForward']
	waiting = int(queue['messages'])
	seen = dict(last, at=now, published=_published(), waiting=waiting, connected=bool(connection['connected']),
		forwarded=int(queue.get('sent') or 0), setAside=int(queue.get('deadLetters') or 0),
		written=dict(_bucket), broker=False, problem=u'')
	try:
		stream = system.nats.getStreamInfo(MONITOR, STREAM)
	except (Exception, JavaException):
		if system.nats.isConnected(MONITOR):
			_run['ready'] = False  # the broker answers but the stream is gone: make it again
			seen['problem'] = u'The broker has no stream OATMILL. The gateway makes it again within 15 seconds.'
		else:
			seen['problem'] = u'The broker does not answer the monitor connection, so the numbers of the stream are the last ones read.'
		_latest['snapshot'] = seen
		return
	held, firstSequence, lastSequence = int(stream['messages']), long(stream['firstSequence']), long(stream['lastSequence'])
	seen.update(broker=True, held=held)
	if not held:
		_rows.clear()
		seen.update(newest=None, oldest=None, missing=None, rows=[])
		_latest['snapshot'] = seen
		return
	if _first['sequence'] != firstSequence:
		message = system.nats.getMessage(MONITOR, STREAM, firstSequence, payloadFormat='JSON')
		if message is None:
			return  # the stream dropped its oldest reading meanwhile: look again next second
		_first.update(sequence=firstSequence, number=_row(message)['number'])
	wanted = range(max(firstSequence, lastSequence - NEWEST + 1), lastSequence + 1)
	for sequence in wanted:
		if sequence not in _rows:
			message = system.nats.getMessage(MONITOR, STREAM, sequence, payloadFormat='JSON')
			if message is not None:
				_rows[sequence] = _row(message)
	for sequence in [s for s in _rows if s not in wanted]:
		del _rows[sequence]
	rows = [_rows[s] for s in sorted(_rows, reverse=True)]
	newest, oldest = rows[0]['number'] if rows else None, _first['number']
	seen.update(rows=rows, newest=newest, oldest=oldest)
	if newest is not None:
		# A gateway that lost its counter goes on from the newest number in the stream.
		_run['number'] = max(_run['number'], long(newest))
		seen['published'] = _published()
	# Every number from the oldest reading the stream holds up to the last one published must be
	# in the stream or in the queue. The queue is read before and after the stream: while it is
	# being sent, a reading can be counted in both, and that moment is skipped.
	steady = int(system.nats.getConnectionInfo(PUBLISH)['storeAndForward']['messages']) == waiting
	if steady and oldest is not None:
		seen['missing'] = max(0, seen['published'] - long(oldest) + 1 - held - waiting)
	if steady and not waiting and _outage['first'] is not None:
		seen['outage'] = _replay(firstSequence, lastSequence)
	_latest['snapshot'] = seen


def _replay(firstSequence, lastSequence):
	"""The queue of an outage has been sent: find its readings in the stream, newest first, and
	say whether every one arrived, in the order it was published."""
	first, last = _outage['first'], _outage['last']
	_outage.update(first=None, last=None)
	found, sequence = [], lastSequence
	while sequence >= max(firstSequence, lastSequence - OUTAGE_READS + 1):
		message = system.nats.getMessage(MONITOR, STREAM, sequence, payloadFormat='JSON')
		data = message['data'] if message is not None and hasattr(message['data'], 'get') else {}
		number = data.get('number')
		if number is not None and number < first:
			break
		if number is not None and number <= last:
			stored = Instant.parse(message['timestamp']).toEpochMilli()
			found.append((long(number), max(0, stored - long(data.get('at') or stored))))
		sequence -= 1
	found.reverse()  # in the order of the stream
	numbers = [number for number, waited in found]
	return {'first': first, 'last': last, 'arrived': len(set(numbers)), 'inOrder': numbers == sorted(numbers),
		'longest': max([waited for number, waited in found] or [0]), 'at': _now()}


def tick():
	"""Called every second by the gateway timer PlantMessages."""
	now = _now()
	try:
		if not _run['ready'] and now >= _run['ensureAt']:
			_run['ensureAt'] = now + ENSURE_MS
			_run['ready'] = _ensure()
		_observe(now)
		# Only publish once the stream is known to exist: the queue sets aside what a broker refuses.
		# From then on a broker that is away changes nothing here, the readings go to the queue.
		if _run['ready'] and now >= _run['publishAt']:
			_run['publishAt'] = now + PUBLISH_MS
			_publish(now)
	except (Exception, JavaException) as exc:
		_run['ready'] = False
		_latest['snapshot'] = dict(EMPTY, **dict(_latest['snapshot'], problem=u'The NATS module did not answer. The gateway tries again in a moment.'))
		_warn('The plant messages could not be published or read: {0}'.format(exc))


def cut():
	"""Take the link to the broker down. Returns (done, what to tell the visitor)."""
	done, message = application.links.cut(LINK, DOWN_SECONDS)
	if done:
		message = u'The link to the broker is down for two minutes. The gateway keeps publishing: see the readings wait.'
	return done, message


def restore():
	"""Bring the link back early. Returns (done, what to tell the visitor)."""
	done, message = application.links.restore(LINK)
	if done:
		message = u'The link is back. The module tries the broker again within 30 seconds and then sends what waited.'
	return done, message


def _count(value):
	return u'{0:,}'.format(value) if value is not None else u'-'


def state():
	"""Everything the NATS page shows."""
	link = application.links.state(LINK)
	seen = dict(EMPTY, **_latest['snapshot'])
	age = (_now() - seen['at']) // 1000
	if seen['connected']:
		connection = u'Connected to the broker.'
	elif link['down']:
		connection = u'Not connected. The readings wait on the gateway.'
	else:
		connection = u'Not connected yet. The module tries again within 30 seconds.'
	result = {'down': link['down'], 'linkText': link['text'], 'rows': seen['rows'], 'connectionText': connection,
		'publishedText': u'No. ' + _count(seen['published']),
		'newestText': (u'No. ' + _count(seen['newest'])) if seen['newest'] is not None else u'Nothing yet',
		'waitingText': _count(seen['waiting']),
		'missingText': _count(seen['missing']) if seen['missing'] is not None else u'Nothing to compare yet',
		'forwardedText': _count(seen['forwarded']), 'checkText': u'', 'outageText': u'', 'problem': seen['problem'], 'bucket': []}
	if age >= 10:
		result['problem'] = u'The gateway timer PlantMessages is not running, so these numbers are old.'
	elif seen['setAside'] and not result['problem']:
		result['problem'] = (u'The broker refused {0} readings and the module set them aside. They are listed on the '
			u'NATS Store & Forward page of the gateway.').format(_count(seen['setAside']))
	if seen['missing'] is not None and seen['oldest'] is not None:
		result['checkText'] = (u'Counted from no. {0}, the oldest reading the stream still holds, to no. {1}: {2} numbers. '
			u'{3} are in the stream and {4} wait on the gateway. That leaves {5} missing.').format(
			_count(seen['oldest']), _count(seen['published']), _count(seen['published'] - seen['oldest'] + 1),
			_count(seen['held']), _count(seen['waiting']), _count(seen['missing']))
	outage = seen['outage']
	if outage:
		expected = outage['last'] - outage['first'] + 1
		if outage['arrived'] == expected and outage['inOrder']:
			found = u'All {0} are in the stream, in the order they were published.'.format(_count(expected))
		elif outage['arrived'] == expected:
			found = u'All {0} are in the stream, but not in the order they were published.'.format(_count(expected))
		else:
			found = u'{0} of {1} are in the stream.'.format(_count(outage['arrived']), _count(expected))
		result['outageText'] = (u'Last outage: readings no. {1} to no. {2} waited on the gateway until {0}. {3} '
			u'The longest waited {4}:{5:02d}. Read back from the stream once the queue was empty.').format(
			_clock(outage['at']), _count(outage['first']), _count(outage['last']), found,
			outage['longest'] // 60000, outage['longest'] // 1000 % 60)
	keys = [(line, member) for line in sorted(LINES) for member in ('state', 'rate')]
	tags = system.tag.readBlocking(['%sline%d/%s' % (PROVIDER, line, member) for line, member in keys])
	for (line, member), tag in zip(keys, tags):
		key = 'line%d.%s' % (line, member)
		written = seen['written'].get(key)
		result['bucket'].append({'key': key, 'written': u'' if written is None else unicode(written),
			'tag': '%sline%d/%s' % (PROVIDER, line, member), 'value': u'' if tag.value is None else unicode(tag.value),
			'quality': unicode(tag.quality).split('(')[0]})
	return result
