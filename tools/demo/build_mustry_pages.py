"""Pages for the Mustry UI components the factory screens did not use yet.

  /maintenance   Calendar: cleaning, maintenance and inspections, repeating and single
  /team          Schedule, Roster, User and Holiday Manager in a tab container
  /handover      Rich Text Editor: the shift handover note and its checklist
  /recipes       Code Editor: a recipe as JSON, checked on the gateway before it is saved

The Branching Diagram (batch genealogy), the On-Screen Keyboard (batch output), the
Color Picker (line colours) with the touch and screensaver settings, and the Idle Guard
in the header dock are added to their existing views in build_views.py with the helpers below.

Everything a visitor saves here is kept for that visitor only (application.records).
"""
from view_primitives import *
M='mustrysolutions.perspective.'
OWN='What you save here is yours alone: this public demo shows it back only to you, for 30 days. Settings has a reset.'
# Component events run on the gateway; the library toasts the result and the page reads again.
def on(event,script):return {'type':'script','scope':'G','config':{'script':script}}
def reading(code):
    """A view property read once at start and again after refreshBinding()."""
    return {'binding':{'type':'expr','config':{'expression':'0'},'transforms':[{'type':'script','code':code}]},'persistent':True}
def protect(n):
    # The managers' capability flags are read from props.config; a browser may not rewrite them.
    n.setdefault('propConfig',{})['props.config']={'access':'PROTECTED'};return n

CATEGORIES=[{'id':'cleaning','label':'Cleaning (CIP)','color':'#3f7f8c','icon':'material/cleaning_services'},
            {'id':'maintenance','label':'Planned maintenance','color':'#3f5a73','icon':'material/build'},
            {'id':'inspection','label':'Inspection and calibration','color':'#b57a17','icon':'material/fact_check'},
            {'id':'team','label':'Training and audit','color':'#77689a','icon':'material/school'}]

def maintenance(page):
    calendar=node(M+'display.calendar','Calendar',{'config':{'view':'month','showToolbar':True,'showMiniNav':True,'showExport':False,'showExportIcs':True,
        'editable':True,'selectable':True,'builtInEditor':True,'weekStart':'monday','locale':'en-GB','showWeekends':True,'dayStartHour':4,'dayEndHour':22,
        'scrollToHour':5,'slotMinutes':30,'scrollToNow':True,'refreshSeconds':60,'showLegend':True,'categories':CATEGORIES,
        'emptyMessage':'Nothing planned.'},'data':{'events':[]},'state':{'view':'month','followNow':False,'hiddenCategories':[]},'style':{'classes':'Demo/Calendar'}},basis='720px')
    calendar['propConfig']={'props.data.events':prop('view.custom.events')}
    calendar['events']={'component':{'onChange':on('onChange','\tapplication.records.calendarChange(self.session, event)\n\tself.view.refreshBinding("custom.events")')}}
    help_=label('Help','Drag across empty days or hours to plan a job, drag a job to move it, or click one to edit it. A repeating job asks whether the change is for that day or for the whole series. The .ics button hands the plan to Outlook or Google Calendar.','Demo/Muted')
    page('Pages/Maintenance','Maintenance calendar','Cleaning, planned maintenance and inspections for the three lines and the utilities.',
         [calendar,help_,label('Own',OWN,'Demo/Muted')],custom={'events':[]},
         config={'custom.events':reading('\treturn application.records.load("calendar", application.records.visitor(self.session))')},live_header=False)

