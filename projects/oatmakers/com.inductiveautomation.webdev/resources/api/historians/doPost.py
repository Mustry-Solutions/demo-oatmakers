def doPost(request, session):
	"""POST ?action=backfill[&days=90], ?action=notes or ?action=charts: load history, notes and
	the saved PowerChart Ultra charts into both historians."""
	response = request['servletResponse']
	if not application.historians.enabled():
		response.setStatus(404)
		return {'json': {'error': 'Not on this gateway'}}
	action = request['params'].get('action')
	if action == 'backfill':
		return {'json': application.historians.startBackfill(int(request['params'].get('days', 90)))}
	if action == 'notes':
		return {'json': application.historians.notes(int(request['params'].get('days', 3)))}
	if action == 'charts':
		return {'json': application.historians.charts()}
	response.setStatus(400)
	return {'json': {'error': 'action is backfill, notes or charts'}}
