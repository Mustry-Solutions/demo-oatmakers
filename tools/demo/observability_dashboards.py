"""The Grafana dashboards of the Observability scene, in services/observability/grafana/dashboards/.

  ignition-gateway-overview.json   the two dashboards of the Mustry Observability module's
  ignition-fleet-overview.json     Grafana pack (services/observability/pack/, as released),
                                   without what needs Loki: this stack has Prometheus only
  oatmakers-plant.json             the plant's numbers, the alarms and the alert rule, made here

Grafana reads the folder read-only, so this file is the only place to change a dashboard.
scene_observability.py runs build(); `python3 tools/demo/build_views.py` therefore writes
the dashboards too, and tools/demo/check_generated.py checks them.
"""
import json
from view_primitives import ROOT, write

PACK=ROOT/'services/observability/pack'
OUT=ROOT/'services/observability/grafana/dashboards'
DS={'type':'prometheus','uid':'prometheus'}
CUSTOM='ignition_custom_oatmakers_'
RULE='OatmakersNotificationAttemptsFailing'
# Colour follows what a series is, never its position: three lines, two channels, and the
# reserved status colours for what is a state (an alarm priority, an attempt without an answer).
BLUE,ORANGE,AQUA,GREY='#257de0','#f47230','#00b894','#8b9198'
GOOD,WARNING,SERIOUS,CRITICAL='#0aac23','#fbb315','#f18a59','#dc3c3d'


def is_loki(item):
    return (item.get('datasource') or {}).get('type')=='loki'


def from_pack(name):
    """A dashboard of the pack, minus its Loki variable, log panels and log annotations."""
    d=json.loads((PACK/name).read_text())
    d['panels']=[p for p in d['panels'] if not is_loki(p)]
    d['templating']['list']=[v for v in d['templating']['list'] if v.get('query')!='loki']
    if 'annotations' in d:d['annotations']['list']=[a for a in d['annotations']['list'] if not is_loki(a)]
    d['editable']=False
    write(OUT/name,d)


def target(expr,legend='',instant=False):
    return dict({'datasource':DS,'expr':expr,'legendFormat':legend,'refId':'A'},**({'instant':True,'range':False} if instant else {}))


def colours(pairs):
    """Fixed colour per series, matched on its name in the legend."""
    return [{'matcher':{'id':'byName','options':pattern},'properties':[{'id':'color','value':{'mode':'fixed','fixedColor':colour}}]} for pattern,colour in pairs]


def stat(title,expr,x,w=4,unit='none',decimals=0,mappings=None,description=''):
    """A headline number. It is plain text unless a mapping gives a state its colour and its word."""
    return {'type':'stat','title':title,'description':description,'gridPos':{'h':4,'w':w,'x':x,'y':0},'datasource':DS,'targets':[target(expr,instant=True)],
            'fieldConfig':{'defaults':{'unit':unit,'decimals':decimals,'mappings':mappings or [],'color':{'mode':'fixed','fixedColor':'text'}},'overrides':[]},
            'options':{'colorMode':'background' if mappings else 'none','graphMode':'none','textMode':'value','reduceOptions':{'calcs':['lastNotNull'],'fields':'','values':False}}}


def series(title,targets,x,y,series_colours,unit='none',step=False,bars=False,description='',minimum=0,maximum=None,at_least=None):
    """A time series panel: one y axis, 2px lines, a legend below, one tooltip for all series."""
    custom={'drawStyle':'bars' if bars else 'line','lineWidth':2,'fillOpacity':70 if bars else 0,'showPoints':'never','spanNulls':False,
            'lineInterpolation':'stepAfter' if step else 'linear','stacking':{'mode':'normal' if bars else 'none','group':'A'},'axisSoftMin':0}
    if at_least:custom['axisSoftMax']=at_least   # a count axis that does not read 0 to 100 while nothing happened
    defaults={'unit':unit,'min':minimum,'custom':custom,'color':{'mode':'fixed','fixedColor':GREY}}
    if maximum is not None:defaults['max']=maximum
    for i,t in enumerate(targets):t['refId']='ABCDEF'[i]
    return {'type':'timeseries','title':title,'description':description,'gridPos':{'h':8,'w':12,'x':x,'y':y},'datasource':DS,'targets':targets,
            'fieldConfig':{'defaults':defaults,'overrides':colours(series_colours)},
            'options':{'legend':{'displayMode':'list','placement':'bottom','showLegend':True},'tooltip':{'mode':'multi','sort':'desc'}}}


def state_map(*states):
    return [{'type':'value','options':{str(value):{'text':text,'color':colour,'index':i}}} for i,(value,text,colour) in enumerate(states)]


