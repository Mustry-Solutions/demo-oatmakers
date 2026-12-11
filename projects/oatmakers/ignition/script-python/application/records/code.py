"""Records behind the maintenance calendar, the shift team, the handover note and the recipes.

The demo is public and these pages take free text: an event title, a name, a note. So what a
visitor saves is shown back to that visitor only. The starting records are fixed in this module,
and oat_demo.visitor_record holds each visitor's own versions on top: a changed record replaces
the starting one of the same name, a deleted one hides it. A signed-in user is the visitor by
user name, an anonymous session by its browser's device id. The database keeps a visitor's
changes for 30 days, at most 300 of them and 1 MB, and 5,000 records in all (migration 000008).

The team page shows the Mustry Schedule, Roster, User and Holiday managers on these records. In
a plant they sit on the gateway's own users, schedules and rosters (system.user, system.roster);
a public demo must never offer those for editing.
"""
import re
from java.lang import Exception as JavaException
from java.util import Calendar

DATABASE = 'OatmakersDemo'
LOG = system.util.getLogger('Oatmakers.Records')
# The field that names a record of each kind; it is the record's id in the table.
KEYS = {'calendar': 'id', 'schedule': 'name', 'roster': 'name', 'user': 'username', 'holiday': 'name',
	'handover': 'id', 'recipe': 'id'}
ROLES = ['Operator', 'Shift lead', 'Quality', 'Maintenance', 'Engineer', 'Plant manager']


def visitor(session):
	auth = session.props.auth
	if auth.authenticated and auth.user.userName:
		return u'user:' + unicode(auth.user.userName)
	return u'device:' + unicode(session.props.device.identifier)


def plain(value):
	"""A Perspective property or event value as plain dicts, lists and scalars."""
	if value is None or isinstance(value, (basestring, bool, int, long, float)):
		return value
	if hasattr(value, 'keys'):
		return dict((unicode(key), plain(value[key])) for key in value.keys())
	if hasattr(value, '__iter__'):
		return [plain(item) for item in value]
	return value


def _text(value, limit):
	# unicode(), not str(): str() garbles anything outside ASCII in Jython.
	return unicode(value if value is not None else u'').strip()[:limit]


def nameProblem(name):
	if not name:
		return u'Give it a name first.'
	if len(name) > 60:
		return u'A name has at most 60 characters.'
	if re.search(u'[\\x00-\\x1f\\x7f]', name) or name in (u'.', u'..'):
		return u'A name cannot hold line breaks or control characters.'
	return None


# --- the store ------------------------------------------------------------------------

def _query(sql, args):
	rows = system.db.runPrepQuery(sql, args, DATABASE)
	return system.util.jsonDecode(unicode(rows[0][0]))


def load(kind, who):
	"""The starting records of a kind with this visitor's changes applied, in a stable order."""
	key = KEYS[kind]
	records, order = {}, []
	for record in SEEDS[kind]():
		records[record[key]] = record
		order.append(record[key])
	try:
		rows = _query('SELECT oat_demo.visitor_records(?, ?)', [who, kind])
	except (Exception, JavaException) as exc:
		LOG.warn(u'Visitor records unavailable, showing the starting records: {0}'.format(exc))
		rows = []
	for row in rows:
		name = row['id']
		if row['deleted']:
			records.pop(name, None)
			continue
		body = dict(row['body'])
		body[key] = name
		if name not in records:
			order.append(name)
		records[name] = body
	return [records[name] for name in order if name in records]


def find(kind, who, name):
	for record in load(kind, who):
		if record[KEYS[kind]] == name:
			return record
	return None


def save(kind, who, record):
	name = record[KEYS[kind]]
	_query('SELECT oat_demo.save_visitor_record(?, ?, ?, CAST(? AS jsonb), false)',
		[who, kind, name, system.util.jsonEncode(record)])