def team(page):
    managers=[]
    for i,(name,kind,data,events,config) in enumerate([
        ('Schedules','schedulemanager',{'schedules':'schedules'},{'onScheduleSave':'scheduleSave','onScheduleDelete':'scheduleDelete'},
         {'timezone':'Europe/Brussels','firstDayOfWeek':'monday','dayStartHour':0,'dayEndHour':24,'snapMinutes':30}),
        ('Rosters','rostermanager',{'rosters':'rosters','availableUsers':'users'},{'onRosterSave':'rosterSave','onRosterDelete':'rosterDelete'},{}),
        ('People','usermanager',{'users':'users','availableRoles':'roles','availableSchedules':'scheduleNames'},{'onUserSave':'userSave','onUserDelete':'userDelete'},
         {'allowPasswordChange':False,'allowRoleManagement':False}),
        ('Holidays','holidaymanager',{'holidays':'holidays'},{'onHolidaySave':'holidaySave','onHolidayDelete':'holidayDelete'},{'timezone':'Europe/Brussels'})]):
        n=node(M+'admin.'+kind,name,{'config':dict({'locale':'en-GB','editable':True,'allowCreate':True,'allowDelete':True},**config),
            'data':{key:[] for key in data},'style':{'classes':'Demo/Admin'}})
        n['position']={'tabIndex':i}
        n['propConfig']={'props.data.'+key:prop('view.custom.team.'+source) for key,source in data.items()}
        n['events']={'component':{event:on(event,'\tapplication.records.%s(self.session, event)\n\tself.view.refreshBinding("custom.team")'%handler) for event,handler in events.items()}}
        managers.append(protect(n))
    tabs=node('ia.container.tab','Managers',{'tabs':[m['meta']['name'] for m in managers],'menuType':'modern','style':{'classes':'Demo/Tabs'}},managers,basis='720px')
    help_=label('Help','Schedules say when someone is available, rosters in which order people are called for an alarm, and holidays when a schedule rests. A roster warns about a person without contact details. In a plant these four managers sit on the gateway\'s own users, schedules and rosters; here they work on demo records.','Demo/Muted')
    empty={'schedules':[],'scheduleNames':[],'rosters':[],'users':[],'holidays':[],'roles':[]}
    page('Pages/Team','Shifts and people','Who works when, who is called first, and when the plant rests.',
         [tabs,help_,label('Own',OWN,'Demo/Muted')],custom={'team':empty},
         config={'custom.team':reading('\treturn application.records.team(self.session)')},live_header=False)

def handover(page):
    features={'bold':True,'italic':True,'underline':True,'strike':False,'headings':True,'bulletList':True,'orderedList':True,'link':True,'table':True,'image':False,'checklist':True}
    def editor(name,mode):
        n=node(M+'input.richtexteditor',name,{'config':{'mode':mode,'showToolbar':True,'locale':'en-GB','placeholder':'What does the next shift need to know?',
            'features':features,'charLimit':6000,'maxImageKb':0,'fonts':[]},'data':{'content':'','imageLibrary':[]},'style':{'classes':'Demo/RichText'}},basis='0px',grow=1)
        n['position']['shrink']=1
        n['propConfig']={'props.data.content':prop('view.custom.note.content')};return n
    write=editor('Editor','edit')
    write['events']={'component':{'onSave':on('onSave','\tapplication.records.saveHandover(self.session, event.content)\n\tself.view.refreshBinding("custom.note")')}}
    read=editor('Reader','display')
    # Ticking a step in the displayed note is a change to the note as well.
    read['events']={'component':{'onTaskToggle':on('onTaskToggle','\tapplication.records.saveHandover(self.session, event.content, True)\n\tself.view.refreshBinding("custom.note")')}}
    left=panel('Write','Write the handover','Headings, lists, a table and a checklist. Nothing is stored until you press Save.',[write],basis='520px')
    right=panel('Read','As the next shift reads it','Read-only, except for the checklist: ticking a step saves it.',[read],basis='420px')
    for p in (left,right):p['props']['style'].update({'height':'calc(100vh - 250px)','minHeight':'460px','overflow':'hidden'})
    page('Pages/Handover','Shift handover','The note one shift leaves for the next, with the steps still open.',
         [flex('Workspace',[left,right],'row','Demo/Workspace'),label('Own',OWN,'Demo/Muted')],custom={'note':{'content':''}},
         config={'custom.note':reading('\treturn application.records.handover(self.session)')},live_header=False)

