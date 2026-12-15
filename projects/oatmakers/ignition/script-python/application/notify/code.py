"""Alarm notifications: the staged kiln fan trip, the two receiving channels and what they got.

The Mustry Alarm Notifications module delivers the alarms of pipeline `Mill` to the
notification profile `ControlRoom` (three attempts) and falls back to `OnCall`. Both
profiles are webhooks, and their receiver is this project's own WebDev endpoint
(api/notify). So the Notifications page shows every attempt and the answer it got, and
nothing leaves the gateway.

The trip and the channel outage are shared by everyone looking at the demo, like the
plant itself: they are two tags under [default]OatMill/Notify that hold an end time.
"""
from java.lang import Exception as JavaException

DATABASE = 'OatmakersDemo'
TAGS = '[default]OatMill/Notify/'
TRIP_SECONDS = 45
TRIP_REST_SECONDS = 30  # between two trips, so the plant is not tripped all day
DOWN_SECONDS = 180
ACK_URL = 'http://localhost:8088/data/mustry-notify/callback/ack'
CHANNELS = {'control-room': u'Control room', 'on-call': u'On-call phone'}
ANSWERS = {200: u'200 received', 503: u'503 no answer'}
LOG = system.util.getLogger('Oatmakers.Notify')


def _now():
	return system.date.toMillis(system.date.now())


def _ends(*names):
	return [long(q.value or 0) for q in system.tag.readBlocking([TAGS + name for name in names])]


def receive(channel, body):
	"""One delivery attempt arrived on a channel. Returns the HTTP status that channel answers."""
	if channel not in CHANNELS or not hasattr(body, 'get'):
		return 400
	down = channel == 'control-room' and _now() < _ends('ControlRoomDownUntil')[0]
	status = 503 if down else 200

	def text(key):
		value = body.get(key)
		return u'' if value is None else unicode(value)
	try:
		count = int(text('count') or 1)
	except ValueError:
		count = 1
	system.db.runPrepQuery('SELECT oat_demo.record_notification(?, ?, ?, ?, ?, ?, ?, ?, ?)', [
		channel, status, text('eventId'), text('summary'), text('displayPath'), text('priority'), count,
		text('recipient'), text('ackToken')], DATABASE)
	application.telemetry.count('notification.attempts', {'channel': channel, 'answer': status})
	return status


def trip():
	"""Trip kiln fan FN401 for a while. Returns (done, what to tell the visitor)."""
	now, until = _now(), _ends('TripUntil')[0]
	if now < until:
		return False, u'The kiln fan is tripped already.'
	rest = until + TRIP_REST_SECONDS * 1000 - now
	if rest > 0:
		return False, u'The fan was reset a moment ago. Try again in %d seconds.' % (rest // 1000 + 1)
	system.tag.writeBlocking([TAGS + 'TripUntil'], [now + TRIP_SECONDS * 1000])
	return True, u'Six alarms are raised. The fan resets by itself in %d seconds.' % TRIP_SECONDS


def breakChannel():
	"""The control room stops answering for a few minutes. Returns (done, what to tell the visitor)."""
	now = _now()
	if now < _ends('ControlRoomDownUntil')[0]:
		return False, u'The control room is down already.'
	system.tag.writeBlocking([TAGS + 'ControlRoomDownUntil'], [now + DOWN_SECONDS * 1000])
	return True, u'The control room answers 503 for %d minutes. Trip the kiln and see where the message goes.' % (DOWN_SECONDS // 60)


def restoreChannel():
	system.tag.writeBlocking([TAGS + 'ControlRoomDownUntil'], [0])
	return True, u'The control room answers again.'


def status():
	"""The trip and the channel, read from their two tags. Also shown on the Observability page."""
	now = _now()
	tripUntil, downUntil = _ends('TripUntil', 'ControlRoomDownUntil')
	tripLeft, downLeft = max(0, tripUntil - now) // 1000, max(0, downUntil - now) // 1000
	rest = max(0, tripUntil + TRIP_REST_SECONDS * 1000 - now) // 1000
	return {
		'tripped': tripLeft > 0, 'canTrip': rest == 0, 'down': downLeft > 0,
		'tripText': (u'Tripped. Resets in %d s.' % tripLeft) if tripLeft else (u'Running.' if rest == 0 else u'Running. Can trip again in %d s.' % rest),
		'channelText': (u'Not answering for another %d:%02d.' % (downLeft // 60, downLeft % 60)) if downLeft else u'Answering.'}


def state():
	"""Everything the Notifications page shows: the trip, the channel and the latest attempts."""
	result = status()
	result.update({'attempts': [], 'inbox': [], 'delivered': 0, 'failed': 0, 'rescued': 0})
	try:
		rows = system.db.runPrepQuery("""
			SELECT id, to_char(received_at AT TIME ZONE 'Europe/Brussels', 'HH24:MI:SS'), channel, answered, attempt, summary,
			       display_path, priority, alarm_count, recipient, acked_at IS NOT NULL,
			       ack_token IS NOT NULL AND received_at > now() - interval '30 minutes'
			  FROM oat_demo.notification ORDER BY id DESC LIMIT 80""", [], DATABASE)
	except (Exception, JavaException) as exc:
		LOG.warn('The notifications could not be read: {0}'.format(exc))
		return result
	for id_, at, channel, answered, attempt, summary, path, priority, count, recipient, acked, open_ in rows:
		ok = answered == 200
		result['attempts'].append({'id': id_, 'at': at, 'channel': CHANNELS.get(channel, channel), 'attempt': attempt,
			'answer': ANSWERS.get(answered, unicode(answered)), 'summary': summary, 'priority': priority})
		result['delivered' if ok else 'failed'] += 1
		if ok:
			if channel == 'on-call':
				result['rescued'] += 1
			result['inbox'].append({'id': id_, 'at': at, 'channel': CHANNELS.get(channel, channel), 'to': recipient,
				'summary': summary, 'alarms': count, 'priority': priority,
				'status': u'Acknowledged' if acked else (u'Waiting' if open_ else u'Expired')})
	return result


def acknowledge(messageId):
	"""Acknowledge the alarms of a delivered message, as the person it was sent to.

	The message carries a one-time token; presenting it to the module acknowledges the
	alarms in Ignition's own alarm manager, in the name of the notified user."""
	try:
		rows = system.db.runPrepQuery(
			'SELECT ack_token, acked_at IS NOT NULL FROM oat_demo.notification WHERE id = ? AND answered = 200', [int(messageId)], DATABASE)
	except (TypeError, ValueError):
		rows = []
	if not rows:
		return False, u'Click a delivered message first.'
	token, acked = rows[0]
	if acked:
		return False, u'That message is acknowledged already.'
	if not token:
		return False, u'That message carried no acknowledgement token.'
	try:
		status = system.net.httpClient(timeout=5000).get(ACK_URL, params={'token': token}).statusCode
	except (Exception, JavaException) as exc:
		LOG.warn('Acknowledging through the module failed: {0}'.format(exc))
		return False, u'The gateway did not answer. Try again.'
	if status == 200:
		system.db.runPrepUpdate('UPDATE oat_demo.notification SET acked_at = now() WHERE ack_token = ?', [token], DATABASE)
		return True, u'Acknowledged as the shift lead. The Alarms page and the journal show who did it.'
	if status == 422:
		return False, u'Those alarms are no longer active, so there was nothing left to acknowledge.'
	return False, u'That token has expired or was used already.'