def remove(kind, who, name):
	# A starting record is hidden by a deleted row; a visitor's own record simply goes.
	if any(record[KEYS[kind]] == name for record in SEEDS[kind]()):
		_query('SELECT oat_demo.save_visitor_record(?, ?, ?, CAST(? AS jsonb), true)', [who, kind, name, '{}'])
	else:
		system.db.runPrepQuery('SELECT oat_demo.reset_visitor_records(?, ?, ?)', [who, kind, name], DATABASE)


def reset(session, kind=None):
	"""Back to the starting records, for one kind or for everything."""
	who = visitor(session)
	try:
		removed = system.db.runPrepQuery('SELECT oat_demo.reset_visitor_records(?, ?)', [who, kind], DATABASE)[0][0]
		_toast(u'Back to the starting records.' if removed else u'Nothing to reset: you have not changed anything.', 'info')
		return True
	except (Exception, JavaException) as exc:
		return _failed(exc)


def _toast(message, kind='success', title=None):
	try:
		system.mustry.toast(message=message, title=title, type=kind)
	except (Exception, JavaException) as exc:
		LOG.debug(u'No page for a toast: {0}'.format(exc))


def _reason(exc):
	# The database's own words are in the cause of what system.db raises.
	parts, seen = [], exc
	while seen is not None and len(parts) < 6:
		text = seen.getMessage() if hasattr(seen, 'getMessage') else None
		parts.append(unicode(text if text is not None else seen))
		seen = seen.getCause() if hasattr(seen, 'getCause') else None
	return u' | '.join(parts)


def _failed(exc):
	reason = _reason(exc)
	# Never the statement's arguments: they hold the visitor's text and the key to their records.
	LOG.warn(u'A record was not saved: {0}'.format(reason.split(u'SELECT oat_demo.')[0][:300]))
	_toast(u'This demo keeps a limited number of changes per visitor. Reset your changes on the Settings page.'
		if u'per visitor' in reason else u'Not saved. The demo database did not accept the change.', 'error')
	return False


def _refuse(message):
	_toast(message, 'warning')
	return False


# --- maintenance calendar ---------------------------------------------------------------

def _monday():
	day = Calendar.getInstance()
	day.set(Calendar.HOUR_OF_DAY, 0)
	day.set(Calendar.MINUTE, 0)
	day.set(Calendar.SECOND, 0)
	day.set(Calendar.MILLISECOND, 0)
	day.add(Calendar.DAY_OF_MONTH, -((day.get(Calendar.DAY_OF_WEEK) + 5) % 7))
	return day


def _at(monday, days, hour=None, minute=0):
	day = monday.clone()
	day.add(Calendar.DAY_OF_MONTH, days)
	date = '%04d-%02d-%02d' % (day.get(Calendar.YEAR), day.get(Calendar.MONTH) + 1, day.get(Calendar.DAY_OF_MONTH))
	return date if hour is None else '%sT%02d:%02d:00' % (date, hour, minute)