def recipes(page,select):
    # The options are fixed: three products, one line each (application.records.RECIPES).
    options=[('rolled-oats','Rolled oats | Rolling line 01'),('steel-cut-oats','Steel-cut oats | Cutting line 02'),('oat-flour','Oat flour | Milling line 03')]
    choose=select('Recipe',options,'view.custom.selected',width='300px')
    restore=button('Restore','Back to the released version',script='\tapplication.records.restoreRecipe(self.session, self.view.custom.selected)\n\tself.view.custom.result = {"ok": True, "messages": []}\n\tself.view.refreshBinding("custom.recipe")',classes='Demo/QuietButton')
    restore['position']={'basis':'auto','shrink':0};restore['props']['style'].update({'height':'40px','whiteSpace':'nowrap'})
    restore['propConfig']={'props.enabled':prop('view.custom.recipe.changed')}
    released=label('Released','','Demo/Muted');released['propConfig']={'props.text':expr('{view.custom.recipe.released} + if({view.custom.recipe.changed}, " · you are looking at your own version", "")')}
    editor=node(M+'input.codeeditor','Editor',{'config':{'mode':'edit','language':'json','showToolbar':True,'lineNumbers':True,'lineWrapping':False,'tabSize':2,'locale':'en-GB'},
        'data':{'code':''},'style':{'classes':'Demo/Code'}},basis='0px',grow=1)
    editor['position']['shrink']=1
    editor['propConfig']={'props.data.code':prop('view.custom.recipe.code')}
    editor['events']={'component':{'onSave':on('onSave','\tself.view.custom.result = application.records.saveRecipe(self.session, self.view.custom.selected, event.code)\n\tif self.view.custom.result["ok"]:\n\t\tself.view.refreshBinding("custom.recipe")')}}
    left=panel('Recipe','Recipe parameters','Edit the values and press Save. The editor marks JSON it cannot read while you type.',[editor],basis='560px')
    left['props']['style'].update({'height':'calc(100vh - 300px)','minHeight':'480px','overflow':'hidden'})
    verdict=label('Verdict','','Demo/Verdict')
    verdict['propConfig']={'props.text':{'binding':{'type':'property','config':{'path':'view.custom.result'},'transforms':[{'type':'script','code':'\tmessages = list((value or {}).get("messages") or [])\n\treturn u"\\n".join(messages) if messages else u"Nothing saved yet."'}]}},
        'props.style.color':expr('if({view.custom.result.ok}, "#23282d", "#b23b34")')}
    rules=label('Rules','Product and line stay as released.\nKiln temperature 95 to 110 °C, residence 30 to 70 min.\nSteaming temperature 55 to 86 °C, the line\'s alarm limits.\nSteam pressure 1.0 to 3.5 bar.\nMoisture target 10.5 to 13.0 %, the hold limits.\nThroughput 300 to 2,100 kg/h.','Demo/Verdict')
    right=flex('Checks',[panel('Result','Result of the last save','The gateway checks a recipe before it stores it; the browser is not trusted with that.',[verdict],grow=0),
                         panel('Limits','What the gateway checks','',[rules],grow=0)],basis='340px',grow=1)
    right['props']['style']={'gap':'18px','overflow':'visible'}
    page('Pages/Recipes','Recipes','Setpoints per product, kept as one JSON document.',
         [flex('RecipeFilters',[choose,restore,released],'row','Demo/Filters'),flex('Workspace',[left,right],'row','Demo/Workspace'),label('Own',OWN,'Demo/Muted')],
         custom={'selected':'rolled-oats','recipe':{'id':'','code':'','changed':False,'released':''},'result':{'ok':True,'messages':[]}},
         config={'custom.recipe':{'binding':{'type':'property','config':{'path':'view.custom.selected'},'transforms':[{'type':'script','code':'\treturn application.records.recipe(self.session, value)'}]},'persistent':True},
                 'custom.selected':{'persistent':True,'onChange':{'enabled':None,'script':'\tself.custom.result = {"ok": True, "messages": []}'}}},live_header=False)

def genealogy():
    """The batch popup's section: from the trucks that brought the oats to the pallets."""
    tree=node(M+'display.branching','Tree',{'config':{'locale':'en-GB','orientation':'horizontal','showArrows':True,'minXOffset':92,'yOffset':78,'curveSize':10,'lineWidth':2,'nodeSize':26,'nodeBorderWidth':2,'backgroundColor':'#f6f7f8'},
        'data':{'nodes':[],'edgeLabels':[]},'state':{'selectedNode':-1},'style':{'classes':'Demo/Genealogy'}},basis='230px')
    tree['propConfig']={'props.data.nodes':prop('view.custom.genealogy.nodes'),'props.data.edgeLabels':prop('view.custom.genealogy.edges')}
    tree['events']={'component':{'onNodeClick':on('onNodeClick','\tapplication.demo.openGenealogyNode(self.view.params.reference, event.id)')}}
    caption=label('GenealogyHint','','Demo/Muted');caption['propConfig']={'props.text':prop('view.custom.genealogy.message')}
    section=flex('Genealogy',[label('GenealogyTitle','Genealogy','Demo/SectionTitle'),caption,tree],classes='Demo/GenealogySection')
    binding={'binding':{'type':'property','config':{'path':'view.params.reference'},'transforms':[{'type':'script','code':'\treturn application.demo.batchGenealogy(value)'}]},'persistent':True}
    return section,{'nodes':[],'edges':[],'message':''},binding

