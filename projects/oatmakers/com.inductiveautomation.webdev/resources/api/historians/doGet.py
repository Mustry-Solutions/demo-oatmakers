def doGet(request, session):
	"""GET ?action=status|benchmark: how the two historians were filled, or the last benchmark (this starts none)."""
	action = request['params'].get('action', 'status')
	if action == 'benchmark':
		result = application.historianBenchmark.last()
	else:
		result = {'liveSince': application.historians.liveSince(), 'backfill': application.historians.job(),
			'setup': application.historians.setupReport()}
	return {'json': result}