def _calendarSeeds():
	def weekly(name, title, category, weekday, start, end, description, interval=1):
		# 2026-01-05 is a Monday; byweekday counts from Sunday = 0.
		day = '2026-01-%02d' % (5 + (weekday - 1) % 7)
		return {'id': name, 'title': title, 'category': category, 'allDay': False, 'description': description,
			'start': '%sT%s:00' % (day, start), 'end': '%sT%s:00' % (day, end),
			'rrule': {'freq': 'weekly', 'interval': interval, 'byweekday': [weekday % 7]}}

	def monthly(name, title, category, day, start, end, description):
		return {'id': name, 'title': title, 'category': category, 'allDay': start is None, 'description': description,
			'start': '2026-01-%02d' % day + ('T%s:00' % start if start else ''),
			'end': '2026-01-%02d' % (day + (0 if start else 1)) + ('T%s:00' % end if end else ''),
			'rrule': {'freq': 'monthly', 'interval': 1}}

	events = [
		weekly('cip-line-1', 'CIP Rolling line 01', 'cleaning', 1, '05:00', '06:00', 'Steamer, flaking rolls and cooler. Line released by the shift lead.'),
		weekly('cip-line-2', 'CIP Cutting line 02', 'cleaning', 3, '05:00', '06:00', 'Cutter drum and aspiration channel.'),
		weekly('cip-line-3', 'CIP Milling line 03', 'cleaning', 5, '05:00', '06:00', 'Mill, sifter and pneumatic conveying.'),
		weekly('roll-gap', 'Roll gap check, flaking mill', 'inspection', 2, '13:00', '13:45', 'Feeler gauge at both ends; adjust above 0.05 mm difference.'),
		weekly('metal-detector', 'Metal detector test pieces, packing', 'inspection', 4, '06:15', '06:45', 'Fe 1.5 mm, non-Fe 2.0 mm and stainless 2.5 mm test pieces.'),
		weekly('sifter-screens', 'Sifter screens, milling line 03', 'inspection', 4, '10:00', '11:00', 'Check for tears and blinding; replace the 250 micron screen when worn.'),
		weekly('compressor-filter', 'Compressor intake filters', 'maintenance', 3, '09:00', '10:00', u'Every second week. Dew point back under -40 °C before release.', interval=2),
		weekly('toolbox', 'Toolbox meeting', 'team', 1, '14:00', '14:30', 'Early and late shift together at the handover.'),
		monthly('kiln-burner', 'Kiln burner service', 'maintenance', 12, '08:00', '12:00', 'Burner, flame scanner and gas train. Contractor on site.'),
		monthly('boiler-valve', 'Boiler safety valve test', 'inspection', 20, '08:00', '09:00', 'Lift test and blowdown, logged for the insurer.'),
		monthly('haccp', 'HACCP review', 'team', 27, None, None, 'Monthly review with quality and production.'),
	]
	# A few single jobs in the current week, so the calendar opens on something to do.
	monday = _monday()
	events += [
		{'id': 'job-gearbox', 'title': 'Gearbox oil change, flaking mill M-FM501', 'category': 'maintenance', 'allDay': False,
			'start': _at(monday, 2, 6, 30), 'end': _at(monday, 2, 9, 0), 'description': 'After the weekly CIP of line 01. Oil sample to the lab.'},
		{'id': 'job-radar', 'title': 'Level radar replacement, raw oat silo', 'category': 'maintenance', 'allDay': False, 'status': 'tentative',
			'start': _at(monday, 3, 13, 0), 'end': _at(monday, 3, 16, 0), 'description': 'Waiting for the part to arrive.'},
		{'id': 'job-steam-traps', 'title': 'Steam trap survey', 'category': 'inspection', 'allDay': True, 'status': 'done',
			'start': _at(monday, 0), 'end': _at(monday, 1), 'description': 'Ultrasonic survey of all 34 traps. Two replaced.'},
		{'id': 'job-audit', 'title': 'Customer audit', 'category': 'team', 'allDay': True,
			'start': _at(monday, 8), 'end': _at(monday, 10), 'description': 'Two days. Plant tour on the first morning.'},
	]
	return events


def _calendarRow(ev):
	row = {'id': _text(ev.get('id'), 120), 'title': _text(ev.get('title'), 120) or u'Untitled',
		'start': _text(ev.get('start'), 25), 'end': _text(ev.get('end'), 25), 'allDay': bool(ev.get('allDay')),
		'category': _text(ev.get('category'), 40), 'description': _text(ev.get('description'), 1000)}
	if ev.get('rrule'):
		row['rrule'] = ev['rrule']
	for key in ('color', 'status', 'display'):
		if ev.get(key):
			row[key] = _text(ev[key], 40)
	return row