def keypad(name,decimal):
    """A numeric keypad for a text field of the batch output form, shown in touch panel mode.
    Field and keypad share view.custom.typed.<name>: Enter on the keypad writes what was typed there."""
    n=node(M+'input.keyboard',name+'Keys',{'config':{'layout':'numpad','mode':'popover','enabled':True,'decimals':1 if decimal else 0,'allowNegative':False,'enforceRange':True,
        'min':0,'max':100000 if decimal else 10000,'units':'kg' if decimal else 'bags','showValue':True,'placeholder':'Tap to enter' ,'liveUpdate':False,'locale':'en-GB'},
        'value':{'value':None if decimal else 0,'text':''},'style':{'classes':'Demo/Keypad'}},basis='42px')
    n['events']={'component':{'onCommit':on('onCommit','\tself.view.custom.typed.%s = ("%%.1f" %% float(event.value)).rstrip("0").rstrip(".") if event.isValid else ""'%name.lower())}}
    n['propConfig']={'position.display':prop('session.custom.touch')}
    return n

# Trend pens need an identity colour each; colour still never means abnormal here, so the
# palette stays clear of the alarm red and warning amber. Three greys were hard to tell
# apart (the lightest is 2:1 on white); this set passes the colour-blind checks on every pair.
LINE_COLOURS=[('Rolling line 01','#2a64a8'),('Cutting line 02','#1ba58a'),('Milling line 03','#9a6fd6')]
THEME_LINE_COLOURS={'hello-kitty':['#ac2454','#246b80','#857038']}
SAVERS=[('pipes','Pipes, one per line'),('aurora','Aurora, one curtain per line'),('halo','Halo, rings around a clock'),('clock','Clock'),('lava','Lava lamp'),('synthwave','Synthwave'),('ducks','Rubber ducks'),('shuffle','A different one every few minutes')]
DELAYS=[(600,'After 10 minutes'),(300,'After 5 minutes'),(60,'After 1 minute, to show it'),(0,'Never')]
def settings(select):
    """Panels for the settings page: line colours, touch panel mode, screensaver and the reset."""
    pickers=[]
    for i,(name,default) in enumerate(LINE_COLOURS):
        picker=node(M+'input.colorpicker','Line%d'%(i+1),{'config':{'mode':'popover','enabled':True,'format':'hex','showAlpha':False,'showInput':True,'showSwatches':True,'showRecent':True,'showEyedropper':True,'popoverScrim':False,'locale':'en-GB'},
            'value':{'color':default},'data':{'swatches':[c for _,c in LINE_COLOURS]+['#39444f','#77889a','#aeb8c0','#3f5a73','#2d6a35','#77689a','#8d2149']},'style':{'classes':'Demo/Colour'}},basis='40px')
        picker['propConfig']={'props.value.color':line_colour(i,{'standard':default}|{t:c[i] for t,c in THEME_LINE_COLOURS.items()})}
        picker['events']={'component':{'onChange':on('onChange','\tself.session.custom.lineColours[%d] = event.hex'%i)}}
        pickers.append(flex('Line%dColour'%(i+1),[label('Line%dName'%(i+1),name,'Demo/Muted'),picker],classes='Demo/ColourField',basis='220px'))
    back=button('ThemeColours','Use the theme\'s colours',script='\tself.session.custom.lineColours = ["", "", ""]',classes='Demo/QuietButton');back['position']={'basis':'auto','shrink':0}
    back['props']['style'].update({'height':'40px','alignSelf':'flex-end'})
    back['propConfig']={'props.enabled':expr('len({session.custom.lineColours[0]}) + len({session.custom.lineColours[1]}) + len({session.custom.lineColours[2]}) > 0')}
    accent=panel('LineColours','Line colours','The colour of each production line in the charts and on the planning timeline, for this session.',[flex('ColourRow',pickers+[back],'row','Demo/Filters')],grow=0)
    touch=node('ia.input.toggle-switch','Touch',{'selected':False,'label':{'text':'Touch panel mode','position':'right'}},basis='auto')
    touch['propConfig']={'props.selected':prop('session.custom.touch',True)}
    panel_touch=panel('TouchPanel','Touch panel','On a panel without a keyboard, Batch output asks for its numbers with the Mustry on-screen keypad. The operating system\'s keyboard stays away.',[touch],grow=0)
    saver=select('Saver',SAVERS,'session.custom.screensaver.mode',width='300px');delay=select('Delay',DELAYS,'session.custom.screensaver.timeout',width='240px')
    panel_saver=panel('SaverPanel','Screensaver','The Mustry Idle Guard covers an untouched screen and leaves at the first touch or mouse move. Pipes, aurora and halo follow the state and rate of the three lines.',[flex('SaverRow',[saver,delay],'row','Demo/Filters')],grow=0)
    reset=button('Reset','Reset my changes',script='\tapplication.records.reset(self.session)',classes='Demo/QuietButton');reset['position']={'basis':'auto','shrink':0};reset['props']['style']['alignSelf']='flex-start'
    panel_reset=panel('ResetPanel','Your changes','The maintenance calendar, shifts and people, the handover note and the recipes keep what you save for you alone. Reset returns them to how the demo starts.',[reset],grow=0)
    return [accent,panel_touch,panel_saver,panel_reset]

