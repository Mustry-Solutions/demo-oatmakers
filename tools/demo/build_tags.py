"""Build the OatMill UDTs and one tag instance per instrument, drive, valve and silo on the SCADA screens.

The gateway timer writes the simulated process values into these memory tags
every second (application.demo.tick); the screens bind to the tags.
"""
import ast,json,re,shutil
from view_primitives import ROOT

TAGS=ROOT/'services/config/resources/core/ignition'
CODE=ROOT/'projects/oatmakers/ignition/script-python/application/demo/code.py'
# Alarm limits for the measurements that the line telemetry drives; the
# simulated areas alarm outside four times their normal swing.
LIMITS={'temperature':(55.0,86.0),'moisture':(10.5,13.0)}


def model():
    source=CODE.read_text(encoding='utf-8')
    return ast.literal_eval(re.search(r'\nSCADA = (\{.*?\n\})\n',source,re.S).group(1))


def param(value):
    return {'dataType':{str:'String',int:'Int4',float:'Float8'}[type(value)],'value':value}


def member(name,dataType,**config):
    return dict({'name':name,'tagType':'AtomicTag','valueSource':'memory','dataType':dataType},**config)


def udt(name,params,tags):
    return {'name':name,'tagType':'UdtType','parameters':{k:param(v) for k,v in params.items()},'tags':tags}


def bound(param):
    """A tag property bound to a UDT parameter; plain braces in a property stay literal."""
    return {'bindType':'parameter','binding':'{%s}'%param}


def info(name,param,dataType='String'):
    """Expression member exposing a UDT parameter, so a template only needs the instance path."""
    return member(name,dataType,valueSource='expr',expression='{%s}'%param)


# The charted member of every instrument, drive, valve and silo keeps its history
# in the TimescaleDB historian `Timescale`, the one the Trends pages read: at
# most a sample every 10 s, and one every 5 min while the value stands still.
HISTORY={'historyEnabled':True,'historyProvider':'Timescale','historicalDeadband':0.0,
         'historyTimeDeadband':10,'historyTimeDeadbandUnits':'SEC','historyMaxAge':5,'historyMaxAgeUnits':'MIN'}

# Ignition alarms on the same members. The limits are the instance's own LowLimit and
# HighLimit, so a limit written from a faceplate moves the alarm; signals without real
# limits carry placeholders of +/-1e9 and never alarm. Five seconds on-delay keeps a
# value that touches its limit from chattering.
def alarm(name,mode,priority,label,**config):
    # The display path stays the tag's own (OatMill/<Area>/<Tag>/<Member>/<Alarm>): it says where to look.
    return dict({'name':name,'mode':mode,'priority':priority,'timeOnDelaySeconds':5.0,'label':label},**config)
def limit(member):return {'bindType':'Tag','value':'[.]'+member}
def limits(priority):
    return {'alarms':[alarm('High','AboveValue',priority,'Above its high limit',setpointA=limit('HighLimit')),
                      alarm('Low','BelowValue',priority,'Below its low limit',setpointA=limit('LowLimit'))]}
# A drive fault also notifies: pipeline Mill of the project sends it to the shift lead.
PIPELINE='oatmakers/Mill'
FAULT={'alarms':[alarm('Fault','Equality','High','Drive fault',setpointA=1.0,activePipeline=PIPELINE)]}
# The staged trip of the Notifications page: one tag, the six alarms a kiln fan trip sets off.
# TripUntil and ControlRoomDownUntil hold an end time (epoch ms) written by application.notify.
# Links a visitor may cut (application.links, LINKS there): (name, title). One end-time tag each.
LINKS=[('amqp','order broker'),('nats','NATS broker'),('vault','secret store')]
# The NATS scene (application.messaging): the number of the last reading the gateway published.
NATS=[{'name':'Published','tagType':'AtomicTag','valueSource':'memory','dataType':'Int8','value':0,
       'documentation':'The number of the last line reading published to the NATS stream OATMILL.'}]
def trip_alarm(name,priority,label,path):
    return dict(alarm(name,'Equality',priority,label,setpointA=1.0,activePipeline=PIPELINE),timeOnDelaySeconds=0.0,displayPath=path)