def calendarChange(session, event):
	"""The calendar's onChange: every create, edit, move, resize and delete, also of one occurrence
	of a repeating event (the series then skips that date and a single event takes its place)."""
	who = visitor(session)
	try:
		row = _calendarRow(plain(event.event))
		action = _text(event.action, 20)
		scope = _text(getattr(event, 'scope', None), 20)
		series = _text(getattr(event, 'seriesId', None), 120)
		date = _text(getattr(event, 'occurrenceDate', None), 10)
		name = series if scope == 'series' and series else row['id']
		if not name:
			return _refuse(u'That event cannot be told apart from the others.')
		if action != 'delete' and not re.match(r'^\d{4}-\d{2}-\d{2}', row['start']):
			return _refuse(u'That event has no date.')
		if scope == 'occurrence':
			base = find('calendar', who, series)
			if base and date:
				base = dict(base)
				rule = dict(base.get('rrule') or {})
				rule['exdate'] = sorted(set(list(rule.get('exdate') or []) + [date]))
				base['rrule'] = rule
				save('calendar', who, base)
			row.pop('rrule', None)
		if action == 'delete':
			remove('calendar', who, name)
			_toast(u'Removed from your calendar.', 'info')
		else:
			row['id'] = name
			save('calendar', who, row)
			_toast(row['title'], 'success', {'create': u'Planned', 'move': u'Moved', 'resize': u'Rescheduled'}.get(action, u'Saved'))
		return True
	except (Exception, JavaException) as exc:
		return _failed(exc)


# --- shift team: schedules, rosters, people, holidays -------------------------------------

DAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')


def _week(hours):
	# hours: the ranges per day, Monday = 0; a day that is left out is a day off.
	week = {}
	for i, name in enumerate(DAYS):
		week[name] = i in hours
		week[name + 'Time'] = hours.get(i, '')
	return week


def _scheduleSeeds():
	def schedule(name, description, hours, holidays=False, always=False):
		return dict({'name': name, 'description': description, 'observeHolidays': holidays, 'allDays': always,
			'repeatAlternating': False, 'startingAt': ''}, **_week(hours))

	def weekdays(ranges):
		return dict((day, ranges) for day in range(5))
	night = '0:00-6:00, 22:00-24:00'
	return [
		schedule('Early shift', 'Production, 06:00 to 14:00 on weekdays.', weekdays('6:00-14:00')),
		schedule('Late shift', 'Production, 14:00 to 22:00 on weekdays.', weekdays('14:00-22:00')),
		schedule('Night shift', 'Production, 22:00 to 06:00, Sunday night to Friday morning.',
			{0: night, 1: night, 2: night, 3: night, 4: '0:00-6:00', 6: '22:00-24:00'}),
		schedule('Day staff', 'Quality, engineering and management. Not on public holidays.', weekdays('8:00-17:00'), holidays=True),
		schedule('Weekend standby', 'Maintenance on call from Friday evening to Monday morning.',
			{4: '17:00-24:00', 5: '0:00-24:00', 6: '0:00-24:00', 0: '0:00-8:00'}),
		schedule('Always', 'Reachable at any time.', {}, always=True),
	]


