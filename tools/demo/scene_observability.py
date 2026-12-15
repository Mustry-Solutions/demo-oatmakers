"""The Observability scene: the gateway's health and the plant's numbers in Prometheus and Grafana.

  /integrations/observability   key numbers read from the Mustry Observability module's own
                                endpoint, the plant dashboard of Grafana in a frame, and the two
                                failures of the Notifications page to watch arrive in both

The page adds no way to break something and makes no load: its buttons are the staged kiln
fan trip and the control room outage of application.notify. Its state is
application.telemetry.state(). The Grafana dashboards are generated too, by
observability_dashboards.py, which this scene runs.
"""
from view_primitives import *
import observability_dashboards

ROUTE=('/integrations/observability','Observability','Pages/Integrations/Observability')
CSS='''
.psc-Demo\\/Frame { border:1px solid var(--demo-line); border-radius:4px; background:#fff; }
'''
EMPTY={'tripped':False,'canTrip':True,'down':False,'tripText':'','channelText':'','exporting':True,'series':'','rows':[],'moduleText':'',
       'cpu':'','heap':'','threads':'','uptime':'','sessions':'','alarms':'','raised':'','answered':'','unanswered':'','linksCut':'','producing':'',
       'throughput':'','orders':'','ruleText':'','grafanaUp':False,'grafanaText':'','embedUrl':'','plantUrl':'','gatewayUrl':''}
STEPS='''1. The Mustry Observability module is installed. It serves the gateway's health as Prometheus metrics on port 9464, with no project code.
2. A number of the plant is one line where the event already happens. In the script that receives a notification attempt:
     application.telemetry.count('notification.attempts', {'channel': channel, 'answer': status})
   That is the module's system.observability.incCounter, behind a guard for a gateway without the module.
3. Prometheus reads the endpoint every 10 seconds and keeps three days.
4. Grafana shows the two dashboards that come with the module and one made for this plant. Visitors can look, not change.
5. One alert rule in Prometheus watches for notification attempts that got no answer.'''

def open_tab(path):
    """A button script: open one of Grafana's pages in a new tab."""
    return '\tsystem.perspective.navigate(url=self.view.custom.state.%s, newTab=True)'%path

def build(kit):
    observability_dashboards.build()
    wide,act=kit.wide,kit.act
    def fact(name,title,path,basis='200px'):
        n=kit.fact(name,title,'view.custom.state.'+path);n['position']['basis']=basis;return n
    def third(name,title,path):return fact(name,title,path,'30%')   # six facts make two rows of three
    trip=wide(button('Trip','Trip the kiln fan',script=act('notify.trip()','Kiln fan FN401')))
    trip['propConfig']={'props.enabled':prop('view.custom.state.canTrip')}
    down=wide(button('Down','Take the control room down',script=act('notify.breakChannel()','Control room'),classes='Demo/QuietButton'))
    down['propConfig']={'position.display':expr('!{view.custom.state.down}')}
    up=wide(button('Up','Bring the control room back',script=act('notify.restoreChannel()','Control room'),classes='Demo/QuietButton'))
    up['propConfig']={'position.display':prop('view.custom.state.down')}
    controls=panel('Try','Break it','Nothing on this page makes load on the server. These are the two failures of the Alarm notifications page: the staged kiln fan trip and the control room that stops answering. Everyone on the demo sees the same trip.',[
        flex('Buttons',[trip,down,up,wide(button('Notifications','Open Alarm notifications',page='/notifications',classes='Demo/QuietButton'))],'row','Demo/Filters'),
        flex('Facts',[fact('Fan','Kiln fan FN401','tripText'),fact('Channel','Control room channel','channelText')],'row','Demo/Wrap'),
        flex('Seen',[fact('Raised','Alarms raised since the gateway started','raised'),fact('Rule','Alert rule in Prometheus','ruleText')],'row','Demo/Wrap'),
        label('How','Trip the fan: six alarms are counted at once, by the module. Take the control room down first and the attempts that got no answer are counted too, and the alert rule fires within half a minute. It is quiet again two minutes after the last failed attempt.','Demo/Muted')],basis='420px')
    setup=panel('Setup','What is configured','The gateway exports its own health. The plant adds one line per number.',[
        label('Steps',STEPS,'Demo/Steps'),
        label('Source','The numbers on this page are read from the module\'s endpoint by a gateway script, so they are here when Grafana is not.','Demo/Muted')],basis='420px')
    health=panel('Health','The gateway, with no code','What the module exports by itself. Active alarms are counted every 30 seconds, the rest is read when asked.',[
        flex('HealthFacts',[third('Module','Mustry Observability module','moduleText'),third('Cpu','Gateway CPU','cpu'),third('Heap','Java heap in use','heap'),
            third('Uptime','Running for','uptime'),third('Sessions','Perspective sessions','sessions'),third('Alarms','Active alarms','alarms')],'row','Demo/Wrap')],grow=0)
    plant=panel('Plant','The plant, one line each','Counted since the gateway started. A link can be cut on the pages of the other modules.',[
        flex('PlantFacts',[third('Answered','Notification attempts answered','answered'),third('Unanswered','Attempts that got no answer','unanswered'),third('Links','Links cut','linksCut'),
            third('Producing','Lines producing','producing'),third('Throughput','Throughput of the three lines','throughput'),third('Orders','Orders and batch outputs entered','orders')],'row','Demo/Wrap')],grow=0)
    series=kit.tint(kit.grid('Rows','view.custom.state.rows',[('metric','Metric',430),('labels','Labels',330),('value','Value',110),('source','Where it comes from',250)],key='id',height='380px'),
        'source',[('The module, no code','#5d666e','#f1f3f5')],'The module is not exporting right now.')
    frame=node('ia.display.iframe','Dashboard',{'src':''},basis='850px',classes='Demo/Frame')
    frame['propConfig']={'props.src':prop('view.custom.state.embedUrl'),'position.display':prop('view.custom.state.grafanaUp')}
    missing=label('Missing','','Demo/Status');missing['propConfig']={'props.text':prop('view.custom.state.grafanaText'),'position.display':expr('!{view.custom.state.grafanaUp}')}
    links=flex('Links',[wide(button('OpenPlant','Open the plant dashboard',script=open_tab('plantUrl'),classes='Demo/QuietButton')),
        wide(button('OpenGateway','Open the gateway dashboard of the module',script=open_tab('gatewayUrl'),classes='Demo/QuietButton'))],'row','Demo/Filters')
    links['propConfig']={'position.display':prop('view.custom.state.grafanaUp')}
    kit.page(ROUTE[2],'Observability','The gateway reports its own health and the plant\'s numbers as standard Prometheus metrics. Break something in the demo and see it arrive here and in Grafana.',[
        flex('Top',[controls,setup],'row','Demo/Wrap'),health,plant,
        panel('Grafana','The same numbers in Grafana','The plant dashboard, read from Prometheus. It refreshes every 10 seconds and shows the last 15 minutes.',[missing,frame,links],grow=0),
        panel('Series','What the endpoint serves','The series of the plant and the alarm series of the module, as Prometheus reads them.',[series],grow=0)],
        custom={'state':EMPTY},config={'custom.state':kit.struct_binding({'tick':'now(2000)'},'\treturn application.telemetry.state()')},live_header=False)
