def doGet(request, session):
	"""GET ?action=status|counts|benchmark[&runs=5]: the two historians side by side (local trial only)."""
	response = request['servletResponse']
	if not application.historians.enabled():
		response.setStatus(404)
		return {'json': {'error': 'Not on this gateway'}}
	action = request['params'].get('action', 'status')
	if action == 'counts':
		result = application.historians.counts()
	elif action == 'benchmark':
		result = application.historians.benchmark(runs=int(request['params'].get('runs', 5)))
	else:
		result = {'liveSince': application.historians.liveSince(), 'backfill': application.historians.job()}
	return {'json': result}