NOTIFY=[
 {'name':'TripUntil','tagType':'AtomicTag','valueSource':'memory','dataType':'Int8','value':0,'documentation':'The staged kiln trip lasts until this time (epoch ms).'},
 {'name':'ControlRoomDownUntil','tagType':'AtomicTag','valueSource':'memory','dataType':'Int8','value':0,'documentation':'The control room channel answers 503 until this time (epoch ms).'},
 {'name':'KilnTrip','tagType':'AtomicTag','valueSource':'expr','dataType':'Boolean','expression':'toMillis(now(1000)) < {[.]TripUntil}',
  'documentation':'Staged trip of kiln fan FN401.','alarms':[
   trip_alarm('Fan tripped','Critical','Kiln fan tripped on overload','Kiln/FN401'),
   trip_alarm('Steam shut off','High','Steam shut-off valve closed on interlock','Kiln/SDV411'),
   trip_alarm('Infeed stopped','High','Rotary valve stopped on interlock','Kiln/RV401'),
   trip_alarm('Discharge stopped','High','Rotary valve stopped on interlock','Kiln/RV402'),
   trip_alarm('Temperature falling','Medium','Kiln temperature falling','Kiln/TIC401'),
   trip_alarm('Flaker starved','Medium','No groats arriving at the flaking mill','Flaking/M-FM501')]}]

# Templates and faceplates get the full instance path and read everything from
# these members. Mode, the Manual commands, PositionSP and the alarm limits are written from the
# faceplates; the simulation writes the rest.
UDTS=[
 udt('AnalogInput',{'Kind':'','Description':'','Signal':'','Unit':'','Decimals':1},[
  member('PV','Float8',engUnit=bound('Unit'),documentation=bound('Description'),formatString='#,##0.##',**HISTORY,**limits('Medium')),
  member('LowLimit','Float8',engUnit=bound('Unit'),value=0.0),member('HighLimit','Float8',engUnit=bound('Unit'),value=100.0),
  member('Alarm','Boolean',valueSource='expr',expression='{[.]PV} < {[.]LowLimit} || {[.]PV} > {[.]HighLimit}'),
  info('Kind','Kind'),info('Description','Description'),info('Unit','Unit'),info('Decimals','Decimals','Int4')]),
 udt('Motor',{'Description':'','Signal':'','RatedCurrent':10.0,'Duty':'Duty'},[
  member('Running','Boolean'),member('Fault','Boolean',**FAULT),member('Mode','String',value='Auto',documentation='Auto, Manual or Off'),
  member('ManualRun','Boolean',value=False,documentation='Run command in Manual'),
  member('Current','Float8',engUnit='A',documentation=bound('Description'),**HISTORY),
  info('Description','Description'),info('Duty','Duty'),info('RatedCurrent','RatedCurrent','Float8')]),
 udt('Valve',{'Description':'','Signal':''},[
  member('Open','Boolean'),member('Position','Float8',engUnit='%',documentation=bound('Description'),**HISTORY),
  member('Mode','String',value='Auto',documentation='Auto, Manual or Off'),member('ManualOpen','Boolean',value=False,documentation='Open command in Manual'),
  member('PositionSP','Float8',engUnit='%',value=50.0,documentation='Control valve position in Manual'),
  info('Description','Description')]),
 udt('Silo',{'Description':'','Signal':'','Product':'','Capacity':60},[
  member('Level','Float8',engUnit='%',documentation=bound('Description'),**HISTORY,**limits('Low')),
  member('LowLimit','Float8',engUnit='%',value=10.0),member('HighLimit','Float8',engUnit='%',value=95.0),
  member('Alarm','Boolean',valueSource='expr',expression='{[.]Level} < {[.]LowLimit} || {[.]Level} > {[.]HighLimit}'),
  member('Content','Float8',valueSource='expr',engUnit='t',expression='{[.]Level} * {[.]Capacity} / 100'),
  info('Description','Description'),info('Product','Product'),info('Capacity','Capacity','Float8')]),
 udt('ProcessArea',{'Title':''},[
  member('State','String',value='Starting'),member('Running','Boolean'),member('LastUpdate','DateTime'),info('Title','Title')]),
]


def folder(path,files,content=None):
    path.mkdir(parents=True,exist_ok=True)
    (path/'unary-resource.json').write_text(json.dumps({'scope':'G','version':1,'restricted':False,'overridable':True,
        'files':files,'attributes':{'config':{}}},indent=2))
    if content is not None:
        (path/files[0]).write_text(json.dumps(content,indent=2,ensure_ascii=False)+'\n')


