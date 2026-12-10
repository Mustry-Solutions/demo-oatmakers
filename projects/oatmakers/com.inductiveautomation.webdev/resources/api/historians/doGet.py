def doGet(request, session):
	"""GET ?action=status|counts|benchmark[&runs=5]: the two historians side by side."""
	action = request['params'].get('action', 'status')
	if action == 'counts':
		result = application.historians.counts()
	elif action == 'benchmark':
		result = application.historians.benchmark(runs=int(request['params'].get('runs', 5)))
	else:
		result = {'liveSince': application.historians.liveSince(), 'backfill': application.historians.job(),
			'setup': application.historians.setupReport()}
	return {'json': result}