def _userSeeds():
	def user(username, first, last, role, schedule, contacts=(), notes='', adjustments=()):
		return {'username': username, 'firstName': first, 'lastName': last, 'roles': [role], 'schedule': schedule,
			'language': 'en', 'notes': notes, 'scheduleAdjustments': list(adjustments),
			'contactInfo': [{'contactType': kind, 'value': value} for kind, value in contacts]}

	def mail(name):
		return ('email', name + '@oatmakers.example')
	monday = _monday()
	leave = {'start': _at(monday, 7) + ' 00:00', 'end': _at(monday, 11) + ' 23:59', 'available': False, 'note': 'Annual leave'}
	cover = {'start': _at(monday, 5) + ' 06:00', 'end': _at(monday, 5) + ' 14:00', 'available': True, 'note': 'Covers the Saturday packing run'}
	return [
		user('mila.claes', 'Mila', 'Claes', 'Shift lead', 'Early shift', [mail('mila.claes'), ('sms', '+32 400 00 01 01')], 'Releases lines after CIP.'),
		user('arthur.wouters', 'Arthur', 'Wouters', 'Shift lead', 'Late shift', [mail('arthur.wouters'), ('sms', '+32 400 00 01 02')]),
		user('noah.janssens', 'Noah', 'Janssens', 'Shift lead', 'Night shift', [], 'New on nights: contact details still to be added.'),
		user('emma.dubois', 'Emma', 'Dubois', 'Operator', 'Early shift', [mail('emma.dubois')], 'Rolling line 01.', [cover]),
		user('lucas.peeters', 'Lucas', 'Peeters', 'Operator', 'Late shift', [mail('lucas.peeters')], 'Cutting line 02.'),
		user('lina.hermans', 'Lina', 'Hermans', 'Operator', 'Night shift', [mail('lina.hermans')], 'Milling line 03 and packing.'),
		user('louise.maes', 'Louise', 'Maes', 'Quality', 'Day staff', [mail('louise.maes'), ('phone', '+32 400 00 02 01')], 'Decides on quality holds.', [leave]),
		user('finn.jacobs', 'Finn', 'Jacobs', 'Maintenance', 'Day staff', [mail('finn.jacobs'), ('sms', '+32 400 00 03 01')], 'Mechanical.'),
		user('olivia.mertens', 'Olivia', 'Mertens', 'Maintenance', 'Weekend standby', [mail('olivia.mertens'), ('phone', '+32 400 00 03 02')], 'Electrical and instrumentation.'),
		user('jules.willems', 'Jules', 'Willems', 'Engineer', 'Day staff', [mail('jules.willems'), ('sms', '+32 400 00 04 01')], 'Process engineer, kiln and steam.'),
		user('nora.goossens', 'Nora', 'Goossens', 'Plant manager', 'Always', [mail('nora.goossens'), ('phone', '+32 400 00 05 01')]),
	]


def _rosterSeeds():
	return [
		{'name': 'Line stop escalation', 'users': ['mila.claes', 'arthur.wouters', 'jules.willems', 'nora.goossens']},
		{'name': 'Night shift', 'users': ['noah.janssens', 'lina.hermans', 'olivia.mertens']},
		{'name': 'Maintenance on call', 'users': ['finn.jacobs', 'olivia.mertens', 'jules.willems']},
		{'name': 'Quality hold', 'users': ['louise.maes', 'mila.claes', 'nora.goossens']},
	]


def _holidaySeeds():
	fixed = [('New Year\'s Day', '01-01'), ('Labour Day', '05-01'), ('Belgian National Day', '07-21'), ('Assumption', '08-15'),
		('All Saints\' Day', '11-01'), ('Armistice Day', '11-11'), ('Christmas Day', '12-25')]
	moving = [('Easter Monday 2027', '2027-03-29'), ('Ascension Day 2027', '2027-05-06'), ('Whit Monday 2027', '2027-05-17')]
	return ([{'name': name, 'date': '2026-' + date, 'repeatAnnually': True} for name, date in fixed]
		+ [{'name': name, 'date': date, 'repeatAnnually': False} for name, date in moving])


def team(session):
	"""Everything the team page binds, read in one go."""
	who = visitor(session)
	schedules = load('schedule', who)
	return {'schedules': schedules, 'scheduleNames': [s['name'] for s in schedules], 'rosters': load('roster', who),
		'users': load('user', who), 'holidays': load('holiday', who), 'roles': ROLES}


def _saveNamed(kind, session, record, isNew, oldName, label):
	# isNew is the browser's word: only used to refuse writing over a record of that name.
	who = visitor(session)
	name = record[KEYS[kind]]
	problem = nameProblem(name)
	if problem:
		return _refuse(problem)
	renamed = bool(oldName) and oldName != name
	if (isNew or renamed) and find(kind, who, name):
		return _refuse(u'"{0}" already exists.'.format(name))
	try:
		save(kind, who, record)
		if renamed:
			remove(kind, who, oldName)
		_toast(name, 'success', label + u' saved')
		return True
	except (Exception, JavaException) as exc:
		return _failed(exc)


def _removeNamed(kind, session, name, label):
	try:
		remove(kind, visitor(session), _text(name, 60))
		_toast(_text(name, 60), 'info', label + u' removed')
		return True
	except (Exception, JavaException) as exc:
		return _failed(exc)