def build_tags(area_tags):
    signals=model()
    folder(TAGS/'tag-type-definition/default/OatMill',['udts.json'],UDTS)
    root=TAGS/'tag-definition/default/OatMill'
    shutil.rmtree(root,ignore_errors=True)
    folder(root,[])
    for area,tags in area_tags.items():
        spec=signals[area]['signals']
        live=signals[area]['line']>0
        covered=set()
        for tag in tags.values():
            params=tag['parameters']
            if tag['typeId'] in ('OatMill/AnalogInput','OatMill/Silo'):
                signal=params['Signal']['value']
                assert signal in spec,(area,tag['name'],signal)
                covered.add(signal)
            if tag['typeId']=='OatMill/AnalogInput':
                base,amplitude,_period=spec[signal]
                low,high=LIMITS.get(signal) if live and signal in LIMITS else (base-4*amplitude,base+4*amplitude)
                if live and signal not in LIMITS:low,high=-1e9,1e9
                # Limits are per-instance member values, so an engineer can tune them on the tag.
                tag['tags']=[{'name':'HighLimit','tagType':'AtomicTag','value':float(round(high,3))},
                             {'name':'LowLimit','tagType':'AtomicTag','value':float(round(low,3))}]
        missing=set(spec)-covered
        assert not missing,(area,sorted(missing))
        folder(root/area.title(),['udts.json'],sorted(tags.values(),key=lambda t:t['name']))
    folder(root/'Notify',['tags.json'],NOTIFY)
    folder(root/'Nats',['tags.json'],NATS)
    if LINKS:folder(root/'Links',['tags.json'],[{'name':name[:1].upper()+name[1:]+'DownUntil','tagType':'AtomicTag','valueSource':'memory','dataType':'Int8','value':0,
        'documentation':'The link to the %s is down until this time (epoch ms).'%title} for name,title in LINKS])
    build_historians()


# The line signals PowerChart Ultra compares in two historians, and the 200 ms live signal.
# application.historians used to make them only at runtime, so each deploy, which replaces
# the gateway's tag definitions with these resources, deleted them and the script made them
# again a second later: both historians retired every tag and started a new entry for it,
# and each chart pen then looked up all of a path's entries. Shipped here, they stay.
HISTORIANS=ROOT/'projects/oatmakers/ignition/script-python/application/historians/code.py'


def historians_model():
    """The tag definitions of application.historians, read from its source with ast:
    the literal constants as they are, and the first five fields of every SIGNALS row
    (the sixth is a lambda). Fails if a row is not five literals."""
    tree=ast.parse(HISTORIANS.read_text(encoding='utf-8'))
    nodes={n.targets[0].id:n.value for n in tree.body
           if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)}
    def literal(name):
        return ast.literal_eval(nodes[name])
    rows=nodes['SIGNALS'].elts
    signals=[tuple(ast.literal_eval(field) for field in row.elts[:5]) for row in rows]
    assert len(signals)==len(rows)>0,'SIGNALS in '+str(HISTORIANS)
    return {'providers':literal('PROVIDERS'),'lines':literal('LINES'),'names':literal('LINE_NAMES'),
            'doc':literal('LINE_DOC'),'since':literal('LIVE_SINCE_TAG'),'live':literal('LIVE_TAG'),
            'folder':literal('LIVE_FOLDER'),'signals':signals,
            'fast_root':literal('FAST_ROOT'),'fast':literal('FAST'),'fast_doc':literal('FAST_DOC')}


def build_historians():
    m=historians_model()
    root=TAGS/'tag-definition/default/Historians'
    shutil.rmtree(root,ignore_errors=True)
    folder(root,['tags.json'],[m['since']])
    for provider in m['providers']:
        folder(root/provider,[])
        for n in m['lines']:
            tags=[]
            for name,dataType,unit,fmt,friendly in m['signals']:
                tag={'name':name,'tagType':'AtomicTag','valueSource':'memory','dataType':dataType,
                     'historyEnabled':True,'historyProvider':provider,'historicalDeadbandStyle':'Discrete',
                     'historicalDeadband':0.0,'tooltip':'%s %s'%(m['names'][n],friendly),'documentation':m['doc']%provider}
                if unit:tag['engUnit']=unit
                if fmt:tag['formatString']=fmt
                tags.append(tag)
            folder(root/provider/('Line%d'%n),['tags.json'],sorted(tags,key=lambda t:t['name']))
        # The one-second store of the speed comparison: written by fastBackfill() only.
        folder(root/provider/m['fast_root'],['tags.json'],sorted(({'name':name,'tagType':'AtomicTag','valueSource':'memory',
            'dataType':'Float8','historyEnabled':True,'historyProvider':provider,'historicalDeadbandStyle':'Discrete',
            'historicalDeadband':0.0,'engUnit':unit,'formatString':fmt,'documentation':m['fast_doc']}
            for name,unit,fmt in m['fast']),key=lambda t:t['name']))
    folder(root/'Timescale'/m['folder'],['tags.json'],[m['live']])
