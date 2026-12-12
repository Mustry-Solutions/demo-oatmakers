def doPost(request, session):
	"""POST /control-room or /on-call: the receiving end of the two webhook notification profiles.

	Only the gateway itself may post here (the profiles call http://localhost:8088), so a
	visitor cannot put a message of their own in the feed."""
	from java.net import InetAddress
	response = request['servletResponse']
	if not InetAddress.getByName(request['remoteAddr'].strip('[]')).isLoopbackAddress():
		response.setStatus(403)
		return {'json': {'error': 'notifications are received from the gateway only'}}
	status = application.notify.receive((request['remainingPath'] or '').strip('/'), request['data'])
	response.setStatus(status)
	return {'json': {'received': status == 200}}