def plant():
    attempts=CUSTOM+'notification_attempts_total'
    failing='(2 * max(ALERTS{alertname="%s",alertstate="firing"})) or max(ALERTS{alertname="%s",alertstate="pending"}) or vector(0)'%(RULE,RULE)
    panels=[
        stat('Lines producing','sum(%sline_producing)'%CUSTOM,0,description='One line in application.demo: a gauge per line, 1 while it produces.'),
        stat('Throughput','sum(%sline_throughput_kg_per_hour)'%CUSTOM,4,unit='kg/h',description='One line in application.demo: a gauge per line.'),
        stat('Active alarms','sum(ignition_alarms_events{state=~"active.*"}) or vector(0)',8,description='Exported by the module itself, counted every 30 seconds.'),
        stat('Failed attempts','sum(%s{answer!="200"}) or vector(0)'%attempts,12,description='Notification attempts that got no answer. One line in application.notify, counted since the gateway started.'),
        stat('Alert rule','%s'%failing,16,mappings=state_map((0,'Quiet','transparent'),(1,'Pending',WARNING),(2,'Firing',CRITICAL)),
             description='The rule %s in Prometheus: a notification channel did not answer in the last two minutes.'%RULE),
        stat('Links cut','sum(%slinks_cut_total) or vector(0)'%CUSTOM,20,description='One line in application.links. Counted since the gateway started.'),
        series('Notification attempts since the gateway started',[target('sum by (channel, answer) (%s)'%attempts,'{{channel}} answered {{answer}}')],0,4,
               [('control-room answered 200',BLUE),('on-call answered 200',AQUA),('control-room answered 503',CRITICAL),('on-call answered 503',SERIOUS)],step=True,at_least=3,
               description='Each time the Alarm Notifications module called a channel, by the HTTP status the channel answered. Empty until the first attempt since the gateway started.'),
        series('Alarms raised, by priority',[target('sum by (priority) (increase(ignition_alarms_activations_total[1m]))','{{priority}}')],12,4,
               [('critical',CRITICAL),('high',SERIOUS),('medium',WARNING),('low',BLUE),('diagnostic',GREY)],bars=True,at_least=6,
               description='Alarms that became active in the minute before. The module counts them as they happen; the kiln fan trip raises six.'),
        series('Throughput by line',[target(CUSTOM+'line_throughput_kg_per_hour','Line {{line}}')],0,12,[('Line 1',BLUE),('Line 2',ORANGE),('Line 3',AQUA)],unit='kg/h',
               description='One line in application.demo: a gauge per line.'),
        series('Active alarms',[target('sum(ignition_alarms_events{state="active_unacked"}) or vector(0)','Not acknowledged'),
                                target('sum(ignition_alarms_events{state="active_acked"}) or vector(0)','Acknowledged')],12,12,
               [('Not acknowledged',SERIOUS),('Acknowledged',GREY)],step=True,at_least=6,description='Exported by the module itself, counted every 30 seconds.'),
        series('Gateway CPU and Java heap in use',[target('ignition_gateway_cpu_utilization_ratio','CPU'),target('ignition_gateway_memory_heap_utilization_ratio','Heap')],0,20,
               [('CPU',BLUE),('Heap',ORANGE)],unit='percentunit',maximum=1,description='Exported by the module itself. Both are a share of what the gateway may use.'),
        {'type':'table','title':'Alert rules pending or firing','description':'Every rule in Prometheus that is not quiet: the one of this plant and those of the module\'s rule pack.',
         'gridPos':{'h':8,'w':12,'x':12,'y':20},'datasource':DS,'targets':[dict(target('ALERTS',instant=True),format='table')],
         'fieldConfig':{'defaults':{'custom':{'align':'left'}},'overrides':[]},'options':{'showHeader':True,'cellHeight':'sm'},
         'transformations':[{'id':'organize','options':{'excludeByName':{'Time':True,'Value':True,'__name__':True,'instance':True,'job':True,'otel_scope_name':True},
                             'indexByName':{'alertname':0,'alertstate':1,'severity':2},'renameByName':{'alertname':'Rule','alertstate':'State','severity':'Severity'}}}]}]
    for i,p in enumerate(panels):p['id']=i+1
    write(OUT/'oatmakers-plant.json',{'uid':'oatmakers-plant','title':'Oatmakers plant','tags':['oatmakers'],'timezone':'browser','editable':False,'graphTooltip':1,
        'refresh':'10s','time':{'from':'now-15m','to':'now'},'timepicker':{'refresh_intervals':['10s','30s','1m','5m']},'schemaVersion':39,
        'templating':{'list':[]},'annotations':{'list':[]},'panels':panels})


def build():
    for old in OUT.glob('*.json'):old.unlink()
    from_pack('ignition-gateway-overview.json')
    from_pack('ignition-fleet-overview.json')
    plant()