def idle_guard():
    """The screensaver, in the header dock so that it is on every page. One pipe, curtain or ring per
    production line and one for the utilities: the component starts from four lines."""
    lines=[{'label':name,'state':'running','flow':0.5,'color':''} for name in ('Rolling line 01','Cutting line 02','Milling line 03','Steam and air')]
    n=node(M+'screensaver.idleguard','IdleGuard',{'config':{'enabled':True,'timeoutSec':600,'mode':'pipes','wakeOnMove':True,'locale':'en-GB',
        # A plant dims an idle screen to a clock at night; the demo shows its mode at any hour.
        'burnIn':{'drift':True,'night':{'enabled':False,'from':'22:00','to':'06:00','mode':'clock','level':0.4}},
        # Only the plant's own alarms reach a guard: every session has one, signed in or not.
        'alarm':{'wakePriority':'High','pinPriority':'Medium','includeAcked':True,'sources':['*OatMill*'],'staleAfterSec':8},
        'modes':{'legend':True,'clock':{'title':'Oatmakers','showSeconds':False},'shuffle':{'modes':['pipes','aurora','halo','lava','synthwave'],'minutes':3}}},'data':{'lines':lines}},basis='0px')
    config={'props.config.enabled':expr('try({session.custom.screensaver.timeout}, 600) > 0'),
            'props.config.timeoutSec':expr('max(try({session.custom.screensaver.timeout}, 600), 30)'),
            'props.config.mode':expr('try({session.custom.screensaver.mode}, "pipes")')}
    for i,nominal in enumerate((1920,1500,1260)):
        tag='[default]OatmakersDemo/Line%d/'%(i+1)
        config['props.data.lines[%d].state'%i]=expr('case(try({%sState}, ""), "Running", "running", "Stopped", "fault", "Recovering", "warning", "Quality hold", "warning", "Changeover", "idle", "off")'%tag)
        config['props.data.lines[%d].flow'%i]=expr('try({%sThroughput}, 0) / %d'%(tag,nominal))
    config['props.data.lines[3].state']=expr('if(try({[default]OatMill/Utilities/Area/Running}, false), "running", "off")')
    # Steam flow against the boiler's 5 t/h.
    config['props.data.lines[3].flow']=expr('try({[default]OatMill/Utilities/FI901/PV}, 0) / 5')
    n['propConfig']=config;return n

ROUTES=[('/maintenance','Maintenance calendar','Pages/Maintenance'),('/team','Shifts and people','Pages/Team'),('/handover','Shift handover','Pages/Handover'),('/recipes','Recipes','Pages/Recipes')]
def build_mustry_pages(page,select):
    maintenance(page);team(page);handover(page);recipes(page,select)
    return ROUTES