def scheduleSave(session, event):
	source = plain(event.schedule) or {}
	record = {'name': _text(source.get('name'), 60), 'description': _text(source.get('description'), 300),
		'observeHolidays': bool(source.get('observeHolidays')), 'allDays': bool(source.get('allDays')),
		'repeatAlternating': bool(source.get('repeatAlternating')), 'startingAt': _text(source.get('startingAt'), 30)}
	for day in DAYS:
		record[day] = bool(source.get(day))
		record[day + 'Time'] = _text(source.get(day + 'Time'), 120)
	return _saveNamed('schedule', session, record, bool(event.isNew), _text(getattr(event, 'oldName', None), 60), u'Schedule')


def scheduleDelete(session, event):
	return _removeNamed('schedule', session, event.name, u'Schedule')


def rosterSave(session, event):
	record = {'name': _text(event.name, 60), 'users': [_text(name, 60) for name in (plain(event.users) or [])][:50]}
	return _saveNamed('roster', session, record, bool(event.isNew), None, u'Roster')


def rosterDelete(session, event):
	return _removeNamed('roster', session, event.name, u'Roster')


def userSave(session, event):
	# The password field is off on the page; a password in a crafted event is never read.
	source = plain(event.user) or {}
	record = {'username': _text(source.get('username'), 60), 'firstName': _text(source.get('firstName'), 60),
		'lastName': _text(source.get('lastName'), 60), 'schedule': _text(source.get('schedule'), 60),
		'language': _text(source.get('language'), 10), 'notes': _text(source.get('notes'), 500),
		'roles': [role for role in (source.get('roles') or []) if role in ROLES],
		'contactInfo': [{'contactType': _text(c.get('contactType'), 20), 'value': _text(c.get('value'), 120)}
			for c in (source.get('contactInfo') or [])[:10] if hasattr(c, 'get')],
		'scheduleAdjustments': [{'start': _text(a.get('start'), 16), 'end': _text(a.get('end'), 16),
			'available': bool(a.get('available')), 'note': _text(a.get('note'), 200)}
			for a in (source.get('scheduleAdjustments') or [])[:20] if hasattr(a, 'get')]}
	return _saveNamed('user', session, record, bool(event.isNew), None, u'Person')


def userDelete(session, event):
	return _removeNamed('user', session, event.username, u'Person')


def holidaySave(session, event):
	source = plain(event.holiday) or {}
	record = {'name': _text(source.get('name'), 60), 'date': _text(source.get('date'), 10),
		'repeatAnnually': bool(source.get('repeatAnnually'))}
	if not re.match(r'^\d{4}-\d{2}-\d{2}$', record['date']):
		return _refuse(u'A holiday needs a date.')
	return _saveNamed('holiday', session, record, bool(event.isNew), _text(getattr(event, 'oldName', None), 60), u'Holiday')


def holidayDelete(session, event):
	return _removeNamed('holiday', session, event.name, u'Holiday')


# --- shift handover -----------------------------------------------------------------------

HANDOVER = u'''<h2>Early shift to late shift</h2>
<p>All three lines ran. Line 01 stopped twice for the flaking mill feed; cleared within the quarter hour both times.</p>
<table><tbody>
<tr><th>Line</th><th>State at handover</th><th>Watch</th></tr>
<tr><td>Rolling line 01</td><td>Running, rolled oats</td><td>Feed hopper level, second stop came from bridging</td></tr>
<tr><td>Cutting line 02</td><td>Running, steel-cut oats</td><td>Moisture drifted to 12.8 %, limit is 13.0 %</td></tr>
<tr><td>Milling line 03</td><td>Running, oat flour</td><td>Nothing to report</td></tr>
</tbody></table>
<h3>For the late shift</h3>
<ul data-type="taskList">
<li data-type="taskItem" data-checked="true"><p>Sample line 02 for moisture every 30 minutes until back under 12.0 %</p></li>
<li data-type="taskItem" data-checked="false"><p>Check the feed hopper vibrator on the flaking mill before 16:00</p></li>
<li data-type="taskItem" data-checked="false"><p>Pallet labels for order 4471 are at the packing desk</p></li>
<li data-type="taskItem" data-checked="false"><p>Boiler blowdown at 20:00</p></li>
</ul>
<p>Maintenance is in on Wednesday for the gearbox oil change: <strong>line 01 stays down until 09:00</strong>.</p>'''


