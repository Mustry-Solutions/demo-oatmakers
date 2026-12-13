"""Production orders from the ERP to the plant, through a RabbitMQ queue.

The Mustry AMQP module gives the gateway two connections to the broker:
  ERP    straight to the broker. It stands in for the ERP: send() and tick() publish an
         order on it, and state() reads the queue depth on it.
  Plant  through the proxy (application.links, link `amqp`), the link a visitor may cut.
         The Event Stream ErpOrders consumes the queue on it and hands every order to
         receive(), then acknowledges it to the broker.
While the plant is offline the orders wait on the broker. The module has no buffer of its
own and needs none here: what the plant has not acknowledged is still in the queue.

The page never asserts that nothing was lost. state() compares what the ERP sent
(oat_demo.erp_order_sent) with what the plant took from the queue (oat_demo.plant_order),
order number by order number.
"""
import threading
from java.lang import Exception as JavaException

DATABASE = 'OatmakersDemo'
LINK = 'amqp'
ERP, PLANT = 'ERP', 'Plant'
EXCHANGE, ROUTING_KEY, QUEUE = 'oatmakers.erp', 'order.created', 'oatmakers.plant.orders'
PRODUCTS = (u'Rolled oats', u'Steel-cut oats', u'Oat flour')
QUEUE_CAP = 25       # a visitor cannot make more orders wait than this
SCHEDULE_CAP = 8     # the ERP's own orders stop earlier, so a long outage stays small
COOLDOWN_MS = 2000   # between two orders sent from the page, by anyone
SCHEDULE_MS = 20000  # the ERP sends an order by itself this often
PAUSE_MS = 60000     # after a failed scheduled order
LOG = system.util.getLogger('Oatmakers.Erp')
_lock = threading.Lock()
_last = {'visitor': 0, 'schedule': 0, 'pause': 0, 'declared': False}
_depth = {'at': 0, 'value': None}


def _now():
	return system.date.toMillis(system.date.now())


def _queueDepth(maxAgeMs=1000):
	"""Orders ready on the broker, asked from the broker itself. None when it does not answer."""
	now = _now()
	if now - _depth['at'] >= maxAgeMs or now < _depth['at']:
		try:
			_depth['value'] = int(system.amqp.getQueueInfo(ERP, QUEUE)['messageCount'])
		except (Exception, JavaException):
			_depth['value'] = None
		_depth['at'] = now
	return _depth['value']


def _declare():
	"""The exchange, the queue and their binding, as the Event Stream declares them too.
	Made from the ERP side as well, so an order has a queue to wait in before the plant
	has ever been online."""
	if not _last['declared']:
		system.amqp.declareExchange(ERP, EXCHANGE, 'direct', True)
		system.amqp.declareQueue(ERP, QUEUE, True)
		system.amqp.bindQueue(ERP, QUEUE, EXCHANGE, ROUTING_KEY)
		_last['declared'] = True


def _publish(source, cap):
	"""Make one order and publish it. Returns (order number or None, why not)."""
	with _lock:
		try:
			_declare()
			depth = _queueDepth(0)
		except (Exception, JavaException) as exc:
			LOG.warn('The broker did not answer the ERP: {0}'.format(exc))
			depth = None
		if depth is None:
			return None, u'The broker does not answer the ERP right now.'
		if depth >= cap:
			return None, u'The broker already holds %d orders. Bring the plant back first.' % depth
		try:
			number, product, kilograms = system.db.runPrepQuery('SELECT * FROM oat_demo.erp_order_create(?)', [source], DATABASE)[0]
		except (Exception, JavaException) as exc:
			LOG.warn('The ERP could not make an order: {0}'.format(exc))
			return None, u'The ERP could not make an order right now.'
		try:
			# mandatory and confirmed: the call only returns once the broker has the order in the queue
			system.amqp.publish(ERP, EXCHANGE, ROUTING_KEY,
				{'orderNo': int(number), 'product': product, 'quantityKg': int(kilograms)}, None, True, True, 5000)
		except (Exception, JavaException) as exc:
			system.db.runPrepUpdate('DELETE FROM oat_demo.erp_order_sent WHERE order_no = ?', [number], DATABASE)
			_last['declared'] = False
			LOG.warn('Order {0} was not accepted by the broker: {1}'.format(number, exc))
			return None, u'The broker did not take the order. Try again.'
		_depth['at'] = 0
		return int(number), u'%d kg of %s' % (kilograms, product.lower())


