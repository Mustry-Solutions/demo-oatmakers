def doPost(request, session):
	"""POST ?action=backfill[&days=90], ?action=notes, ?action=charts or ?action=fill[&days=14]: load history, notes,
	the saved PowerChart Ultra charts and the gaps in history into both historians."""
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
	if action == 'fill':
		return {'json': application.historians.fillGaps(int(request['params'].get('days', 14)))}
	response.setStatus(400)
	return {'json': {'error': 'action is backfill, notes, charts or fill'}}