def _handoverSeeds():
	return [{'id': 'current', 'content': HANDOVER}]


def handover(session):
	record = find('handover', visitor(session), 'current')
	return {'content': record['content'] if record else HANDOVER}


def saveHandover(session, content, quiet=False):
	content = unicode(content or u'')
	# Characters for the reader, bytes for the database (a record holds at most 32 kB).
	if len(content) > 20000 or len(content.encode('utf-8')) > 30000:
		return _refuse(u'A handover note has at most 20,000 characters.')
	try:
		save('handover', visitor(session), {'id': 'current', 'content': content})
		if not quiet:
			_toast(u'The next shift reads it on the right.', 'success', u'Handover saved')
		return True
	except (Exception, JavaException) as exc:
		return _failed(exc)


# --- recipes --------------------------------------------------------------------------------

# Released recipes per line. The limits are the lines' own: the alarm limits of the
# line measurements and each line's nominal rate (oat_demo.line).
RECIPES = [
	{'id': 'rolled-oats', 'recipe': {'product': 'Rolled oats', 'line': 'Rolling line 01', 'version': 12, 'released': '2026-11-18',
		'kilning': {'temperature_c': 102.0, 'residence_min': 45},
		'steaming': {'temperature_c': 82.0, 'pressure_bar': 2.4, 'moisture_target_pct': 11.4},
		'flaking': {'roll_gap_mm': 0.55, 'roll_speed_rpm': 320},
		'throughput_kg_h': 1920, 'packing': {'bag_kg': 25, 'bags_per_pallet': 40}}},
	{'id': 'steel-cut-oats', 'recipe': {'product': 'Steel-cut oats', 'line': 'Cutting line 02', 'version': 7, 'released': '2026-10-02',
		'kilning': {'temperature_c': 100.0, 'residence_min': 40},
		'steaming': {'temperature_c': 78.0, 'pressure_bar': 2.2, 'moisture_target_pct': 11.6},
		'cutting': {'cut_length_mm': 2.5, 'drum_speed_rpm': 38},
		'throughput_kg_h': 1500, 'packing': {'bag_kg': 25, 'bags_per_pallet': 40}}},
	{'id': 'oat-flour', 'recipe': {'product': 'Oat flour', 'line': 'Milling line 03', 'version': 4, 'released': '2026-09-11',
		'kilning': {'temperature_c': 104.0, 'residence_min': 50},
		'steaming': {'temperature_c': 80.0, 'pressure_bar': 2.3, 'moisture_target_pct': 11.0},
		'milling': {'screen_um': 250, 'mill_speed_rpm': 2900},
		'throughput_kg_h': 1260, 'packing': {'bag_kg': 20, 'bags_per_pallet': 50}}},
]
RECIPE_ORDER = ['product', 'line', 'version', 'released', 'kilning', 'steaming', 'flaking', 'cutting', 'milling', 'throughput_kg_h', 'packing']
# path, lowest, highest, what the limit is
RECIPE_LIMITS = [
	('kilning.temperature_c', 95.0, 110.0, u'the kiln stabilises oats between 95 and 110 °C'),
	('kilning.residence_min', 30, 70, u'residence time in the kiln is 30 to 70 minutes'),
	('steaming.temperature_c', 55.0, 86.0, u'the line alarms outside 55 to 86 °C'),
	('steaming.pressure_bar', 1.0, 3.5, u'the steam header delivers 1.0 to 3.5 bar'),
	('steaming.moisture_target_pct', 10.5, 13.0, u'product is held outside 10.5 to 13.0 %'),
	('throughput_kg_h', 300, 2100, u'the lines run between 300 and 2,100 kg/h'),
]


def _recipeSeeds():
	return [dict(recipe) for recipe in RECIPES]