def send():
	"""The page's button: the ERP sends one order. Returns (done, what to tell the visitor)."""
	now = _now()
	if 0 <= now - _last['visitor'] < COOLDOWN_MS:
		return False, u'One order every %d seconds. Try again in a moment.' % (COOLDOWN_MS // 1000)
	_last['visitor'] = now
	number, text = _publish('visitor', QUEUE_CAP)
	if number is None:
		return False, text
	if application.links.state(LINK)['down']:
		return True, u'Order %d is on the broker (%s). It waits there until the plant is back.' % (number, text)
	return True, u'Order %d is on the broker (%s).' % (number, text)


def tick():
	"""Called every second by application.demo.tick(): the ERP sends an order now and then."""
	now = _now()
	if 0 <= now - _last['schedule'] < SCHEDULE_MS or now < _last['pause'] <= now + PAUSE_MS:
		return
	_last['schedule'] = now
	number, text = _publish('schedule', SCHEDULE_CAP)
	if number is None and _queueDepth() is None:
		_last['pause'] = now + PAUSE_MS


def offline():
	"""The page's button: cut the plant's link to the broker. Returns (done, message)."""
	done, message = application.links.cut(LINK)
	if done:
		return True, u'The plant is offline for %d minutes. The ERP keeps sending: watch the orders wait on the broker.' % (application.links.DOWN_SECONDS // 60)
	return False, u'The plant is offline already.' if application.links.state(LINK)['down'] else message


def online():
	done, message = application.links.restore(LINK)
	return done, (u'The link is back. The plant reconnects by itself within a minute and takes the waiting orders.' if done else message)


def receive(events):
	"""The script handler of the Event Stream ErpOrders: store each order the plant got.

	The stream acknowledges an order to the broker after this returns. When it raises, the
	order is not acknowledged and the broker delivers it again."""
	for event in events:
		data = event.data
		try:
			number, product, kilograms = int(data['orderNo']), unicode(data['product']), int(data['quantityKg'])
		except (KeyError, TypeError, ValueError):
			number, product, kilograms = 0, u'', 0
		if number <= 0 or product not in PRODUCTS or not 0 < kilograms <= 100000:
			LOG.warn('A message on {0} is not an order and was dropped.'.format(QUEUE))
			continue
		system.db.runPrepQuery('SELECT oat_demo.plant_order_receive(?, ?, ?)', [number, product, kilograms], DATABASE)


def _waited(seconds):
	seconds = max(0, int(seconds))
	return u'%d s' % seconds if seconds < 60 else u'%d min %02d s' % (seconds // 60, seconds % 60)


def _plant(link):
	"""What the Plant connection says about itself."""
	try:
		connected = bool(system.amqp.getConnectionInfo(PLANT).get('connected'))
	except (Exception, JavaException):
		return False, u'The AMQP module does not answer.'
	if link['down']:
		return connected, u'Offline for another %d:%02d.' % (link['secondsLeft'] // 60, link['secondsLeft'] % 60)
	if connected:
		return True, u'Online, consuming the queue.'
	# The module retries with a growing wait (1.5 times longer each try, at most two minutes),
	# so after a two-minute outage the plant can take up to a minute to notice the link is back.
	return False, u'Reconnecting. The longer the outage, the longer between tries.'


def state():
	"""Everything the page shows: both ends, the queue, and the orders compared by number."""
	link = application.links.state(LINK)
	connected, plantText = _plant(link)
	depth = _queueDepth()
	result = {'offline': link['down'], 'connected': connected, 'plantText': plantText,
		'queueText': u'No answer' if depth is None else unicode(depth),
		'sent': 0, 'received': 0, 'waiting': 0, 'twice': 0, 'outOfOrder': 0, 'check': u'', 'ok': True, 'orders': []}
	try:
		rows = system.db.runPrepQuery("""
			SELECT s.order_no, to_char(s.sent_at AT TIME ZONE 'Europe/Brussels', 'HH24:MI:SS'), s.product, s.quantity_kg, s.source,
			       p.order_no IS NOT NULL, coalesce(to_char(p.received_at AT TIME ZONE 'Europe/Brussels', 'HH24:MI:SS'), ''),
			       extract(epoch FROM coalesce(p.received_at, now()) - s.sent_at)::int, coalesce(p.deliveries, 0), coalesce(p.seq, 0)
			  FROM oat_demo.erp_order_sent s LEFT JOIN oat_demo.plant_order p USING (order_no)
			 ORDER BY s.order_no DESC LIMIT 100""", [], DATABASE)
	except (Exception, JavaException) as exc:
		LOG.warn('The orders could not be read: {0}'.format(exc))
		result.update(ok=False, check=u'The orders could not be read.')
		return result
	arrived, youngest = [], None
	for number, sentAt, product, kilograms, source, received, receivedAt, waited, deliveries, seq in rows:
		result['sent'] += 1
		if received:
			result['received'] += 1
			arrived.append((seq, number))
			if deliveries > 1:
				result['twice'] += 1
		else:
			result['waiting'] += 1
			youngest = waited if youngest is None else min(youngest, waited)
		if len(result['orders']) < 40:
			result['orders'].append({'order': int(number), 'sent': sentAt, 'product': product, 'quantity': u'%d kg' % kilograms,
				'by': u'This page' if source == 'visitor' else u'ERP schedule',
				'state': (u'Received twice, kept once' if deliveries > 1 else u'Received') if received else u'Waiting on the broker',
				'received': receivedAt, 'waited': _waited(waited) if received else u''})
	highest = 0
	for seq, number in sorted(arrived):
		if number < highest:
			result['outOfOrder'] += 1
		highest = max(highest, number)
	result['check'], result['ok'] = _check(result, link['down'], connected, depth, youngest)
	return result


def _check(counts, offline, connected, depth, youngest):
	"""The verdict in words, from the counts by order number. Returns (text, nothing is wrong)."""
	waiting, twice, late = counts['waiting'], counts['twice'], counts['outOfOrder']
	if waiting:
		orders = u'1 order is' if waiting == 1 else u'%d orders are' % waiting
		if offline or not connected:
			return u'%s waiting on the broker until the plant is back.' % orders, True
		if depth or (youngest is not None and youngest < 15):
			return u'%s on the way to the plant.' % orders, True
		return u'%s missing: sent, not on the broker and not received.' % orders, False
	if not counts['sent']:
		return u'No orders yet.', True
	text = u'Every order sent has arrived'
	if twice:
		text += u'. The broker delivered %d a second time after a reconnect; the plant kept each once' % twice
	else:
		text += u', each one once'
	if late:
		return text + u'. %d arrived after a later order.' % late, False
	return text + u', in the order they were sent.', True
