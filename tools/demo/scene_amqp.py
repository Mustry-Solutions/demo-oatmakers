"""The AMQP scene: production orders from the ERP to the plant through a durable RabbitMQ queue.

The visitor sends orders and takes the plant offline. The orders wait on the broker and the
Event Stream ErpOrders (source: the Mustry AMQP module's consumer) takes each one once when
the plant is back. Gateway side: application.erp.
"""
from view_primitives import *

ROUTE = ('/integrations/amqp', 'AMQP order queue', 'Pages/Integrations/Amqp')
CSS = ''

EMPTY = {'offline': False, 'connected': False, 'plantText': '', 'queueText': '', 'sent': 0, 'received': 0, 'waiting': 0,
         'twice': 0, 'outOfOrder': 0, 'check': '', 'ok': True, 'orders': []}


def build(kit):
    send = kit.wide(button('Send', 'Send an order from the ERP', script=kit.act('erp.send()', 'ERP')))
    offline = kit.wide(button('Offline', 'Take the plant offline', script=kit.act('erp.offline()', 'Plant'), classes='Demo/QuietButton'))
    offline['propConfig'] = {'position.display': expr('!{view.custom.state.offline}')}
    online = kit.wide(button('Online', 'Bring the plant back', script=kit.act('erp.online()', 'Plant'), classes='Demo/QuietButton'))
    online['propConfig'] = {'position.display': prop('view.custom.state.offline')}
    controls = panel('Try', 'Break it',
        'The ERP is staged: this gateway publishes the orders for it, straight to the broker. The plant reads them through a link '
        'that the button cuts for two minutes. Everyone on the demo shares the same queue.', [
        flex('Buttons', [send, offline, online], 'row', 'Demo/Filters'),
        flex('Facts', [kit.fact('Plant', 'Plant connection', 'view.custom.state.plantText'),
                       kit.fact('Queue', 'Orders on the broker now', 'view.custom.state.queueText')], 'row', 'Demo/Wrap')], basis='420px')
    setup = panel('Setup', 'What is configured',
        'This is a native Ignition Event Stream. The module adds its source, the AMQP consumer, and two broker connections.', [
        label('Steps', '1. Two AMQP connections of the module: ERP goes straight to RabbitMQ, Plant goes through a proxy.\n'
              '2. The ERP publishes each order with a publisher confirm. The broker routes it to the durable queue oatmakers.plant.orders.\n'
              '3. The Event Stream ErpOrders in this project consumes that queue on the connection Plant, one order at a time.\n'
              '4. Its script handler stores the order. Only then is the order acknowledged. An order that is not acknowledged stays on the broker.\n'
              '5. The order number is the key: an order the broker delivers twice is stored once.', 'Demo/Steps'),
        label('Schedule', 'The ERP also sends an order by itself every 20 seconds. It stops at 8 waiting orders, a visitor at 25.', 'Demo/Muted')],
        basis='420px')
    check = bound_label('Check', 'view.custom.state.check', 'Demo/SectionTitle')
    check['propConfig']['props.style.color'] = expr('if({view.custom.state.ok}, "#3f4a54", "#b23b34")')
    orders = kit.tint(kit.grid('Orders', 'view.custom.state.orders', [
        ('order', 'Order', 100), ('sent', 'Sent', 100), ('by', 'Sent by', 130), ('product', 'Product', 150), ('quantity', 'Quantity', 110),
        ('state', 'State', 210), ('received', 'Received', 100), ('waited', 'Waited', 110)], key='order', height='420px'),
        'state', [('Received', '#3f4a54', '#eef1f3'), ('Waiting on the broker', '#b57a17', '#fdf3e0'),
                  ('Received twice, kept once', '#b57a17', '#fdf3e0')], 'No orders yet. Send one from the ERP.')
    kit.page(ROUTE[2], 'Orders through a durable queue',
        'The ERP sends production orders to the plant through RabbitMQ. Take the plant offline, keep sending, and see each order arrive once when it is back.', [
        flex('Top', [controls, setup], 'row', 'Demo/Wrap'),
        flex('Counts', [kit.fact('Sent', 'Orders the ERP sent', 'view.custom.state.sent'),
                        kit.fact('Waiting', 'Sent, not received yet', 'view.custom.state.waiting'),
                        kit.fact('Received', 'Received by the plant', 'view.custom.state.received'),
                        kit.fact('Twice', 'Delivered a second time', 'view.custom.state.twice')], 'row', 'Demo/Wrap'),
        panel('Compare', 'Sent and received, order by order',
              'The ERP keeps a list of what it sent, the plant a list of what it took from the queue. This compares the two by order number, over the newest 100 orders.',
              [check, orders], grow=0)],
        custom={'state': dict(EMPTY)},
        config={'custom.state': kit.struct_binding({'tick': 'now(2000)'}, '\treturn application.erp.state()')}, live_header=False)
