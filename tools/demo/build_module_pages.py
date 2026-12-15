"""Pages that show what the commercial Mustry modules do when something goes wrong.

  /notifications          Alarm Notifications: trip the kiln fan, take the first channel down, and
                          see the message retried, rerouted to the on-call phone and acknowledged
  /integrations/<scene>   one page per module in SCENES below, under the Integrations menu group

Each scene breaks something on purpose. What a visitor breaks here is shared by everyone
on the demo, like the plant itself, and heals by itself after a few minutes.

A scene is a module tools/demo/scene_<name>.py with
  ROUTE = ('/integrations/<name>', 'Menu title', 'Pages/Integrations/<Name>')
  CSS   = '' or its own style classes
  def build(kit): ...   builds the view with kit.page(ROUTE[2], ...)
and one entry in SCENES. `kit` carries the page builders of build_views.py (page,
struct_binding, bind_script, grid, select) and the helpers of this file (act, wide, fact, tint).
"""
from types import SimpleNamespace
from view_primitives import *
import scene_amqp
import scene_nats
import scene_observability
import scene_secrets

SCENES=[scene_nats,scene_amqp,scene_secrets,scene_observability]

def act(call,title):
    """A button script: run application.<call> on the gateway, which returns (done, message);
    toast the message and read the page's state again."""
    return ('\tdone, message = application.%s\n\tsystem.mustry.toast(message=message, title=%r, type="success" if done else "info")\n'
            '\tself.view.refreshBinding("custom.state")')%(call,title)

def wide(n):
    """A button in a row is as wide as its text (the primitive's 40px is a height in a column)."""
    n['position']['basis']='auto';n['props']['style']['height']='40px';n['props']['style']['whiteSpace']='nowrap';return n

def tint(g,field,styles,empty='Nothing yet.'):
    """A Mustry UI Data Grid (kit.grid) whose cells in one column take their colour from what they say."""
    next(c for c in g['props']['config']['columns'] if c['field']==field)['cellStyles']=[{'equals':v,'color':c,'background':bg} for v,c,bg in styles]
    g['props']['config'].update({'showExport':False,'emptyMessage':empty});return g

def fact(name,title,path):
    value=bound_label(name+'Value',path,'Demo/FactValue')
    return flex(name,[label(name+'Title',title,'Demo/Muted'),value],classes='Demo/Fact',basis='200px',grow=1)