MUSTRY_CSS='''
/* Toasts (system.mustry.toast) start under the header dock. */
:root { --mustry-toast-top:52px; }
.psc-Demo\\/QuietButton:disabled { color:#8b9198; background:#f1f3f4; cursor:default; }
/* Mustry UI components take the demo's colours through their own variables. */
.psc-Demo\\/Calendar { --cal-accent:var(--demo-accent); --cal-accent-text:#fff; --cal-text:var(--demo-ink); --cal-muted:var(--demo-muted); --cal-border:var(--demo-line); --cal-bg:#fff; --cal-weekend-bg:#f6f7f8; border:1px solid var(--demo-line); border-radius:6px; background:#fff; }
.psc-Demo\\/Admin { --adm-accent:var(--demo-accent); --adm-text:var(--demo-ink); --adm-muted:var(--demo-muted); --adm-border:var(--demo-line); --adm-bg:#fff; --adm-panel-bg:var(--demo-surface); --adm-danger:var(--demo-alarm); }
.psc-Demo\\/Tabs { border:1px solid var(--demo-line); border-radius:6px; background:#fff; overflow:hidden; }
.psc-Demo\\/RichText { --rte-accent:var(--demo-accent); --rte-accent-text:#fff; --rte-text:var(--demo-ink); --rte-muted:var(--demo-muted); --rte-border:var(--demo-line); --rte-bg:#fff; --rte-toolbar-bg:#eceff1; min-height:0; }
.psc-Demo\\/Code { --code-accent:var(--demo-accent); --code-text:var(--demo-ink); --code-muted:var(--demo-muted); --code-border:var(--demo-line); --code-bg:#fff; --code-toolbar-bg:#eceff1; --code-gutter-bg:#f6f7f8; --code-error:var(--demo-alarm); min-height:0; }
.psc-Demo\\/Genealogy { --brn-accent:var(--demo-accent); --brn-text:var(--demo-ink); --brn-muted:var(--demo-muted); --brn-line:#9aa3ab; --brn-node-bg:var(--demo-surface); }
.psc-Demo\\/GenealogySection { gap:6px; overflow:visible; }
.psc-Demo\\/Keypad { --kbd-accent:var(--demo-accent); --kbd-accent-text:#fff; --kbd-text:var(--demo-ink); --kbd-border:var(--demo-line); --kbd-bg:#fff; overflow:visible !important; }
.psc-Demo\\/Colour { --cp-accent:var(--demo-accent); --cp-text:var(--demo-ink); --cp-border:var(--demo-line); --cp-bg:#fff; overflow:visible !important; }
.psc-Demo\\/ColourField { gap:4px; overflow:visible !important; }
.psc-Demo\\/Verdict { font-size:13px; line-height:1.6; white-space:pre-line; }
.psc-Demo\\/AlarmTable { background:#fff; border:1px solid var(--demo-line); border-radius:4px; }
/* Ignition's mid-grey toolbar and pager bars outweighed the alarms between them. */
.psc-Demo\\/AlarmTable .ia_alarmTableComponent__toolbar,.psc-Demo\\/AlarmTable .ia_pager,.psc-Demo\\/AlarmTable .ia_alarmTableComponent__foot { background:var(--demo-surface) !important; }
.psc-Demo\\/AlarmTable .ia_alarmTableComponent__toolbar { border-bottom:1px solid var(--demo-line); }
.psc-Demo\\/AlarmTable .ia_alarmTableComponent__toolbar__filter__preFilterContainer,.psc-Demo\\/AlarmTable .ia_table,.psc-Demo\\/AlarmTable .ia_table__headContainer,.psc-Demo\\/AlarmTable .ia_table__body,.psc-Demo\\/AlarmTable .ia_table__footContainer { background:#fff !important; }
.psc-Demo\\/AlarmTable .ia_table__headContainer { border-bottom:1px solid var(--demo-line); }
.psc-Demo\\/AlarmTable .ia_pager { border-top:1px solid var(--demo-line); }
.psc-Hmi\\/AlarmBell { background:transparent; border:1px solid transparent; border-radius:4px; color:#6d757c; font-size:12px; padding:2px 10px; height:28px; margin-right:14px; }
.psc-Hmi\\/AlarmBell > div { gap:6px; }
.psc-Hmi\\/AlarmBellActive { color:#b23b34; border-color:#e3b9b5; background:#fbeceb; font-weight:700; }
'''