def recipeOptions():
	return [{'value': r['id'], 'label': u'{0} | {1}'.format(r['recipe']['product'], r['recipe']['line'])} for r in RECIPES]


def _recipeText(recipe):
	# Keys in reading order: a JSON object from the database comes back sorted by key.
	def encode(value, indent):
		pad = u'  ' * indent
		if hasattr(value, 'keys'):
			keys = [k for k in RECIPE_ORDER if k in value] + sorted(k for k in value.keys() if k not in RECIPE_ORDER)
			return u'{\n' + u',\n'.join(u'{0}  {1}: {2}'.format(pad, system.util.jsonEncode(unicode(k)), encode(value[k], indent + 1))
				for k in keys) + u'\n' + pad + u'}'
		return unicode(system.util.jsonEncode(value))
	return encode(recipe, 0)


def recipe(session, name):
	"""The recipe as the editor shows it, and whether it is the visitor's own version."""
	who = visitor(session)
	record = find('recipe', who, name) or RECIPES[0]
	released = [r for r in RECIPES if r['id'] == record['id']][0]['recipe']
	return {'id': record['id'], 'code': _recipeText(record['recipe']), 'changed': record['recipe'] != released,
		'released': u'Version {0}, released {1}'.format(released['version'], released['released'])}


def recipeProblems(recipe, released):
	"""Why a recipe may not be saved; empty when it may."""
	if not hasattr(recipe, 'keys'):
		return [u'A recipe is one JSON object.']
	problems = []
	for key in ('product', 'line'):
		if recipe.get(key) != released[key]:
			problems.append(u'"{0}" must stay "{1}": a recipe belongs to its product and line.'.format(key, released[key]))
	for path, low, high, why in RECIPE_LIMITS:
		value = recipe
		for part in path.split('.'):
			value = value.get(part) if hasattr(value, 'keys') else None
		if isinstance(value, bool) or not isinstance(value, (int, long, float)):
			problems.append(u'"{0}" is missing or not a number.'.format(path))
		elif value < low or value > high:
			problems.append(u'"{0}" is {1}: {2}.'.format(path, value, why))
	return problems


def saveRecipe(session, name, code):
	"""The code editor's onSave. Returns {'ok', 'messages'} for the page."""
	released = [r for r in RECIPES if r['id'] == name]
	if not released:
		return {'ok': False, 'messages': [u'Unknown recipe.']}
	code = unicode(code or u'')
	if len(code) > 8000:
		return {'ok': False, 'messages': [u'A recipe has at most 8,000 characters.']}
	try:
		parsed = system.util.jsonDecode(code)
	except (Exception, JavaException):
		return {'ok': False, 'messages': [u'This is not valid JSON; the editor marks the line.']}
	problems = recipeProblems(parsed, released[0]['recipe'])
	if problems:
		_toast(u'{0} value{1} outside what the line allows.'.format(len(problems), u'' if len(problems) == 1 else u's'), 'warning', u'Recipe not saved')
		return {'ok': False, 'messages': problems}
	try:
		save('recipe', visitor(session), {'id': name, 'recipe': plain(parsed)})
		_toast(released[0]['recipe']['product'], 'success', u'Recipe saved')
		return {'ok': True, 'messages': [u'Saved as your version of the recipe.']}
	except (Exception, JavaException) as exc:
		_failed(exc)
		return {'ok': False, 'messages': [u'Not saved. The demo database did not accept the change.']}


def restoreRecipe(session, name):
	try:
		system.db.runPrepQuery('SELECT oat_demo.reset_visitor_records(?, ?, ?)', [visitor(session), 'recipe', name], DATABASE)
		_toast(u'Back to the released version.', 'info')
		return True
	except (Exception, JavaException) as exc:
		return _failed(exc)


SEEDS = {'calendar': _calendarSeeds, 'schedule': _scheduleSeeds, 'roster': _rosterSeeds, 'user': _userSeeds,
	'holiday': _holidaySeeds, 'handover': _handoverSeeds, 'recipe': _recipeSeeds}