def notifications(page,struct_binding,bind_script,grid):
    trip=wide(button('Trip','Trip the kiln fan',script=act('notify.trip()','Kiln fan FN401')))
    trip['propConfig']={'props.enabled':prop('view.custom.state.canTrip')}
    down=wide(button('Down','Take the control room down',script=act('notify.breakChannel()','Control room'),classes='Demo/QuietButton'))
    down['propConfig']={'position.display':expr('!{view.custom.state.down}')}
    up=wide(button('Up','Bring the control room back',script=act('notify.restoreChannel()','Control room'),classes='Demo/QuietButton'))
    up['propConfig']={'position.display':prop('view.custom.state.down')}
    controls=panel('Try','Break it','The trip is staged: it raises the six alarms a kiln fan trip sets off, without stopping the simulated plant. Everyone on the demo sees the same trip.',[
        flex('Buttons',[trip,down,up],'row','Demo/Filters'),
        flex('Facts',[fact('Fan','Kiln fan FN401','view.custom.state.tripText'),fact('Channel','Control room channel','view.custom.state.channelText')],'row','Demo/Wrap')],basis='420px')
    setup=panel('Setup','What is configured','Nothing here is custom code: it is Ignition alarming with two notification profiles of the module.',[
        label('Steps','1. The six alarms name the pipeline Mill, made in the Designer.\n2. Mill waits 3 seconds, so one trip becomes one message instead of six.\n3. It notifies the roster ControlRoom through the profile ControlRoom: a webhook, three attempts with a growing wait.\n4. When the third attempt fails, the profile falls back to OnCall.\n5. The message carries a one-time token. Acknowledging with it is recorded in the name of the person notified.','Demo/Steps'),
        label('Receivers','Both webhooks are received by this gateway, so nothing leaves the demo. A drive fault in the plant is sent the same way.','Demo/Muted')],basis='420px')
    attempts=tint(grid('Attempts','view.custom.state.attempts',[('at','Time',110),('channel','Channel',160),('attempt','Attempt',110),('answer','Answer',170),('summary','Message',420)],key='id',height='340px'),
        'answer',[('200 received','#3f4a54','#eef1f3'),('503 no answer','#b23b34','#fbeceb')],'Nothing yet. Trip the kiln fan.')
    inbox=tint(grid('Inbox','view.custom.state.inbox',[('at','Time',110),('channel','Arrived on',160),('to','For',130),('summary','Message',360),('alarms','Alarms',100),('status','Status',160)],key='id',height='300px',selectable=True),
        'status',[('Waiting','#b57a17','#fdf3e0'),('Acknowledged','#3f4a54','#eef1f3'),('Expired','#5d666e','#f1f3f5')],'Nothing yet. Trip the kiln fan.')
    ack=wide(button('Ack','Acknowledge as the shift lead',script=act('notify.acknowledge(self.view.custom.selected)','Acknowledgement')))
    ack['propConfig']={'props.enabled':expr('{view.custom.selected} > 0')}
    chosen=label('Chosen','','Demo/Muted');chosen['propConfig']={'props.text':expr('if({view.custom.selected} > 0, "Acknowledging uses the token that message carried.", "Click a message that is waiting, then acknowledge it.")')}
    page('Pages/Notifications','Alarm notifications','An alarm has to reach a person. Trip the kiln fan, take the first channel down, and see the message still arrive.',[
        flex('Top',[controls,setup],'row','Demo/Wrap'),
        flex('Counts',[fact('Delivered','Messages delivered','view.custom.state.delivered'),fact('Failed','Attempts that got no answer','view.custom.state.failed'),fact('Rescued','Delivered by the fallback','view.custom.state.rescued')],'row','Demo/Wrap'),
        panel('Delivered','What arrived','The messages a channel accepted. One trip is one message, whichever channel took it.',[inbox,flex('AckRow',[ack,chosen],'row','Demo/Filters')],grow=0),
        panel('AttemptsPanel','Every attempt','Each time the module called a channel, and what the channel answered. A 503 is retried, then rerouted.',[attempts],grow=0)],
        custom={'state':{'tripped':False,'canTrip':True,'down':False,'tripText':'','channelText':'','attempts':[],'inbox':[],'delivered':0,'failed':0,'rescued':0},'selected':0},
        config={'custom.state':struct_binding({'tick':'now(2000)'},'\treturn application.notify.state()'),
                'custom.selected':bind_script('/root/Delivered/Inbox.props.state.selection','\treturn int(value[0]) if value else 0')},live_header=False)

def build_module_pages(page,struct_binding,bind_script,grid,select):
    """Build every page of this file and of SCENES. Returns (routes, entries of the Integrations menu group)."""
    notifications(page,struct_binding,bind_script,grid)
    kit=SimpleNamespace(page=page,struct_binding=struct_binding,bind_script=bind_script,grid=grid,select=select,act=act,wide=wide,fact=fact,tint=tint)
    for scene in SCENES:scene.build(kit)
    return [('/notifications','Alarm notifications','Pages/Notifications')]+[scene.ROUTE for scene in SCENES],[(scene.ROUTE[1],scene.ROUTE[0]) for scene in SCENES]

def module_css():return MODULE_CSS+''.join(scene.CSS for scene in SCENES)

MODULE_CSS='''
.psc-Demo\\/Fact { background:#fff; border:1px solid var(--demo-line); border-radius:6px; padding:12px 16px; gap:4px; }
.psc-Demo\\/FactValue { font-size:16px; font-weight:600; color:var(--demo-ink); font-variant-numeric:tabular-nums; }
.psc-Demo\\/Steps { font-size:13px; line-height:1.7; white-space:pre-line; }
'''
