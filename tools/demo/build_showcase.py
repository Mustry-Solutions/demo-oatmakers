"""The module showcase: every Mustry Solutions module in this demo, and where it is at work.

  /modules   one card per module: what it does, where to see it, and the version this
             gateway runs (system.util.getModules(), read once a minute)

The cards are the MODULES below. A module's version falls back to the one of its file in
third-party-modules/, so the page reads right before the gateway answers. A module that is
in MODULES but not running on the gateway says so on its card.
"""
import json
import re
from pathlib import Path
from view_primitives import *

ROUTE=('/modules','Modules in this demo','Pages/Modules')
MODULE_DIR=Path(__file__).resolve().parents[2]/'third-party-modules'

# (module id, file name prefix in third-party-modules/, name, free, what it is, what it does here, [(link text, route)])
MODULES=[
 ('com.mustrysolutions.powerchartultra','PowerChart-Ultra','PowerChart Ultra',True,
  'A trend chart for Perspective: pens from any historian, a tag browser in the side panel, conditions on the time axis and Chain View.',
  'Every SCADA faceplate opens its tag here. The Trends pages put both historians side by side, mark each ramp-up after a line stop, and draw a 200 ms signal as it arrives.',
  [('Both historians','/trends'),('Conditions and Chain View','/trends/conditions'),('Live 200 ms','/trends/live')]),
 ('com.mustrysolutions.timescaledb','TimescaleDB-Historian','TimescaleDB Historian',False,
  'Tag history in PostgreSQL with TimescaleDB: hypertables, compression and time_bucket aggregates, as an Ignition historian provider.',
  'The plant\'s tags are stored in TimescaleDB and in the SQL Historian at the same time. Compare the two and time the same reads on both.',
  [('TimescaleDB trends','/trends/timescale'),('Historian benchmark','/trends/speed')]),
 ('com.mustrysolutions.notify','Mustry-Notify','Alarm Notifications',False,
  'Alarm notification profiles that retry, fall back to another channel and record an acknowledgement in the name of the person notified.',
  'Trip the kiln fan, take the control room channel down, and see the message retried, rerouted to the on-call phone and acknowledged.',
  [('Notifications','/notifications')]),
 ('com.mustrysolutions.observability','Mustry-Observability','Observability',False,
  'The gateway\'s health and your own numbers as standard Prometheus metrics, ready for Grafana.',
  'The gateway and the plant report to Prometheus. Break something on another page and watch it arrive in the metrics and the Grafana dashboard.',
  [('Observability','/integrations/observability')]),
 ('com.mustrysolutions.nats','Mustry-NATS','NATS',False,
  'Publishes tag data to NATS from Ignition, with store and forward on the gateway\'s disk.',
  'The plant publishes its line readings to a NATS broker. Cut the link and see the readings wait on the gateway and arrive in order, none missing.',
  [('NATS','/integrations/nats')]),
 ('com.mustrysolutions.amqp','Mustry-AMQP','AMQP',False,
  'AMQP messaging for Ignition: RabbitMQ queues as a source for Event Streams.',
  'The ERP sends production orders through RabbitMQ. Take the plant offline, keep sending, and see each order arrive once when it is back.',
  [('AMQP order queue','/integrations/amqp')]),
 ('com.mustrysolutions.secrets','Mustry-Secrets','Secrets',False,
  'Gateway secrets from HashiCorp Vault, with a cache that keeps them resolving while Vault is out of reach.',
  'Cut the link to Vault and see the key still resolve from the cache while a Vault without one fails. Rotate the key and see the new version picked up.',
  [('Secrets','/integrations/secrets')]),
]
UI=('com.mustrysolutions.perspective.components','Mustry_UI','Mustry UI',True,
    'Perspective components for the screens Ignition does not ship: planning, calendars, data grids, editors, genealogy and touch input.',
    'Every component of the module has a place in the factory. Click one to open the page where it works.')
