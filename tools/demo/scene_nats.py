"""The NATS scene: the plant publishes its line readings to a NATS broker, and a visitor cuts the link.

The Mustry NATS module publishes through connection `Nats`, which has store and forward on.
While the link is cut the readings wait in a queue on the gateway's disk, and they reach the
stream in order when it is back. The page shows the last number published, the newest number
in the stream, what waits, and how many numbers are in neither place (application.messaging).
"""
from view_primitives import *

ROUTE=('/integrations/nats','NATS','Pages/Integrations/Nats')
CSS='''
.psc-Demo\\/Check { font-size:13px; line-height:1.6; color:var(--demo-ink); }
'''
STATE={'down':False,'linkText':'','connectionText':'','publishedText':'','newestText':'','waitingText':'','missingText':'','forwardedText':'',
       'checkText':'','outageText':'','problem':'','rows':[],'bucket':[]}

def build(kit):
    fact,wide=kit.fact,kit.wide
    cut=wide(button('Cut','Cut the link to the broker',script=kit.act('messaging.cut()','NATS broker')))
    cut['propConfig']={'position.display':expr('!{view.custom.state.down}')}
    back=wide(button('Back','Bring the link back',script=kit.act('messaging.restore()','NATS broker'),classes='Demo/QuietButton'))
    back['propConfig']={'position.display':prop('view.custom.state.down')}
    controls=panel('Try','Break it','The cut is staged: a proxy between the gateway and the broker stops passing traffic for two minutes, for everyone on the demo. The readings, the queue and the stream are real.',[
        flex('Buttons',[cut,back],'row','Demo/Filters'),
        flex('Facts',[fact('Link','Link to the broker','view.custom.state.linkText'),fact('Connection','Connection Nats','view.custom.state.connectionText')],'row','Demo/Wrap')],basis='420px')
    setup=panel('Setup','What is configured','One connection with Store and Forward on, and one script call. The module does the rest.',[
        label('Steps','1. Connection Nats is a gateway resource, one JSON file. It reaches the broker through the link and has Store and Forward on.\n2. A gateway timer publishes the reading of one production line every 2 seconds, with system.nats.jetStreamPublish(..., storeAndForward=True). Each reading carries a number.\n3. Stream OATMILL on the broker keeps the newest 1,000 readings.\n4. While the broker cannot be reached, the module writes the readings to a queue on the gateway\'s disk. When the broker is back it sends them in the order they were published.\n5. Each reading has a message id, so the stream drops a reading it already has.','Demo/Steps'),
        label('Monitor','Connection NatsMonitor goes straight to the broker, not through the link. This page reads the stream with it, also while the link is cut.','Demo/Muted')],basis='420px')
    outage=bound_label('Outage','view.custom.state.outageText','Demo/Check');outage['propConfig']['position.display']=expr('len({view.custom.state.outageText}) > 0')
    problem=label('Problem','','Demo/Muted');problem['propConfig']={'props.text':prop('view.custom.state.problem'),'position.display':expr('len({view.custom.state.problem}) > 0')}
    proof=panel('Proof','Published, stored, waiting','Every reading carries a number from the gateway. A number that was published has to be in the stream or in the queue on the gateway.',[
        flex('Counts',[fact('Published','Last reading published','view.custom.state.publishedText'),fact('Newest','Newest reading in the stream','view.custom.state.newestText'),
            fact('Waiting','Waiting on the gateway','view.custom.state.waitingText'),fact('Missing','Missing','view.custom.state.missingText'),
            fact('Forwarded','Sent from the queue since the gateway started','view.custom.state.forwardedText')],'row','Demo/Wrap'),
        bound_label('Check','view.custom.state.checkText','Demo/Check'),outage,problem],grow=0)
    readings=kit.tint(kit.grid('Readings','view.custom.state.rows',[('sequence','Stream sequence',140),('number','No.',100),('line','Line',170),('state','State',140),('rate','kg/h',100),
        ('published','Published',120),('stored','Stored',120),('waited','Waited',100),('route','Route',150)],key='sequence',height='420px'),
        'route',[('Direct','#3f4a54','#eef1f3'),('Queued first','#b57a17','#fdf3e0')],'The stream holds no readings yet.')
    bucket=kit.tint(kit.grid('Bucket','view.custom.state.bucket',[('key','Key in the bucket',170),('written','Written to the bucket',190),('tag','Ignition tag',230),('value','Tag value',150),('quality','Tag quality',200)],key='key',height='330px'),
        'quality',[('Good','#3f4a54','#eef1f3'),('Bad_NotConnected','#b23b34','#fbeceb'),('Bad_NotFound','#b23b34','#fbeceb')],'The bucket holds no keys yet.')
    kit.page(ROUTE[2],'NATS','The plant publishes its line readings to a NATS broker. Cut the link to the broker and see that no reading is lost.',[
        flex('Top',[controls,setup],'row','Demo/Wrap'),proof,
        panel('ReadingsPanel','Newest readings in the stream','Read from the broker. Waited is the time between publishing a reading and the stream storing it. Queued first: the module put the reading in the queue on the gateway before it could send it.',[readings],grow=0),
        panel('BucketPanel','A Key-Value bucket as tags','The module also shows a Key-Value bucket of the broker as a tag provider. The gateway writes the state and the throughput of each line to the bucket oatmill, straight to the broker. The tags of provider NatsKV read the bucket through the link: they turn bad while it is cut and catch up when it is back.',[bucket],grow=0)],
        custom={'state':STATE},config={'custom.state':kit.struct_binding({'tick':'now(2000)'},'\treturn application.messaging.state()')},live_header=False)