# (component, where it is, route)
COMPONENTS=[
 ('Resource Timeline','The three lines over shifts, with stops and changeovers','/production'),
 ('Calendar','Cleaning, maintenance and inspections, edited in place','/maintenance'),
 ('Date Time Range Picker','Its output is the range every history query reads','/performance'),
 ('Data Grid','Batches in the selected dates, with their measurements','/quality'),
 ('Branching Diagram','A batch\'s genealogy, from delivery to pallet: open a batch','/quality'),
 ('Pan & Zoom View','Holds each fixed-size SCADA drawing','/scada'),
 ('Code Editor','A recipe as JSON, checked on the gateway','/recipes'),
 ('Rich Text Editor','The shift handover note with its checklist','/handover'),
 ('Schedule, Roster, User and Holiday Manager','The admin family in a tab container','/team'),
 ('On-Screen Keyboard','Numeric keypad for batch output in touch panel mode','/operator'),
 ('Color Picker','Line colours for the charts and the planning timeline','/settings'),
 ('Idle Guard','A screensaver on every page that wakes on an alarm','/settings'),
 ('Toasts','The result of every save, such as a recipe','/recipes'),
]

def key(module_id):
    """A module id as a camelCase property name (Perspective reads dots in a path as nesting):
    com.mustrysolutions.perspective.components is perspectiveComponents."""
    words=module_id.split('.')[2:]
    return words[0]+''.join(w.capitalize() for w in words[1:])

def component(module_id):
    k=key(module_id);return k[0].upper()+k[1:]

def shipped_version(prefix):
    """The version in the name of the module's file in third-party-modules/."""
    found=[m.group(1) for f in MODULE_DIR.glob(prefix+'-*.modl') for m in [re.match(re.escape(prefix)+r'-(.+)\.modl$',f.name)] if m]
    if len(found)!=1:raise SystemExit('Expected one %s-*.modl in third-party-modules/, found %d'%(prefix,len(found)))
    return found[0]

# Runs on the gateway: the version and state of each module on the page. A getModules()
# that is missing or fails leaves the shipped versions in place ("Installed").
STATUS_SCRIPT='''\tfrom java.lang import Throwable
\tmodules = %s
\tfound = {}
\ttry:
\t\tdata = system.util.getModules()
\t\tcolumns = list(data.getColumnNames())
\t\tfor row in range(data.getRowCount()):
\t\t\tfound[str(data.getValueAt(row, "Id"))] = dict((c, data.getValueAt(row, c)) for c in columns)
\texcept (Exception, Throwable):
\t\treturn dict((k, {"version": v, "status": "Installed", "running": True}) for k, (i, v) in modules.items())
\tresult = {}
\tfor k, (i, shipped) in modules.items():
\t\tmodule = found.get(i)
\t\tif module is None:
\t\t\tresult[k] = {"version": shipped, "status": "Not installed", "running": False}
\t\t\tcontinue
\t\tstate = str(module.get("State") or "")
\t\trunning = state.upper() in ("", "ACTIVE", "RUNNING")
\t\tresult[k] = {"version": str(module.get("Version") or shipped), "status": "Running" if running else state.capitalize(), "running": running}
\treturn result'''

def pill(name,text,classes=''):return label(name,text,('Demo/ModulePill '+classes).strip())

def status_pills(module_id,free):
    path='view.custom.modules.'+key(module_id)
    version=pill('Version','','Demo/ModuleVersion');version['propConfig']={'props.text':expr('"v" + try({%s.version}, "")'%path)}
    status=pill('Status','','');status['propConfig']={'props.text':expr('try({%s.status}, "Installed")'%path),
        'props.style.classes':expr('if(try({%s.running}, true), "Demo/ModulePill Demo/ModuleRunning", "Demo/ModulePill Demo/ModuleStopped")'%path)}
    licence=pill('Licence','Free' if free else 'Licensed')
    return flex('Pills',[version,status,licence],'row','Demo/ModulePills')

def go(n,route):
    n['events']={'dom':{'onClick':{'type':'nav','scope':'C','config':{'page':route}}}};return n

def link(name,text,route):
    b=button(name,text,page=route,classes='Demo/QuietButton')
    b['position']['basis']='auto';b['props']['style']['whiteSpace']='nowrap';return b

def card(module_id,name,free,what,here,links):
    return flex(component(module_id),[
        flex('Head',[label('Name',name,'Demo/SectionTitle'),status_pills(module_id,free)],'row','Demo/Spread'),
        label('What',what,'Demo/Body'),
        flex('Here',[label('HereTitle','IN THIS DEMO','Demo/Eyebrow'),label('HereText',here,'Demo/Muted')],classes='Demo/ModuleHere'),
        flex('Links',[link('Link%d'%i,t,r) for i,(t,r) in enumerate(links)],'row','Demo/Filters Demo/ModuleLinks')],
        classes='Demo/Panel Demo/ModuleCard')

def chip(i,component,where,route):
    return go(flex('Component%d'%i,[label('Name',component,'Demo/ModuleChipName'),label('Where',where,'Demo/Muted')],classes='Demo/ModuleChip'),route)

def build_showcase(page,struct_binding):
    modules={key(i):(i,shipped_version(f)) for i,f,*_ in [UI]+MODULES}
    ui_id,_,ui_name,ui_free,ui_what,ui_here=UI
    ui=flex('MustryUi',[
        flex('Head',[label('Name',ui_name,'Demo/SectionTitle'),status_pills(ui_id,ui_free)],'row','Demo/Spread'),
        label('What',ui_what,'Demo/Body'),
        flex('Here',[label('HereTitle','IN THIS DEMO','Demo/Eyebrow'),label('HereText',ui_here,'Demo/Muted')],classes='Demo/ModuleHere'),
        flex('Components',[chip(i,*c) for i,c in enumerate(COMPONENTS)],'row','Demo/ModuleGrid Demo/ModuleChips')],
        classes='Demo/Panel Demo/ModuleCard',grow=0)
    cards=flex('Modules',[card(i,n,free,what,here,links) for i,_,n,free,what,here,links in MODULES],'row','Demo/ModuleGrid Demo/ModuleCards')
    note=label('Versions','Versions and states are what this gateway reports for its installed modules. Every module here is in the factory\'s configuration, shipped and installed by the same pipeline as the screens.','Demo/Muted')
    page(ROUTE[2],'Modules in this demo','Eight Mustry Solutions modules run this factory. Each card says what the module does here and opens the page where it is at work.',
         [ui,cards,note],
         custom={'modules':{k:{'version':v,'status':'Installed','running':True} for k,(i,v) in modules.items()}},
         config={'custom.modules':struct_binding({'tick':'now(60000)'},STATUS_SCRIPT%json.dumps(modules))},live_header=False)
    return [ROUTE]

SHOWCASE_CSS='''
.psc-Demo\\/ModuleCard { gap:14px; }
.psc-Demo\\/ModulePills { gap:6px; align-items:center; flex-wrap:wrap; overflow:visible; }
.psc-Demo\\/ModulePill { flex:0 0 auto !important; padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700; white-space:nowrap; border:1px solid var(--demo-line); background:#fff; color:var(--demo-muted); }
.psc-Demo\\/ModuleVersion { font-variant-numeric:tabular-nums; color:var(--demo-ink); }
.psc-Demo\\/ModuleRunning { color:#2d6a4f; border-color:#b7d6c4; background:#edf6f0; }
.psc-Demo\\/ModuleStopped { color:var(--demo-warn); border-color:#ead3a8; background:#fdf3e0; }
.psc-Demo\\/ModuleHere { gap:4px; overflow:visible; }
.psc-Demo\\/ModuleChip { background:#fff; border:1px solid var(--demo-line); border-radius:6px; padding:12px 14px; gap:4px; cursor:pointer; transition:border-color .15s ease, box-shadow .15s ease; }
.psc-Demo\\/ModuleChip:hover { border-color:var(--demo-accent); box-shadow:0 1px 4px rgba(20,28,36,.12); }
.psc-Demo\\/ModuleChipName { font-size:14px; font-weight:700; color:var(--demo-ink); white-space:normal; }
.psc-Demo\\/ModuleCard .psc-Demo\\/Spread { flex-wrap:wrap; }
/* A grid, not a wrapping row: a lone last card keeps the width of the others. */
.psc-Demo\\/ModuleGrid { display:grid !important; gap:14px; overflow:visible; }
.psc-Demo\\/ModuleChips { grid-template-columns:repeat(auto-fill, minmax(230px, 1fr)); }
.psc-Demo\\/ModuleCards { grid-template-columns:repeat(auto-fill, minmax(min(340px, 100%), 1fr)); gap:18px; }
.psc-Demo\\/ModuleGrid > * { min-width:0; }
/* The links sit on the card's bottom edge, level across a row of cards. */
.psc-Demo\\/ModuleLinks { margin-top:auto; flex-wrap:wrap !important; }
'''
