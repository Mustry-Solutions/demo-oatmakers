"""Build the oat mill SCADA: a plant overview and drill-down process area screens."""
import json,re,shutil
from view_primitives import *
from build_tags import build_tags

W,H=1740,910
INK='#565957'
STEAM='#c9a54e'
AIR='#8f9599'
WATER='#93bcd1'
GAS='#b3a4c9'
ON='#a7dfa5'
OFF='#b3b3b3'
# Embedded SCADA templates; the area screens are pages and their drawings page content.
HMI='Templates/Hmi/'
# Everything for one UDT lives together: its screen templates and its faceplate.
INSTRUMENT=HMI+'AnalogInput/Instrument'
TREND=HMI+'AnalogInput/Trend'
SILO=HMI+'Silo/Silo'
AREA_STATE=HMI+'ProcessArea/AreaState'
TILE=HMI+'ProcessArea/Tile'
def device_view(kind):return HMI+('Motor/' if kind in DRIVES else 'Valve/')+DEVICES[kind][0]
def faceplate_view(udt):return HMI+udt+'/Faceplate'
SCREENS='Pages/Scada/'
DRAWINGS='Pages/Scada/Drawings/'
TAG_ROOT='[default]OatMill'
# Tag instances per area, filled while the drawings are built.
AREA_TAGS={}
MEASURES={'FI':'Flow','FQ':'Totalised flow','II':'Motor current','JI':'Power','LI':'Level','MI':'Moisture','PDI':'Differential pressure',
          'PI':'Pressure','QI':'Quality','SI':'Speed','TI':'Temperature','WI':'Weighed flow','ZI':'Gap'}
DRIVES={'motor':'Motor','fan':'Fan','rotary':'Rotary valve','pump':'Pump'}

# Process order drives the previous/next buttons and the menu.
AREAS=[
 ('intake','/scada/intake','Intake & raw oat silos','Receiving','Truck intake, pre-cleaning and four raw oat silos.'),
 ('cleaning','/scada/cleaning','Cleaning','Receiving','Sieving, aspiration, destoning, length grading and optical sorting.'),
 ('dehulling','/scada/dehulling','Dehulling','Groat processing','Impact hulling, hull aspiration and groat separation.'),
 ('kiln','/scada/kiln','Kilning & stabilisation','Groat processing','Steam and heat inactivate the lipase enzyme, then the groats are cooled and graded.'),
 ('flaking','/scada/flaking','Line 01 · Steaming & flaking','Production lines','Rolled oats: steaming, flaking rolls, drying and cooling.'),
 ('cutting','/scada/cutting','Line 02 · Groat cutting','Production lines','Steel-cut oats: conditioning, granulators and size grading.'),
 ('milling','/scada/milling','Line 03 · Oat flour milling','Production lines','Oat flour and bran: heat treatment, hammer mill and plansifter.'),
 ('packing','/scada/packing','Packing & palletising','Finished goods','Retail packs and 25 kg sacks, checkweighing, metal detection and palletising.'),
 ('utilities','/scada/utilities','Steam & compressed air','Utilities','Boiler house, steam distribution and compressed air.'),
]
ROUTE={k:r for k,r,*_ in AREAS}
SILO_TONNES={'Raw oats':450,'Rolled oats':60,'Steel-cut oats':40,'Oat flour':50}
TITLE={k:t for k,_,t,*_ in AREAS}

def svg(body,w,h):return '<svg viewBox="0 0 %s %s">%s</svg>'%(w,h,body)
# Graphics are Perspective drawings (ia.shapes.svg). Static outlines are written as
# SVG markup and converted to drawing elements; application.demo.scadaElements does
# the same at runtime for the size-dependent equipment templates.
SVG_TAG=re.compile(r'<(/?)(\w+)([^>]*?)(/?)>')
SVG_ATTR=re.compile(r'([\w:-]+)="([^"]*)"')
SVG_STYLE={'fill':('fill','paint'),'fill-opacity':('fill','opacity'),'stroke':('stroke','paint'),'stroke-width':('stroke','width'),
           'stroke-dasharray':('stroke','dasharray'),'stroke-linejoin':('stroke','linejoin'),'stroke-linecap':('stroke','linecap')}
def svg_elements(markup):
    root=[];stack=[root]
    for closing,name,attrs,self_closing in SVG_TAG.findall(markup):
        if name=='svg':continue
        if closing:stack.pop();continue
        assert name!='text','drawings carry no text; use a Label'
        el={'type':'group' if name=='g' else name,'name':'%s%d'%(name,len(stack[-1]))}
        for key,value in SVG_ATTR.findall(attrs):
            if key in SVG_STYLE:section,prop=SVG_STYLE[key];el.setdefault(section,{})[prop]=value
            elif not key.startswith('font') and key not in ('text-anchor','paint-order','xmlns','viewBox'):el[key]=value
        stack[-1].append(el)
        if name=='g' and not self_closing:el['elements']=[];stack.append(el['elements'])
    return root
def drawing(name,elements,width,height,preserve='none'):
    return node('ia.shapes.svg',name,{'viewBox':'0 0 %s %s'%(width,height),'preserveAspectRatio':preserve,'elements':elements,'style':{'pointerEvents':'none','overflow':'visible'}})
def text_label(name,text,x,y,w,h,size=12,weight=400,colour='#555',align='center',classes='Hmi/Shape'):
    """A label laid over a drawing: text never lives inside the drawing itself."""
    return at(node('ia.display.label',name,{'text':text,'style':{'classes':classes,'fontSize':'%spx'%size,'fontWeight':weight,'color':colour,'alignItems':ALIGN_X[align]}}),x,y,w,h)
ALIGN_X={'start':'flex-start','center':'center','end':'flex-end'}
def at(n,x,y,w,h):
    n['position']={'x':x,'y':y,'width':w,'height':h};return n
def bind(path):return {'binding':{'type':'property','config':{'path':path}}}
def script_expr(expression,code):return {'binding':{'type':'expr','config':{'expression':expression},'transforms':[{'type':'script','code':code}]}}
def expr(expression):return {'binding':{'type':'expr','config':{'expression':expression}}}
def tag_member(member,code=None):
    """Indirect tag binding to a member of the instance in view.params.tagPath."""
    b={'binding':{'type':'tag','config':{'mode':'indirect','tagPath':'{path}/'+member,'references':{'path':'{view.params.tagPath}'},'fallbackDelay':2.5}}}
    if code:b['binding']['transforms']=[{'type':'script','code':code}]
    return b
def tag_write(member):
    b=tag_member(member);b['binding']['config']['bidirectional']=True;return b
TAG_NAME='substring({view.params.tagPath}, lastIndexOf({view.params.tagPath}, "/") + 1)'
def faceplate(udt):
    return '\tapplication.demo.openFaceplate("%s", self.view.params.tagPath)'%udt
def tag_binding(path,code=None):
    b={'binding':{'type':'tag','config':{'mode':'direct','tagPath':path,'fallbackDelay':2.5}}}
    if code:b['binding']['transforms']=[{'type':'script','code':code}]
    return b
# Every name, caption and annotation is a Label component; session.custom.showLabels
# switches them all on or off.
SHOW_LABELS='{session.custom.showLabels}'
# Perspective labels are column flexboxes: alignItems sets the horizontal alignment.
ALIGN={'start':'flex-start','middle':'center','end':'flex-end'}
def text_node(name,x,y,text,size=12,weight=400,anchor='middle',fill='#555',toggle=True,width=300):
    left={'start':x,'middle':x-width/2,'end':x-width}[anchor];line=round(size*1.3)
    n=node('ia.display.label',name,{'text':text,'style':{'classes':'Hmi/Text','fontSize':'%spx'%size,'fontWeight':weight,'color':fill,'alignItems':ALIGN[anchor],'lineHeight':'%spx'%line}})
    if toggle:n['propConfig']={'meta.visible':expr(SHOW_LABELS)}
    return at(n,left,round(y-size),width,line)
def click(script):return {'dom':{'onClick':{'type':'script','scope':'G','config':{'script':script}}}}
def clickable(children,script,cursor='pointer',mode='percent'):
    root=node('ia.container.coord','root',{'mode':mode,'style':{'cursor':cursor}},children);root['events']=click(script);return root
def full(n):
    n['position']={'x':0,'y':0,'width':1,'height':1};return n

# Valves and pumps share the separator's flow axis (y=48 in an 88 high box).
# Compact symbols (motors, fans, rotary valves) are centred on (20,30) with
# their tag to the right, so they sit on a pipe in either direction.
def symbol(kind,active,w=78,h=88):
    fill=ON if active else OFF
    body=''
    if kind in ('block','control','pump'):
        cx,cy=w/2.0,48.0
        if kind=='pump':
            body+='<circle cx="%s" cy="%s" r="21" fill="#c0dfb8" stroke="#555" stroke-width="2"/>'%(cx,cy) if active else '<circle cx="%s" cy="%s" r="21" fill="%s" stroke="#555" stroke-width="2"/>'%(cx,cy,OFF)
            for r in (0,90,180,270):
                body+='<path d="M%s %s q-22 -20 -9 -19 q15 -3 13 14 Z" transform="rotate(%d %s %s)" fill="%s"/>'%(cx,cy,r,cx,cy,'#548455' if active else '#7c7f7d')
            body+='<circle cx="%s" cy="%s" r="5" fill="#555"/>'%(cx,cy)
        else:
            body+='<path d="M%s %s L%s %s V%s L%s %s Z" fill="%s" stroke="#555" stroke-width="1.6"/>'%(cx-15,cy-8,cx+15,cy+8,cy-8,cx-15,cy+8,fill)
            body+='<path d="M%s %s V%s" stroke="#555" stroke-width="1.4"/>'%(cx,cy-22,cy)
            if kind=='control':
                body+='<path d="M%s %s a14 12 0 0 1 28 0 Z" fill="%s" stroke="#555" stroke-width="1.4"/>'%(cx-14,cy-22,fill)
            else:
                body+='<rect x="%s" y="%s" width="20" height="12" fill="%s" stroke="#555" stroke-width="1.4"/><path d="M%s %s h20 M%s %s v12" stroke="#555"/>'%(cx-10,cy-34,fill,cx-10,cy-28,cx,cy-34)
    else:
        cx,cy=20,30
        if kind=='motor':
            body+='<circle cx="%s" cy="%s" r="15" fill="%s" stroke="#555" stroke-width="1.6"/>'%(cx,cy,fill)
        elif kind=='fan':
            body+='<circle cx="%s" cy="%s" r="17" fill="%s" stroke="#555" stroke-width="1.6"/>'%(cx,cy,fill)
            for r in (0,120,240):
                body+='<path d="M%s %s q-3 -12 7 -13 q4 6 -7 13 Z" transform="rotate(%d %s %s)" fill="#555"/>'%(cx,cy,r,cx,cy)
        else:
            body+='<circle cx="%s" cy="%s" r="14" fill="%s" stroke="#555" stroke-width="1.6"/><path d="M%s %s h28 M%s %s v28 M%s %s l20 20 M%s %s l-20 20" stroke="#555" stroke-width="1"/>'%(cx,cy,fill,cx-14,cy,cx,cy-14,cx-10,cy-10,cx+10,cy-10)
    return '<g fill="#555">'+body+'</g>'

# Device templates: kind -> (view, width, height, letter label (text, x, y, size) or None).
DEVICES={'motor':('Motor',110,60,('M',5,22,13)),'fan':('Fan',110,60,None),'rotary':('RotaryValve',110,60,None),
         'pump':('Pump',78,88,('M',63,5,12)),'control':('ControlValve',78,88,('A',58,13,12)),'block':('ShutoffValve',78,88,None)}

def state_bindings(on,off,path='props.elements'):
    """Bind every paint that differs between the running and stopped symbol to view.params.running."""
    config={}
    for i,(a,b) in enumerate(zip(on,off)):
        assert a['type']==b['type'],(a,b)
        here='%s[%d]'%(path,i)
        for section in ('fill','stroke'):
            if a.get(section,{}).get('paint')!=b.get(section,{}).get('paint'):
                config[here+'.'+section+'.paint']=expr('if({view.params.running}, "%s", "%s")'%(a[section]['paint'],b[section]['paint']))
        config.update(state_bindings(a.get('elements',[]),b.get('elements',[]),here+'.elements'))
    return config

def components():
    # Every live template takes the full path of its UDT instance in view.params.tagPath
    # and reads value, unit, decimals and state from that instance's members.
    # Instrument (OatMill/AnalogInput): kind bubble, value pill stretching with the value.
    value_text=('numberFormat({view.custom.pv}, "#,##0" + if({view.custom.decimals} > 0, "." + substring("000000", 0, {view.custom.decimals}), ""))'
                ' + if(len({view.custom.unit}) > 0, " " + {view.custom.unit}, "")')
    # Drawn as large as the 130 x 51 slot allows: the area screens fill their canvas edge to
    # edge, so they are always shown scaled down to fit a laptop.
    pill='max(66, min(104, len({view.custom.text}) * 7.4 + 16))'
    shape=at(drawing('Shape',svg_elements('<circle cx="11" cy="32" r="11" fill="#e6e6e6" stroke="#7d817f" stroke-width="1"/><rect x="26" y="20" width="66" height="24" rx="12" fill="#f7f7f7"/>'),130,51),0,0,130,51)
    shape['propConfig']={'props.elements[1].width':expr(pill),'props.elements[1].fill.paint':expr('if({view.custom.alarm}, "#f2b8b3", {view.params.colour})')}
    kind=text_label('Kind','',0,21,22,22,9,700,colour='#565957');kind['propConfig']={'props.text':bind('view.custom.kind')}
    value=text_label('Value','',26,20,66,24,14,600,colour='#3f4447');value['propConfig']={'props.text':bind('view.custom.text'),'position.width':expr(pill)}
    tag=at(node('ia.display.label','Tag',{'text':'','style':{'classes':'Hmi/InstrumentTag'}}),0,0,130,15)
    tag['propConfig']={'props.text':expr(TAG_NAME),'meta.visible':expr(SHOW_LABELS)}
    members={'pv':'PV','unit':'Unit','decimals':'Decimals','kind':'Kind','alarm':'Alarm'}
    config={'custom.'+k:dict(tag_member(m),persistent=True) for k,m in members.items()}
    config['custom.text']=dict(expr(value_text),persistent=True)
    view(INSTRUMENT,clickable([shape,kind,value,tag],faceplate('AnalogInput'),mode='fixed'),params={'tagPath':'[default]OatMill/Intake/WT101','colour':'#f7f7f7'},
         custom={'pv':0,'unit':'','decimals':1,'kind':'','alarm':False,'text':''},config=config,height=51,width=130)
    # Area state badge (OatMill/ProcessArea).
    colour='case({view.custom.state}, "Stopped", "#f2b8b3", "Quality hold", "#f6dca6", "Recovering", "#c9d9ea", "#f7f7f7")'
    shape=at(drawing('Shape',svg_elements('<circle cx="11" cy="32" r="11" fill="#e6e6e6" stroke="#7d817f" stroke-width="1"/><rect x="26" y="20" width="96" height="24" rx="12" fill="#f7f7f7"/>'),130,51),0,0,130,51)
    shape['propConfig']={'props.elements[1].fill.paint':expr(colour)}
    # Same size as the instruments beside it.
    state=text_label('Value','',26,20,96,24,14,600,colour='#3f4447');state['propConfig']={'props.text':bind('view.custom.state')}
    caption=at(node('ia.display.label','Caption',{'text':'','style':{'classes':'Hmi/InstrumentTag'}}),0,0,130,15);caption['propConfig']={'props.text':bind('view.params.caption'),'meta.visible':expr(SHOW_LABELS)}
    view(AREA_STATE,node('ia.container.coord','root',{'mode':'fixed'},[shape,text_label('Kind','ST',0,21,22,22,9,700,colour='#565957'),state,caption]),
         params={'tagPath':'[default]OatMill/Flaking/Area','caption':'LINE 01'},custom={'state':''},config={'custom.state':dict(tag_member('State'),persistent=True)},height=51,width=130)
    # Devices: one drawing template per kind; paints follow the Running (motor) or Open (valve) member.
    for kind,(name,w,h,letter) in DEVICES.items():
        on,off=svg_elements(symbol(kind,True,w,h)),svg_elements(symbol(kind,False,w,h))
        shape=at(drawing('Shape',on,w,h),0,0,w,h)
        shape['propConfig']={k:expr(v['binding']['config']['expression'].replace('{view.params.running}','{view.custom.running}')) for k,v in state_bindings(on,off).items()}
        children=[shape]
        if letter:
            text,x,y,size=letter
            children.append(text_label('Letter',text,x,y,30 if w==110 else 15,size+4,size,700 if w==110 else 400,'#555','center' if w==110 else 'start'))
        compact=w==110
        tag=at(node('ia.display.label','Tag',{'text':'','style':{'classes':'Hmi/Tag','alignItems':'flex-start' if compact else 'center'}}),42 if compact else 0,22 if compact else h-17,w-42 if compact else w,15)
        tag['propConfig']={'props.text':expr(TAG_NAME),'meta.visible':expr(SHOW_LABELS)}
        # Manual or Off overrides the process: shown as a small mode flag.
        mode=text_label('Mode','',(2 if compact else w-30),(2 if compact else 2),28,12,8,700,'#ffffff')
        mode['props']['style'].update({'backgroundColor':'#6b4a0c','borderRadius':'2px'})
        mode['propConfig']={'props.text':expr('if({view.custom.mode} = "Off", "OFF", "MAN")'),'meta.visible':expr('{view.custom.mode} != "Auto" && len({view.custom.mode}) > 0')}
        children+=[tag,mode]
        udt='Motor' if kind in DRIVES else 'Valve'
        view(device_view(kind),clickable(children,faceplate(udt),mode='fixed'),params={'tagPath':'[default]OatMill/Intake/M-CV101'},custom={'running':False,'mode':'Auto'},
             config={'custom.running':dict(tag_member('Running' if udt=='Motor' else 'Open'),persistent=True),'custom.mode':dict(tag_member('Mode'),persistent=True)},height=h,width=w)
    # Streams: an arrow box whose width follows view.params.width; connected streams navigate.
    width='{view.params.width}'
    shape=at(drawing('Shape',svg_elements('<path d="M0 0 H156 a14 14 0 0 1 0 28 H0 Z" fill="#3f5a73"/><circle cx="156" cy="14" r="9" fill="#cdd0cd"/><path d="M153 8 l7 6 -7 6 Z" fill="#60645f"/>'),170,28),0,0,170,28)
    shape['propConfig']={'position.width':expr(width),'props.viewBox':expr('"0 0 " + %s + " 28"'%width),
        'props.elements[0].d':expr('"M0 0 H" + (%s - 14) + " a14 14 0 0 1 0 28 H0 Z"'%width),
        'props.elements[0].fill.paint':expr('if(len({view.params.target}) > 0, "#3f5a73", "#595c5a")'),
        'props.elements[1].cx':expr('%s - 14'%width),'props.elements[2].d':expr('"M" + (%s - 17) + " 8 l7 6 -7 6 Z"'%width)}
    text=text_label('Text','',0,0,145,28,10.5,colour='#ffffff');text['propConfig']={'props.text':bind('view.params.text'),'position.width':expr('%s - 25'%width)}
    root=clickable([shape,text],'\tif self.view.params.target:\n\t\tsystem.perspective.navigate(self.view.params.target)',mode='fixed')
    root['propConfig']={'props.style.cursor':expr('if(len({view.params.target}) > 0, "pointer", "default")')}
    view(HMI+'Stream',root,params={'text':'','target':'','width':170},height=28,width=170)
    # Trend: the last ten minutes of the instance's measured value.
    trend=full(drawing('Plot',[],280,70))
    trend['propConfig']={'props.elements':{'binding':{'type':'expr-struct','config':{'waitOnAll':True,'struct':{'tick':'now(2000)','path':'{view.params.tagPath}','colour':'{view.params.colour}','sp':'{view.params.sp}'}},'transforms':[{'type':'script','code':'\treturn application.demo.scadaTrendElements(value["path"], value["colour"], value["sp"])'}]}}}
    view(TREND,node('ia.container.coord','root',{'mode':'percent'},[trend]),params={'tagPath':'[default]OatMill/Intake/WT101','colour':'#626b75','sp':0},height=70,width=280)
    # Silo (OatMill/Silo): outline, product level and a level pill, drawn in 110 x 330 units and scaled to the instance.
    outline='M3 6 Q55 -4 107 6 V240 L64 326 H46 L3 240 Z'
    silo=full(drawing('Shape',svg_elements('<path d="%s" fill="#e9e9e7"/><path d="M3 320 H107" fill="#d8cda8"/><path d="%s" fill="none" stroke="#666a68" stroke-width="2"/><rect x="22" y="104" width="66" height="22" rx="11" fill="#f7f7f7" stroke="#a9adab"/>'%(outline,outline)),110,330))
    silo['propConfig']={'props.elements[1].d':{'binding':{'type':'property','config':{'path':'view.custom.level'},'transforms':[{'type':'script','code':'\treturn application.demo.scadaSiloLevel(value)'}]}},
                        'props.elements[3].fill.paint':expr('if({view.custom.alarm}, "#f2b8b3", "#f7f7f7")')}
    level=at(node('ia.display.label','Level',{'text':'','style':{'classes':'Hmi/Shape','fontSize':'13px','fontWeight':700,'color':'#333399','alignItems':'center'}}),0.2,0.315,0.6,0.067)
    level['propConfig']={'props.text':expr('numberFormat({view.custom.level}, "0") + " %"')}
    product=at(node('ia.display.label','Product',{'text':'','style':{'classes':'Hmi/Shape','fontSize':'10.5px','color':'#565957','alignItems':'center'}}),0,0.41,1,0.045)
    product['propConfig']={'props.text':bind('view.custom.product')}
    tag=at(node('ia.display.label','Tag',{'text':'','style':{'classes':'Hmi/Text Hmi/Tag','alignItems':'flex-start'}}),0.555,-0.06,1,0.05)
    tag['propConfig']={'props.text':expr(TAG_NAME),'meta.visible':expr(SHOW_LABELS),
        'position.y':expr('-21 / {view.params.height}'),'position.height':expr('16 / {view.params.height}')}
    root=clickable([silo,level,product,tag],faceplate('Silo'));root['props']['style']['overflow']='visible'
    view(SILO,root,params={'tagPath':'[default]OatMill/Intake/SI101','height':330},custom={'level':0,'product':'','alarm':False},
         config={'custom.level':dict(tag_member('Level'),persistent=True),'custom.product':dict(tag_member('Product'),persistent=True),'custom.alarm':dict(tag_member('Alarm'),persistent=True)},height=330,width=110)
    # Tile: frame and state pill drawing, live texts as labels; tagPath is the area's ProcessArea instance.
    shape=at(drawing('Shape',svg_elements('<rect x="1" y="1" width="228" height="168" rx="4" fill="#f4f4f3" stroke="#9a9e9c" stroke-width="1.5"/><rect x="14" y="38" width="80" height="18" rx="3" fill="#dfe3e6"/>'),230,170),0,0,230,170)
    shape['propConfig']={'props.elements[1].width':expr('len({view.custom.tile.state}) * 7.3 + 12'),'props.elements[1].fill.paint':bind('view.custom.tile.pillFill')}
    children=[shape,text_label('Title','',14,14,210,18,14,700,'#3f4447','start'),text_label('State','',20,38,190,18,11,700,'#4d555c','start')]
    children[1]['propConfig']={'props.text':bind('view.custom.tile.title')}
    children[2]['propConfig']={'props.text':bind('view.custom.tile.state'),'props.style.color':bind('view.custom.tile.pillText')}
    for i in range(3):
        # The overview fits the whole plant at about 63 %, so tile text is drawn larger than on
        # the area screens to stay readable on screen.
        caption=text_label('Caption%d'%(i+1),'',14,68+i*25,120,19,13,colour='#5a5e5c',align='start')
        caption['propConfig']={'props.text':expr('try({view.custom.tile.rows[%d].caption}, "")'%i)}
        value=text_label('Value%d'%(i+1),'',96,68+i*25,120,19,15,700,'#333399','end')
        value['propConfig']={'props.text':expr('try({view.custom.tile.rows[%d].value}, "")'%i)}
        children+=[caption,value]
    children.append(text_label('Open','OPEN SCREEN \u203a',96,146,120,16,11.5,700,'#3f5a73','end'))
    view(TILE,clickable(children,'\tsystem.perspective.navigate(self.view.params.route)',mode='fixed'),params={'tagPath':'[default]OatMill/Intake/Area','route':'/scada/intake'},
         custom={'tile':{'title':'','state':'','pillFill':'#dfe3e6','pillText':'#4d555c','rows':[]}},
         config={'custom.tile':{'binding':{'type':'expr-struct','config':{'waitOnAll':True,'struct':{'tick':'now(2000)','path':'{view.params.tagPath}'}},'transforms':[{'type':'script','code':'\treturn application.demo.scadaTile(value["path"])'}]},'persistent':True}},height=170,width=230)
    faceplates()


# Faceplates: one popup per UDT, opened with the full instance path. They show the
# live state, stage operator settings until Write is pressed, offer the Manual
# commands, and chart the instance's history over a preset range.
MODES=('Auto','Manual','Off')
MODE_INDEX='case({view.custom.mode}, "Manual", 1, "Off", 2, 0)'
RANGES=[(1,'1 h'),(8,'8 h'),(24,'24 h')]
STATUS={
 'alarm':('if({view.custom.alarm}, "ALARM", "NORMAL")','if({view.custom.alarm}, "#b23b34", "#4d555c")'),
 'running':('if({view.custom.running}, "RUNNING", "STOPPED")','if({view.custom.running}, "#2d6a35", "#4d555c")'),
 'open':('if({view.custom.open}, "OPEN", "CLOSED")','if({view.custom.open}, "#2d6a35", "#4d555c")'),
 'mode':('"MODE " + upper({view.custom.mode})','if({view.custom.mode} = "Auto", "#4d555c", "#6b4a0c")'),
 'duty':('upper({view.custom.duty})','"#4d555c"'),
 'content':('numberFormat({view.custom.content}, "#,##0.0") + " t " + {view.custom.product}','"#4d555c"'),
}
FACEPLATES={
 # udt: (value member, chart title, status chips, staged settings (member, caption, kind), manual commands, limit series)
 'AnalogInput':('PV','Measured value',['alarm'],[('LowLimit','Low alarm limit','numeric'),('HighLimit','High alarm limit','numeric')],[],True),
 'Motor':('Current','Motor current',['running','mode','duty'],[('Mode','Mode','mode')],[('Start','ManualRun',True),('Stop','ManualRun',False)],False),
 'Valve':('Position','Valve position',['open','mode'],[('Mode','Mode','mode'),('PositionSP','Position in Manual (%)','numeric')],[('Open','ManualOpen',True),('Close','ManualOpen',False)],False),
 'Silo':('Level','Silo level',['alarm','content'],[('LowLimit','Low level limit (%)','numeric'),('HighLimit','High level limit (%)','numeric')],[],True),
}
READ={'AnalogInput':['PV','Unit','Decimals','Description','Alarm','LowLimit','HighLimit'],'Motor':['Current','Running','Duty','Description','Mode','ManualRun'],
      'Valve':['Position','Open','Description','Mode','PositionSP','ManualOpen'],'Silo':['Level','Content','Product','Description','Alarm','LowLimit','HighLimit']}

def custom_name(member):return 'pv' if member=='PV' else member[0].lower()+member[1:]

def field(member,caption,kind):
    key=custom_name(member)
    if kind=='mode':
        # The multi-state button only indicates numeric state values: 0 Auto, 1 Manual, 2 Off.
        states=[{'text':t,'value':v,'selectedStyle':{'classes':'','backgroundColor':'#3f5a73','color':'#ffffff'},'unselectedStyle':{'classes':'','backgroundColor':'#eceeef','color':'#3f4447'}} for v,t in enumerate(MODES)]
        n=node('ia.input.multi-state-button',member,{'states':states,'orientation':'row','controlValue':0,'indicatorValue':0,'defaultSelectedStyle':{'backgroundColor':'#3f5a73','color':'#ffffff'},
                                                    'defaultUnselectedStyle':{'backgroundColor':'#eceeef','color':'#3f4447'},'style':{'classes':'Hmi/ModeButtons'}},basis='34px')
        n['propConfig']={'props.controlValue':prop('view.custom.edit.'+key,True),'props.indicatorValue':bind('this.props.controlValue')}
    else:
        n=node('ia.input.numeric-entry-field',member,{'value':0,'format':'0,0.##','spinner':{'enabled':False},'style':{'classes':'Hmi/Field'}},basis='34px')
        n['propConfig']={'props.value':prop('view.custom.edit.'+key,True)}
    return flex(member+'Field',[label(member+'Caption',caption,'Demo/Muted'),n],classes='Hmi/FieldGroup',basis='190px')

def faceplates():
    for udt,(member,title,status,fields,commands,limits) in FACEPLATES.items():
        name=label('Name','','Demo/SectionTitle');name['propConfig']={'props.text':expr(TAG_NAME)}
        description=label('Description','','Demo/Muted');description['propConfig']={'props.text':bind('view.custom.description')}
        path=label('Path','','Hmi/TagPath');path['propConfig']={'props.text':bind('view.params.tagPath')}
        if udt=='AnalogInput':
            text=('numberFormat({view.custom.pv}, "#,##0" + if({view.custom.decimals} > 0, "." + substring("000000", 0, {view.custom.decimals}), ""))'
                  ' + if(len({view.custom.unit}) > 0, " " + {view.custom.unit}, "")')
        else:
            text='numberFormat({view.custom.%s}, "#,##0.0") + " %s"'%(custom_name(member),{'Motor':'A','Valve':'%','Silo':'%'}[udt])
        value=label('Value','','Hmi/DetailValue');value['propConfig']={'props.text':expr(text)}
        chips=[]
        for key in status:
            chip_text,chip_colour=STATUS[key]
            chip=label(key.title()+'Chip','','Hmi/Chip');chip['propConfig']={'props.text':expr(chip_text),'props.style.backgroundColor':expr(chip_colour)};chips.append(chip)
        sections=[flex('Header',[name,description,path],classes='Hmi/FaceplateHeader'),flex('Values',[value]+chips,'row','Hmi/FaceplateValues')]
        # Staged settings: edit locally, Write sends them all, Cancel takes the live values back.
        current={custom_name(m):(MODE_INDEX if k=='mode' else '{view.custom.%s}'%custom_name(m)) for m,_,k in fields}
        dirty=' || '.join('{view.custom.edit.%s} != %s'%(key,value_) for key,value_ in current.items())
        writes=', '.join('self.view.params.tagPath + "/%s"'%m for m,_,_ in fields)
        values=', '.join(('%r[int(edit.%s)]'%(list(MODES),custom_name(m)) if k=='mode' else 'edit.%s'%custom_name(m)) for m,_,k in fields)
        script='\tedit = self.view.custom.edit\n'
        if udt in ('Motor','Valve'):
            # Bumpless switch to Manual: the Manual command starts from the current state.
            command,state=('ManualRun','running') if udt=='Motor' else ('ManualOpen','open')
            script+='\tif int(edit.mode) == 1 and self.view.custom.mode != "Manual":\n\t\tsystem.tag.writeBlocking([self.view.params.tagPath + "/%s"], [bool(self.view.custom.%s)])\n'%(command,state)
        script+='\tsystem.tag.writeBlocking([%s], [%s])'%(writes,values)
        write=button('Write','Write',script=script,classes='Demo/Button Hmi/ActionButton')
        write['propConfig']={'props.enabled':expr(dirty)}
        reset='\tc = self.view.custom\n'+''.join(('\tc.edit.%s = %d if c.mode == "Manual" else (2 if c.mode == "Off" else 0)\n'%(custom_name(m),1)) if k=='mode' else '\tc.edit.%s = c.%s\n'%(custom_name(m),custom_name(m)) for m,_,k in fields)
        cancel=button('Cancel','Cancel',script=reset,classes='Demo/QuietButton Hmi/ActionButton');cancel['propConfig']={'props.enabled':expr(dirty)}
        pending=label('Pending','','Demo/Muted');pending['propConfig']={'props.text':expr('if(%s, "Changes not written yet", "")'%dirty)}
        sections.append(flex('Settings',[field(*f) for f in fields]+[flex('Actions',[write,cancel,pending],'row','Hmi/FaceplateActions')],'row','Hmi/FaceplateSettings'))
        if commands:
            buttons=[]
            for caption,cmd,state in commands:
                b=button(caption,caption,script='\tsystem.tag.writeBlocking([self.view.params.tagPath + "/%s"], [%s])'%(cmd,state),classes='Demo/QuietButton Hmi/ActionButton')
                b['propConfig']={'props.enabled':expr('{view.custom.mode} = "Manual"'),
                                 'props.style.classes':expr('if({view.custom.%s} = %s && {view.custom.mode} = "Manual", "Demo/QuietButton Hmi/ActionButton Hmi/RangeActive", "Demo/QuietButton Hmi/ActionButton")'%(custom_name(cmd),'true' if state else 'false'))}
                buttons.append(b)
            hint=label('ManualHint','','Demo/Muted');hint['propConfig']={'props.text':expr('if({view.custom.mode} = "Manual", "Commands act immediately.", "Write Mode Manual to enable the commands.")')}
            sections.append(flex('Commands',[label('CommandsCaption','Manual control','Demo/Muted')]+buttons+[hint],'row','Hmi/FaceplateRanges'))
        buttons=[]
        for hours,caption in RANGES:
            b=button('Range%dh'%hours,caption,script='\tself.view.custom.hours = %d'%hours,classes='Demo/QuietButton Hmi/RangeButton')
            b['propConfig']={'props.style.classes':expr('if({view.custom.hours} = %d, "Demo/QuietButton Hmi/RangeButton Hmi/RangeActive", "Demo/QuietButton Hmi/RangeButton")'%hours)}
            buttons.append(b)
        # The same member keeps its tag history in the TimescaleDB historian: open it as a pen.
        buttons.append(button('Trend','Open in Trends',script='\tapplication.demo.openTrend(self.view.params.tagPath)',classes='Demo/QuietButton Hmi/RangeButton'))
        sections.append(flex('Ranges',[label('HistoryCaption','History','Demo/Muted')]+buttons,'row','Hmi/FaceplateRanges'))
        series=[('value',title,'#3f5a73')]+([('low','Low limit','#b23b34'),('high','High limit','#b23b34')] if limits else [])
        plot=chart('History',series,source='view.custom.history.points',height='260px')
        plot['props']['yAxes'][0]['value']['range']['min']='';plot['props']['xAxes'][0]['date']['format']='HH:mm'
        plot['props']['yAxes'][0]['label']['enabled']=True
        plot['propConfig']['props.yAxes[0].label.text']=bind('view.custom.history.unit')
        for s_ in plot['props']['series']:
            s_['line']['appearance']['stroke']['width']=2
            if s_['name']!=title:s_['line']['appearance']['stroke']['dashArray']='4,3';s_['line']['appearance']['stroke']['width']=1;s_['line']['appearance']['fill']['opacity']=0
        plot['position'].update({'grow':1,'shrink':1})
        message=label('HistoryMessage','','Demo/Muted');message['propConfig']={'props.text':bind('view.custom.history.message')}
        sections+=[plot,message]
        custom={custom_name(m):'' for m in READ[udt]};custom.update({'hours':1,'history':{'points':[],'unit':'','message':''},'edit':{custom_name(m):0 for m,_,_ in fields}})
        config={}
        for m in READ[udt]:
            config['custom.'+custom_name(m)]=dict(tag_member(m),persistent=True)
        # A live value that changes refreshes the staged copy, so the form starts from the tag.
        for m,_,k in fields:
            key=custom_name(m)
            source='mode' if k=='mode' else key
            script='\tself.custom.edit.%s = %s'%(key,'{"Manual": 1, "Off": 2}.get(currentValue.value, 0)' if k=='mode' else 'currentValue.value')
            config['custom.'+source]['onChange']={'enabled':None,'script':script}
        config['custom.history']={'binding':{'type':'expr-struct','config':{'waitOnAll':True,'struct':{'path':'{view.params.tagPath}','hours':'{view.custom.hours}','tick':'now(10000)'}},
            'transforms':[{'type':'script','code':'\treturn application.demo.faceplateHistory(value["path"], value["hours"])'}]},'persistent':True}
        root=theme_root(flex('root',sections,classes='Demo/PopupRoot Hmi/Faceplate'))
        view(faceplate_view(udt),root,params={'tagPath':''},custom=custom,config=config,height=700,width=780)


# Equipment templates, ISA-101 greyscale. Each is an embedded view under
# Demo/Hmi/Equipment/ that draws its outline from its width and height params;
# padding (left, top, right, bottom) makes room for hoppers, stacks and heads
# outside the body. The Jython code sets `body` in body coordinates.
EQUIPMENT={
 'bin':('Bin',(0,0,0,0),'b = h * 0.7\nbody = \'<path d="M0 0 H%s V%s L%s %s H%s L0 %s Z"/>\' % (w, b, w/2+10, h, w/2-10, b)'),
 'chain':('ChainConveyor',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="%s"/><circle cx="11" cy="%s" r="7"/><circle cx="%s" cy="%s" r="7"/>\' % (w, h, h/2, h/2, w-11, h/2)'),
 'screw':('ScrewConveyor',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="%s"/>\' % (w, h, h/2) + \'\'.join(\'<path d="M%s 4 l6 12 l6 -12" fill="none" stroke-width="1"/>\' % (14+i*12) for i in range(int((w-28)/12)))'),
 'elevator':('BucketElevator',(0,0,0,0),'body = \'<rect x="10" y="34" width="30" height="%s"/><path d="M0 0 h50 v34 h-50 Z"/><path d="M2 %s h46 v26 h-46 Z"/>\' % (h-60, h-26)\nbody += \'<path d="M19 40 V%s M31 40 V%s" stroke-dasharray="6 5" fill="none" stroke-width="1"/>\' % (h-30, h-30)'),
 'sieve':('Sieve',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="4"/>\' % (w, h) + \'\'.join(\'<path d="M10 %s L%s %s" fill="none" stroke-dasharray="5 3" stroke-width="1"/>\' % (h*f, w-10, h*f+16) for f in (0.25, 0.5, 0.75))'),
 'aspirator':('Aspirator',(0,0,0,0),'s = w * 0.4\nbody = \'<rect width="%s" height="%s" rx="4"/><path d="M%s %s l%s 20 l-%s 20 l%s 20 l-%s 20" fill="none" stroke-width="1"/>\' % (w, h, w*0.3, h*0.3, s, s, s, s)\nbody += \'<path d="M%s %s v-36 m-6 8 l6 -8 l6 8" fill="none" stroke-width="1.2"/>\' % (w*0.75, h*0.55)'),
 'deck':('Destoner',(0,0,0,0),'body = \'<path d="M0 %s L%s 0 V%s L0 %s Z"/><path d="M20 %s V%s M%s %s V%s M12 %s h16 M%s %s h16" fill="none"/>\' % (h*0.2, w, h*0.45, h*0.65, h*0.62, h, w-20, h*0.42, h, h, w-28, h)'),
 'drum':('Drum',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="%s"/><path d="M%s %s H%s" fill="none" stroke-dasharray="3 4" stroke-width="1"/>\' % (w, h, h/2, h/2, h/2, w-h/2)'),
 'huller':('ImpactHuller',(0,18,0,0),'r = w / 2\nbody = \'<path d="M%s -18 h40 l-8 18 h-24 Z"/><circle cx="%s" cy="%s" r="%s"/><circle cx="%s" cy="%s" r="%s" fill="#c9cbca"/>\' % (r-20, r, r, r, r, r, r*0.55)\nbody += \'\'.join(\'<path d="M%s %s l%s 0" transform="rotate(%d %s %s)" fill="none" stroke-width="3"/>\' % (r, r, r*0.55, a, r, r) for a in range(0, 360, 45))'),
 'cyclone':('Cyclone',(0,0,0,0),'b = h * 0.4\nbody = \'<path d="M0 0 H%s V%s L%s %s H%s L0 %s Z"/>\' % (w, b, w/2+9, h, w/2-9, b)'),
 'filter':('BagFilter',(0,0,0,0),'b = h * 0.72\nbody = \'<path d="M0 0 H%s V%s L%s %s H%s L0 %s Z"/>\' % (w, b, w/2+10, h, w/2-10, b) + \'\'.join(\'<path d="M%s 10 V%s" fill="none" stroke-width="1"/>\' % (w*f, b-12) for f in (0.2, 0.4, 0.6, 0.8))'),
 'column':('Kiln',(0,14,0,0),'body = \'<path d="M0 20 Q%s -14 %s 20 V%s L%s %s H%s L0 %s Z"/>\' % (w/2, w, h-40, w/2+12, h, w/2-12, h-40)\nbody += \'\'.join(\'<path d="M3 %s h%s" fill="none" stroke="#c9a54e" stroke-width="2.5"/>\' % (h*f, w-6) for f in (0.3, 0.5, 0.7))'),
 'cooler':('Cooler',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="4"/>\' % (w, h) + \'\'.join(\'<path d="M%s %s l14 -10" fill="none" stroke-width="1"/>\' % (12+i*22, h*f) for f in (0.3, 0.55, 0.8) for i in range(int((w-30)/22)))'),
 'steamer':('Steamer',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="%s"/>\' % (w, h, w/2)'),
 'rollmill':('FlakingMill',(0,18,0,0),'body = \'<path d="M%s -18 h40 l-12 18 h-16 Z"/><rect width="%s" height="%s" rx="4"/>\' % (w/2-20, w, h)\nbody += \'\'.join(\'<circle cx="%s" cy="%s" r="%s" fill="#c9cbca"/>\' % (w/2+d*h*0.24, h*0.45, h*0.23) for d in (-1, 1))'),
 'hammermill':('HammerMill',(0,0,0,0),'cx, cy = w/2, h/2\nbody = \'<rect width="%s" height="%s" rx="6"/><circle cx="%s" cy="%s" r="%s" fill="#c9cbca"/>\' % (w, h, cx, cy, h*0.32)\nbody += \'\'.join(\'<rect x="%s" y="%s" width="8" height="%s" transform="rotate(%d %s %s)" fill="#999"/>\' % (cx-4, cy-h*0.3, h*0.14, a, cx, cy) for a in range(0, 360, 60))'),
 'plansifter':('Plansifter',(0,0,0,0),'body = \'\'.join(\'<rect y="%s" width="%s" height="%s"/>\' % (i*h/6, w, h/6) for i in range(6))'),
 'beltdryer':('BeltDryer',(0,12,0,0),'body = \'<rect width="%s" height="%s" rx="4"/>\' % (w, h) + \'\'.join(\'<path d="M12 %s H%s" fill="none" stroke-width="2"/>\' % (h*f, w-12) for f in (0.3, 0.55, 0.8))\nbody += \'\'.join(\'<path d="M%s 0 v-12 h24 v12" fill="none"/>\' % (w*f) for f in (0.2, 0.5, 0.8))'),
 'weigher':('Weigher',(0,0,0,0),'body = \'<path d="M%s 0 L%s 30 H0 Z"/><path d="M0 34 h%s l-10 30 h-%s Z"/>\' % (w/2, w, w, w-20)'),
 'bagger':('Bagger',(0,0,0,0),'body = \'<rect width="%s" height="70" rx="4"/><circle cx="19" cy="22" r="14" fill="#c9cbca"/><path d="M%s 76 h30 l6 34 h-42 Z" fill="#ecebe5"/>\' % (w, w/2-15)'),
 'boiler':('Boiler',(40,60,0,0),'body = \'<rect width="%s" height="%s" rx="%s"/><rect x="-40" y="%s" width="40" height="%s"/><rect x="%s" y="-60" width="22" height="60"/>\' % (w, h, h/2, h*0.25, h*0.5, w-70)'),
 'vessel':('Vessel',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="%s"/>\' % (w, h, min(w, h)/2)'),
 'box':('Box',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="4"/>\' % (w, h)'),
 'magnet':('Magnet',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="4"/>\' % (w, h)'),
 'sorter':('OpticalSorter',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="4"/><path d="M15 40 l20 12 l-20 12 Z M%s 40 l-20 12 l20 12 Z" fill="#999"/>\' % (w, h, w-15)'),
 'detector':('MetalDetector',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="4"/><path d="M12 %s V12 H%s V%s" fill="none" stroke-width="3"/>\' % (w, h, h, w-12, h)'),
 'palletiser':('Palletiser',(0,0,0,0),'body = \'<rect width="%s" height="%s" rx="4"/><rect x="20" y="%s" width="%s" height="10" fill="#b9a27a"/><rect x="25" y="40" width="%s" height="%s" fill="#ecebe5"/>\' % (w, h, h-30, w-40, w-50, h-72)'),
}


# Body size, label offset, tag and title of each template's first instance: the template's defaults.
SAMPLE={}

def equipment_templates():
    for kind,(name,pad,code) in EQUIPMENT.items():
        left,top,right,bottom=[v+2 for v in pad]
        shape=at(drawing('Shape',[],100,100),0,0,100,100)
        script='\tw, h = float(value["width"]), float(value["height"])\n'+''.join('\t'+line+'\n' for line in code.split('\n'))+'\treturn application.demo.scadaEquipmentElements(body, w, h, %s)'%json.dumps(list(pad))
        shape['propConfig']={'props.elements':{'binding':{'type':'expr-struct','config':{'waitOnAll':True,'struct':{'width':'{view.params.width}','height':'{view.params.height}'}},'transforms':[{'type':'script','code':script}]}},
                             'props.viewBox':expr('"0 0 " + ({view.params.width} + %d) + " " + ({view.params.height} + %d)'%(left+right,top+bottom)),
                             'position.width':expr('{view.params.width} + %d'%(left+right)),'position.height':expr('{view.params.height} + %d'%(top+bottom))}
        # labelX/labelY is the centre of the tag's baseline in body coordinates.
        tag=at(node('ia.display.label','Tag',{'text':'','style':{'classes':'Hmi/Text Hmi/Tag'}}),0,0,300,16)
        tag['propConfig']={'props.text':bind('view.params.tag'),'meta.visible':expr(SHOW_LABELS+' && len({view.params.tag}) > 0'),
                           'position.x':expr('{view.params.labelX} + %d'%(left-150)),'position.y':expr('{view.params.labelY} + %d'%(top-12))}
        title=at(node('ia.display.label','Title',{'text':'','style':{'classes':'Hmi/Text Hmi/Title'}}),0,0,300,14)
        title['propConfig']={'props.text':bind('view.params.title'),'meta.visible':expr(SHOW_LABELS+' && len({view.params.title}) > 0'),
                             'position.x':expr('{view.params.labelX} + %d'%(left-150)),'position.y':expr('{view.params.labelY} + %d'%(top+4))}
        children=[shape,tag,title]
        if kind=='magnet':children.insert(1,text_label('Letter','MAG',left,top,40,26,10))
        root=node('ia.container.coord','root',{'mode':'fixed','style':{'overflow':'visible'}},children);root.pop('position',None)
        w,h,lx,ly,tag,title=SAMPLE[kind]
        view(HMI+'Equipment/'+name,root,params={'tag':tag,'title':title,'width':w,'height':h,'labelX':lx,'labelY':ly},
             height=h+top+bottom,width=w+left+right)


class Scene:
    """One process drawing in fixed design coordinates: static vector layers with live views between them."""
    def __init__(self,area):
        self.area=area;self.under=[];self.parts=[];self.tags={};self.equipment=[];self.counts={};self.texts=[];self.trends=[]
    def path(self,tag):return '%s/%s/%s'%(TAG_ROOT,self.area.title(),tag)
    def register(self,tag,udt,**params):
        types={str:'String',int:'Int4',float:'Float8'}
        cfg={'name':tag,'tagType':'UdtInstance','typeId':'OatMill/'+udt,
             'parameters':{k:{'dataType':types[type(v)],'value':v} for k,v in sorted(params.items())}}
        assert self.tags.setdefault(tag,cfg)==cfg,(self.area,tag)
    def pipe(self,d,colour=INK,width=1.8,dash=None):
        self.under.append('<path d="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linejoin="round"%s/>'%(d,colour,width,(' stroke-dasharray="%s"'%dash) if dash else ''))
    def steam(self,d):self.pipe(d,STEAM,1.7)
    def air(self,d):self.pipe(d,AIR,1,'4 3')
    def text(self,x,y,t,size=12,weight=400,anchor='middle',fill='#555',toggle=True):
        self.texts.append(text_node('Text%d'%(len(self.texts)+1),x,y,t,size,weight,anchor,fill,toggle))
    def equip(self,kind,x,y,w,h,tag='',title='',label=None,sample=True):
        """Place an equipment template; label is the absolute centre of the tag's baseline."""
        name,(left,top,right,bottom),_=EQUIPMENT[kind]
        key=(tag or name).replace('-','')
        self.counts[key]=self.counts.get(key,0)+1
        lx,ly=label or (x+w/2,y+h+18)
        n=embed(key+('' if self.counts[key]==1 else str(self.counts[key]))+'Shape',HMI+'Equipment/'+name,
                {'tag':tag,'title':title,'width':w,'height':h,'labelX':round(lx-x,1),'labelY':round(ly-y,1)})
        if sample:SAMPLE.setdefault(kind,(w,h,round(lx-x,1),round(ly-y,1),tag,title))
        n['props']['style']={'overflow':'visible'}
        self.equipment.append(at(n,x-left-2,y-top-2,w+left+right+4,h+top+bottom+4))
    def bin(self,x,y,w,h,tag,title):self.equip('bin',x,y,w,h,tag,title,(x+w/2,y+h*0.42))
    def conveyor(self,x,y,w,tag,title,kind='chain',label=None):self.equip(kind,x,y,w,20,tag,title,label or (x+w/2,y+36),label is None)
    def elevator(self,x,top,bottom,tag,title):self.equip('elevator',x-10,top,50,bottom-top,tag,title,(x-46,(top+bottom)/2))
    def sieve(self,x,y,w,h,tag,title):self.equip('sieve',x,y,w,h,tag,title)
    def aspirator(self,x,y,w,h,tag,title):self.equip('aspirator',x,y,w,h,tag,title)
    def deck(self,x,y,w,h,tag,title):self.equip('deck',x,y,w,h,tag,title)
    def drum(self,x,y,w,h,tag,title):self.equip('drum',x,y,w,h,tag,title)
    def huller(self,cx,cy,r,tag,title):self.equip('huller',cx-r,cy-r,2*r,2*r,tag,title)
    def cyclone(self,x,y,w,h,tag,title):self.equip('cyclone',x,y,w,h,tag,title,(x+w+40,y+h*0.35))
    def filter(self,x,y,w,h,tag,title):self.equip('filter',x,y,w,h,tag,title)
    def column(self,x,y,w,h,tag,title):self.equip('column',x,y,w,h,tag,title,(x+w/2,y+h*0.37))
    def cooler(self,x,y,w,h,tag,title,label=None):self.equip('cooler',x,y,w,h,tag,title,label,label is None)
    def steamer(self,x,y,w,h,tag,title):self.equip('steamer',x,y,w,h,tag,title,(x+w/2,y+h/2))
    def rollmill(self,x,y,w,h,tag,title):self.equip('rollmill',x,y,w,h,tag,title)
    def hammermill(self,x,y,w,h,tag,title):self.equip('hammermill',x,y,w,h,tag,title)
    def plansifter(self,x,y,w,h,tag,title):self.equip('plansifter',x,y,w,h,tag,title)
    def beltdryer(self,x,y,w,h,tag,title):self.equip('beltdryer',x,y,w,h,tag,title)
    def weigher(self,cx,y,tag,title):self.equip('weigher',cx-40,y,80,64,tag,title,(cx+80,y+30))
    def bagger(self,cx,y,tag,title):self.equip('bagger',cx-45,y,90,110,tag,title,(cx+90,y+30))
    def boiler(self,x,y,w,h,tag,title):self.equip('boiler',x,y,w,h,tag,title,(x+w/2,y+h/2+4))
    def vessel(self,x,y,w,h,tag,title):self.equip('vessel',x,y,w,h,tag,title)
    def box(self,x,y,w,h,tag,title,kind='box'):self.equip(kind,x,y,w,h,tag,title)
    def frame(self,x,y,w,h,caption):
        self.under.append('<rect x="%s" y="%s" width="%s" height="%s" fill="#eeeeee" stroke="#c2c5c3"/>'%(x-4,y-4,w+8,h+8))
        self.text(x,y-10,caption,11,600,'start','#6d7270')
    # Live elements.
    def instrument(self,tag,kind,signal,unit,dec,x,y,lead=None,colour=None):
        self.register(tag,'AnalogInput',Kind=kind,Description=MEASURES[kind],Signal=signal,Unit=unit,Decimals=dec)
        n=embed(tag,INSTRUMENT,{'tagPath':self.path(tag),'colour':colour or '#f7f7f7'})
        if lead is not None:
            self.pipe('M%s %s V%s'%(x+11,y+43 if lead>y else y+21,lead),INK,1)
        self.parts.append(at(n,x,y,130,51))
    def state(self,x,y,caption):
        self.parts.append(at(embed('LineState',AREA_STATE,{'tagPath':self.path('Area'),'caption':caption}),x,y,130,51))
    def device(self,tag,kind,cx,cy,signal='',unit='',dec=1,standby=False):
        compact=kind in ('motor','fan','rotary')
        name,w,h,_=DEVICES[kind]
        if kind in DRIVES:
            # Rated current is a fixed nameplate value per drive, derived from its tag name.
            rated=float(round(4+sum(map(ord,tag))%7*(4.5 if kind=='rotary' else 9.0 if kind=='fan' else 6.0),1))
            self.register(tag,'Motor',Description=DRIVES[kind],Signal=signal,RatedCurrent=rated,Duty='Standby' if standby else 'Duty')
        else:
            self.register(tag,'Valve',Description='Control valve' if kind=='control' else 'Shut-off valve',Signal=signal)
        n=embed(tag.replace('-',''),device_view(kind),{'tagPath':self.path(tag)})
        self.parts.append(at(n,cx-20 if compact else cx-39,cy-30 if compact else cy-48,w,h))
    def silo(self,tag,signal,product,x,y,w=110,h=330):
        self.register(tag,'Silo',Description=product+' silo',Signal=signal,Product=product,Capacity=SILO_TONNES.get(product,60))
        n=embed(tag,SILO,{'tagPath':self.path(tag),'height':h})
        n['props']['style']={'overflow':'visible'}
        self.parts.append(at(n,x,y,w,h))
    def stream(self,text,x,y,w=170,target=None):
        n=embed(''.join(c for c in text.title() if c.isalnum())+'Link',HMI+'Stream',{'text':text,'target':ROUTE.get(target,''),'width':w})
        self.parts.append(at(n,x,y,w,28))
    def trend(self,signal,x,y,w,h,caption,colour='#626b75',sp=0):
        self.frame(x,y,w,h,caption)
        n=embed('Trend'+signal[0].upper()+signal[1:],TREND,{'tagPath':signal,'colour':colour,'sp':sp})
        self.trends.append(n);self.parts.append(at(n,x,y,w,h))

    def build(self):
        # No title or SIMULATION footer in the drawing: the page header right above shows both.
        canvas=[at(drawing('Piping',svg_elements(''.join(self.under)),W,H),0,0,W,H)]+self.equipment+self.parts+self.texts
        scene=node('ia.container.coord','root',{'mode':'fixed','style':{'backgroundColor':'transparent','overflow':'visible'}},canvas);scene.pop('position',None)
        # A trend shows the instrument (or silo) that measures its signal.
        for n in self.trends:
            signal=n['props']['params']['tagPath']
            tag=next(t for t in self.tags.values() if t['typeId'] in ('OatMill/AnalogInput','OatMill/Silo') and t['parameters']['Signal']['value']==signal)
            n['props']['params']['tagPath']=self.path(tag['name'])
        if self.area!='overview':
            self.register('Area','ProcessArea',Title=TITLE[self.area])
            AREA_TAGS[self.area]=self.tags
        d=view(DRAWINGS+self.area.title(),scene,height=H)
        d['props']['defaultSize']['width']=W
        write(V/DRAWINGS/self.area.title()/'view.json',d)


def intake():
    s=Scene('intake')
    s.stream('Raw oats by truck',38,596,160)
    s.pipe('M198 610 H280 V620');s.bin(210,620,140,110,'IP101','Intake pit')
    s.pipe('M280 730 V746');s.conveyor(250,746,250,'CV101','Intake chain conveyor');s.device('M-CV101','motor',230,810)
    s.pipe('M500 756 H520');s.elevator(520,100,800,'EL101','Bucket elevator');s.device('M-EL101','motor',540,70,'elevAmps','A',1)
    s.pipe('M560 130 H640');s.drum(640,100,170,70,'PC101','Drum pre-cleaner');s.device('M-PC101','motor',705,60)
    s.pipe('M725 170 V300 H760',INK,1.2);s.stream('To screenings bin',760,286,150)
    s.pipe('M810 135 H850 V230');s.conveyor(840,230,690,'CV102','Silo fill conveyor',label=(1185,206))
    s.device('M-CV102','motor',1560,240)
    for i,(x,lvl,tg) in enumerate([(880,'lvl1','tg1'),(1040,'lvl2','tg2'),(1200,'lvl3','tg3'),(1360,'lvl4','tg4')]):
        cx=x+55
        s.pipe('M%s 250 V360'%cx)
        s.silo('SI10%d'%(i+1),lvl,'Raw oats',x,360,110,330)
        s.instrument('TI10%d'%(i+1),'TI',tg,'°C',1,cx+8,286,lead=None)
        s.pipe('M%s 686 V800'%cx);s.device('RV10%d'%(i+1),'rotary',cx,735)
    s.conveyor(900,800,620,'CV103','Silo reclaim conveyor',label=(1210,846));s.device('M-CV103','motor',880,850)
    s.pipe('M1520 810 H1540');s.stream('To cleaning',1540,796,160,'cleaning')
    s.filter(200,140,110,180,'F101','Dust filter');s.device('FN101','fan',255,90)
    s.air('M255 140 V107');s.air('M280 620 V560 H170 V250 H200');s.air('M510 117 H460 V230 H310')
    s.instrument('WT101','WI','intake','t/h',1,370,600)
    s.instrument('MI101','MI','moistIn','%',1,380,680,lead=746)
    s.instrument('PDI101','PDI','filterDp','mbar',1,320,250)
    s.instrument('II101','II','elevAmps','A',1,570,330)
    s.trend('intake',600,450,240,70,'Intake rate (t/h)','#626b75',32)
    s.build()

def cleaning():
    s=Scene('cleaning')
    s.stream('From raw oat silos',38,96,170,'intake');s.pipe('M208 110 H260 V140')
    s.bin(200,140,120,160,'BN201','Cleaning feed bin');s.pipe('M260 300 V430 H330')
    s.device('FC201','rotary',260,335,'feed','t/h',1)
    s.equip('magnet',240,375,40,26,'MG201',label=(320,393))
    s.sieve(330,410,220,110,'SP201','Separator sieve');s.device('M-SP201','motor',440,370,'sieveAmps','A',1)
    s.pipe('M550 470 H610');s.aspirator(610,380,130,170,'AS201','Aspirator')
    s.air('M675 380 V290');s.cyclone(630,110,100,180,'CY201','Dust cyclone');s.air('M680 110 V80 H803');s.device('FN201','fan',820,80);s.text(940,85,'Exhaust',11,fill='#777')
    s.pipe('M740 470 H800');s.deck(800,420,200,110,'DS201','Destoner');s.device('M-DS201','motor',900,385,'stonerAmps','A',1)
    s.pipe('M1000 470 H1060');s.drum(1060,430,220,80,'TR201','Indented cylinder');s.device('M-TR201','motor',1170,395,'trieurSpeed','rpm',0)
    s.pipe('M1280 470 H1330');s.box(1330,380,120,190,'CS201','Optical sorter','sorter')
    s.pipe('M1450 470 H1540');s.stream('To dehulling',1540,456,160,'dehulling')
    for x,y in [(370,520),(950,475),(1110,510),(1350,570),(725,550)]:s.pipe('M%s %s V800'%(x,y),INK,1.2)
    s.conveyor(360,800,1150,'CV205','Screenings conveyor',label=(935,846));s.device('M-CV205','motor',340,850)
    s.pipe('M1510 810 H1540');s.stream('Screenings to by-products',1540,796,190)
    s.instrument('FT201','FI','feed','t/h',1,60,320)
    s.instrument('II201','II','sieveAmps','A',1,420,580)
    s.instrument('PDI201','PDI','aspDp','mbar',1,480,190)
    s.instrument('FI201','FI','airFlow','m³/h',0,900,140)
    s.instrument('II202','II','stonerAmps','A',1,860,600)
    s.instrument('SI201','SI','trieurSpeed','rpm',0,1060,590)
    s.instrument('QI201','QI','rejects','%',2,1240,620)
    s.instrument('QI202','QI','purity','%',2,1470,370,lead=470)
    s.trend('feed',1000,180,260,70,'Cleaning feed (t/h)','#626b75',18)
    s.trend('rejects',1320,180,260,70,'Sorter rejects (%)','#626b75',0)
    s.build()

def dehulling():
    s=Scene('dehulling')
    s.stream('From cleaning',38,96,160,'cleaning');s.pipe('M198 110 H260 V140')
    s.bin(200,140,120,150,'BN301','Huller feed bin');s.pipe('M260 290 V370 H444')
    s.device('VF301','rotary',260,335,'feed','t/h',1)
    s.huller(460,440,62,'HU301','Impact huller');s.device('M-HU301','motor',380,560,'hullerAmps','A',1)
    s.pipe('M522 440 H600');s.aspirator(600,360,130,170,'AS301','Hull aspirator')
    s.air('M665 360 V300 H730 V170 H760');s.cyclone(760,110,100,170,'CY301','Hull cyclone');s.air('M810 110 V80 H903');s.device('FN301','fan',920,80);s.text(1040,85,'Exhaust',11,fill='#777')
    s.pipe('M810 280 V330 H1000',INK,1.6);s.device('RV301','rotary',810,305)
    s.hammermill(1000,270,130,110,'HG301','Hull grinder');s.pipe('M1130 325 H1540',INK,1.6);s.stream('Hulls to pellet press',1540,311,180)
    s.pipe('M730 470 H820');s.deck(820,400,220,130,'GS301','Groat separator');s.device('M-GS301','motor',860,385)
    s.pipe('M1040 450 H1540');s.stream('To kilning',1540,436,160,'kiln')
    s.pipe('M990 464 V650 H330 V440 H398');s.text(630,642,'Unhulled oats return to huller',11,fill='#777')
    s.pipe('M715 530 V780 H1540',INK,1.2);s.stream('Groat fines to Line 03',1540,766,180,'milling')
    s.instrument('FT301','FI','feed','t/h',1,60,330)
    s.instrument('SI301','SI','rotorSpeed','rpm',0,150,500)
    s.instrument('II301','II','hullerAmps','A',1,150,570)
    s.instrument('PDI301','PDI','aspDp','mbar',1,560,250)
    s.instrument('FT303','FI','hulls','t/h',1,1200,230,lead=325)
    s.instrument('QI301','QI','efficiency','%',1,1160,355,lead=450)
    s.instrument('QI302','QI','broken','%',1,1320,355,lead=450)
    s.instrument('FT302','FI','groats','t/h',1,1460,380,lead=450)
    s.trend('efficiency',1060,580,240,70,'Hulling efficiency (%)','#626b75',92)
    s.trend('rotorSpeed',1320,580,240,70,'Huller rotor speed (rpm)','#626b75',1480)
    s.build()

def kiln():
    s=Scene('kiln')
    s.stream('From dehulling',38,96,170,'dehulling');s.pipe('M208 110 H260 V140')
    s.bin(200,140,120,150,'BN401','Groat buffer bin');s.pipe('M260 290 V382');s.device('RV401','rotary',260,330)
    s.conveyor(230,382,240,'SC401','Steam conditioner','screw');s.pipe('M470 392 H520 V100 H600 V136')
    s.stream('Steam from boiler house',38,640,200,'utilities')
    s.steam('M238 654 H420 V402');s.steam('M420 654 H540 V400 H562');s.device('FCV401','control',300,654,'steamFlow','kg/h',0)
    s.column(560,130,140,330,'KL401','Kiln')
    s.air('M670 139 V80 H763');s.device('FN402','fan',780,80);s.text(900,85,'Kiln exhaust',11,fill='#777')
    s.pipe('M630 460 V560');s.device('RV402','rotary',630,510)
    s.cooler(560,560,140,190,'CL401','Counterflow cooler',label=(490,600));s.air('M700 640 H743');s.device('FN401','fan',760,640)
    s.pipe('M630 750 V790 H920');s.plansifter(920,740,170,90,'GR401','Groat grader')
    s.pipe('M1090 785 H1200 V200 H1540');s.pipe('M1200 330 H1540');s.pipe('M1200 460 H1540')
    for y,tag,target,text in [(200,'SDV411','flaking','Groats to Line 01'),(330,'SDV412','cutting','Groats to Line 02'),(460,'SDV413','milling','Groats to Line 03')]:
        s.device(tag,'block',1400,y);s.stream(text,1540,y-14,180,target)
    s.instrument('PI401','PI','steamPressure','bar',2,90,560)
    s.instrument('FIC401','FI','steamFlow','kg/h',0,320,560,colour='#ffe044')
    s.instrument('TIC401','TI','kilnTop','°C',1,720,180,colour='#ffe044')
    s.instrument('TI402','TI','kilnMid','°C',1,720,260)
    s.instrument('TI403','TI','kilnBottom','°C',1,720,340)
    s.instrument('MI401','MI','moisture','%',1,760,690)
    s.instrument('TI404','TI','coolerOut','°C',1,420,700)
    s.instrument('FT401','FI','feed','t/h',1,60,330)
    s.trend('kilnMid',900,180,260,70,'Kiln temperature (°C)','#626b75',98)
    s.trend('moisture',900,330,260,70,'Groat moisture after cooler (%)','#626b75',9.6)
    s.trend('coolerOut',900,480,260,70,'Cooler outlet (°C)','#626b75',25)
    s.build()

def line_scene(area,number):
    s=Scene(area)
    s.state(1380,40,'LINE 0%d'%number)
    return s

def flaking():
    s=line_scene('flaking',1)
    s.stream('Groats from kiln',38,96,170,'kiln');s.pipe('M208 110 H260 V140')
    s.bin(200,140,120,150,'BN501','Groat bin');s.pipe('M260 290 V380 H380 V110 H475 V150');s.device('RV501','rotary',260,330,'rate','kg/h',0)
    s.steamer(420,150,110,300,'ST501','Steamer')
    s.stream('Steam from boiler house',38,640,200,'utilities');s.steam('M238 654 H350 V400 H420');s.device('PCV501','control',300,654,'pressure','bar',2)
    s.pipe('M475 450 V466 H505 V482');s.rollmill(420,500,170,150,'FM501','Flaking mill');s.device('M-FM501','motor',620,520,'power','kW',1)
    s.pipe('M560 650 V715 H640');s.beltdryer(640,660,300,110,'DR501','Flake dryer')
    s.pipe('M940 715 H990');s.cooler(990,640,150,150,'CL501','Flake cooler')
    s.pipe('M1140 715 H1200');s.plansifter(1200,670,170,100,'SF501','Fines sifter')
    s.pipe('M1370 720 H1540');s.stream('Rolled oats to packing',1540,706,190,'packing')
    s.pipe('M1340 770 V820 H1540',INK,1.2);s.stream('Fines to Line 03',1540,806,190,'milling')
    s.instrument('TIC501','TI','temperature','°C',1,560,190,colour='#ffe044')
    s.instrument('PI501','PI','pressure','bar',2,90,560)
    s.instrument('SI501','SI','rollSpeed','rpm',0,620,360)
    s.instrument('ZI501','ZI','rollGap','mm',2,620,430)
    s.instrument('JI501','JI','power','kW',1,640,580)
    s.instrument('TI502','TI','dryerTemp','°C',1,760,580)
    s.instrument('TI503','TI','coolerOut','°C',1,1000,560)
    s.instrument('MI501','MI','moisture','%',2,1150,580)
    s.instrument('FT501','FI','rate','kg/h',0,1390,610,lead=720)
    s.trend('rate',820,190,300,75,'Throughput (kg/h)','#626b75',1920)
    s.trend('moisture',1180,190,300,75,'Flake moisture (%)','#626b75',11.4)
    s.trend('temperature',820,380,300,75,'Steamer temperature (°C)','#626b75',82)
    s.trend('pressure',1180,380,300,75,'Steam pressure (bar)','#626b75',2.4)
    s.build()

def cutting():
    s=line_scene('cutting',2)
    s.stream('Groats from kiln',38,96,170,'kiln');s.pipe('M208 110 H260 V140')
    s.bin(200,140,120,150,'BN601','Groat bin');s.pipe('M260 290 V382');s.device('RV601','rotary',260,330,'rate','kg/h',0)
    s.conveyor(230,382,240,'SC601','Steam conditioner','screw')
    s.stream('Steam from boiler house',38,640,200,'utilities');s.steam('M238 654 H420 V402');s.device('PCV601','control',300,654,'pressure','bar',2)
    s.pipe('M470 392 H520 V345 H560');s.pipe('M520 392 V515 H560')
    s.drum(560,305,200,80,'GC601','Granulator 1');s.drum(560,475,200,80,'GC602','Granulator 2')
    s.device('M-GC601','motor',640,270,'drum1','rpm',0);s.device('M-GC602','motor',800,600,'drum2','rpm',0)
    s.pipe('M760 345 H820 V430 H880');s.pipe('M760 515 H820 V430')
    s.aspirator(880,350,130,170,'AS601','Aspirator');s.air('M945 350 V300 H1000');s.text(1010,304,'To dust filter',11,anchor='start',fill='#777')
    s.pipe('M1010 470 H1080');s.sieve(1080,400,180,120,'SF601','Grading sifter')
    s.pipe('M1260 440 H1540');s.stream('Steel-cut oats to packing',1540,426,190,'packing')
    s.pipe('M1100 520 V700 H520 V515');s.text(840,692,'Oversize return to granulators',11,fill='#777')
    s.pipe('M1230 520 V780 H1540',INK,1.2);s.stream('Fines to Line 03',1540,766,190,'milling')
    s.instrument('TIC601','TI','temperature','°C',1,60,250,colour='#ffe044')
    s.instrument('PI601','PI','pressure','bar',2,90,560)
    s.instrument('SI601','SI','drum1','rpm',0,800,220)
    s.instrument('SI602','SI','drum2','rpm',0,560,600)
    s.instrument('JI601','JI','power','kW',1,1080,220)
    s.instrument('QI601','QI','uniformity','%',1,1110,560)
    s.instrument('QI602','QI','oversize','%',1,1250,560)
    s.instrument('MI601','MI','moisture','%',2,1300,340,lead=440)
    s.instrument('FT601','FI','rate','kg/h',0,1450,340,lead=440)
    s.trend('rate',1250,170,260,70,'Throughput (kg/h)','#626b75',1500)
    s.trend('moisture',1290,670,220,60,'Moisture (%)','#626b75',11.4)
    s.build()

def milling():
    s=line_scene('milling',3)
    s.stream('Groats from kiln',38,96,170,'kiln');s.pipe('M208 110 H300 V140')
    s.stream('Fines from Line 01',38,166,170,'flaking');s.pipe('M208 180 H240')
    s.stream('Fines from Line 02',38,236,170,'cutting');s.pipe('M208 250 H240')
    s.bin(240,140,120,180,'BN701','Mill feed bin');s.pipe('M300 320 V402');s.device('RV701','rotary',300,360,'rate','kg/h',0)
    s.conveyor(270,402,240,'HT701','Heat treatment screw','screw')
    s.stream('Steam from boiler house',38,640,200,'utilities');s.steam('M238 654 H470 V422');s.device('PCV701','control',300,654,'pressure','bar',2)
    s.pipe('M510 412 H560');s.hammermill(560,360,150,140,'HM701','Hammer mill');s.device('M-HM701','motor',635,320,'millSpeed','rpm',0)
    s.pipe('M710 430 H760 V140 H800');s.cyclone(800,110,110,190,'CY701','Product cyclone')
    s.air('M855 110 V80 H1003');s.air('M1037 80 H1108');s.device('FN701','fan',1020,80,'pneuDp','mbar',0);s.text(1150,85,'To dust filter',11,fill='#777')
    s.pipe('M855 300 V390');s.device('RV702','rotary',855,345)
    s.plansifter(780,390,160,180,'PS701','Plansifter')
    s.pipe('M940 440 H1540');s.stream('Oat flour to packing',1540,426,190,'packing')
    s.pipe('M940 520 H1050');s.drum(1050,480,170,80,'BF701','Bran finisher');s.pipe('M1220 520 H1540');s.stream('Oat bran to packing',1540,506,190,'packing')
    s.pipe('M800 570 V650 H520 V470 H560');s.text(690,642,'Overs return to mill',11,fill='#777')
    s.instrument('TIC701','TI','temperature','°C',1,370,300,colour='#ffe044')
    s.instrument('PI701','PI','pressure','bar',2,90,560)
    s.instrument('SI701','SI','millSpeed','rpm',0,560,230)
    s.instrument('JI701','JI','power','kW',1,560,540)
    s.instrument('PDI701','PDI','pneuDp','mbar',0,960,215)
    s.instrument('QI701','QI','fineness','µm',0,990,340,lead=440)
    s.instrument('MI701','MI','moisture','%',2,1160,340,lead=440)
    s.instrument('FT701','FI','rate','kg/h',0,1330,340,lead=440)
    s.instrument('QI702','QI','branYield','%',1,1300,560,lead=520)
    s.trend('rate',1000,680,240,70,'Throughput (kg/h)','#626b75',1260)
    s.trend('power',1290,680,240,70,'Mill power (kW)','#626b75',0)
    s.build()

def packing():
    s=Scene('packing')
    lanes=[('Rolled oats from Line 01','flaking',96,940,'BN803','lvlC','Rolled oats','MW803','BG803','500 g packs','weightC','g','packsC'),
           ('Steel-cut oats from Line 02','cutting',166,620,'BN802','lvlB','Steel-cut oats','MW802','BG802','1 kg packs','weightB','g','packsB'),
           ('Oat flour from Line 03','milling',236,300,'BN801','lvlA','Oat flour','AF801','BG801','25 kg sacks','sackWeight','kg','sacksMin')]
    for text,src,y,x,bin_,lvl,product,weigher,bagger,size,weight,unit,speed in lanes:
        cx=x+55
        s.stream(text,38,y,210,src);s.pipe('M248 %s H%s V300'%(y+14,cx))
        s.silo(bin_,lvl,product,x,300,110,220)
        s.pipe('M%s 517 V560'%cx);s.weigher(cx,560,weigher,'Weigher' if weigher.startswith('MW') else 'Auger filler')
        s.pipe('M%s 594 V630'%cx);s.bagger(cx,630,bagger,size)
        s.pipe('M%s 740 V800'%cx)
        s.instrument(bagger.replace('BG','WI'),'WI',weight,unit,2 if unit=='kg' else 1,x+130,380)
        s.instrument(bagger.replace('BG','SI'),'SI',speed,'/min',1,x+130,440)
    s.conveyor(330,800,800,'CV804','Pack collection conveyor',label=(730,846));s.device('M-CV804','motor',310,850)
    s.pipe('M1130 810 H1160');s.box(1160,790,110,30,'CW801','Checkweigher')
    s.pipe('M1270 805 H1300');s.box(1300,770,70,60,'MD801','Metal detector','detector')
    s.pipe('M1370 805 H1420');s.box(1420,700,130,120,'PL801','Palletiser','palletiser')
    s.pipe('M1550 760 H1570');s.stream('To warehouse',1570,746,140)
    s.instrument('QI801','QI','rejects','%',2,1160,700)
    s.instrument('FQ801','FQ','pallets','/h',1,1560,640)
    s.trend('packsC',1240,180,280,70,'Rolled oats line (packs/min)','#626b75',62)
    s.trend('weightC',1240,320,280,70,'Rolled oats pack weight (g)','#626b75',500)
    s.trend('rejects',1240,460,280,70,'Checkweigher rejects (%)','#626b75',0)
    s.build()

def utilities():
    s=Scene('utilities')
    s.stream('Town water',38,96,150);s.pipe('M188 110 H230',WATER,1.7)
    s.vessel(230,80,70,120,'WT901','Softener');s.pipe('M300 140 H360',WATER,1.7)
    s.vessel(360,100,220,90,'FW901','Feedwater tank');s.pipe('M580 145 H780 V189',WATER,1.7)
    s.device('P901','pump',680,145,'drumLevel','%',0)
    s.boiler(740,180,300,150,'B901','Steam boiler');s.stream('Natural gas',38,330,150);s.pipe('M188 344 H660 V255 H700',GAS,1.7);s.device('FCV901','control',460,344,'gasFlow','Nm³/h',0)
    s.steam('M1000 189 V130 H1400');s.device('PCV901','control',1180,130,'headerPressure','bar',2)
    s.steam('M1400 130 V340')
    for y,text,target in [(130,'Steam to kilning','kiln'),(200,'Steam to Line 01','flaking'),(270,'Steam to Line 02','cutting'),(340,'Steam to Line 03','milling')]:
        s.steam('M1400 %s H1540'%y);s.stream(text,1540,y-14,170,target)
    s.instrument('LI902','LI','feedLevel','%',0,420,235)
    s.instrument('PI901','PI','boilerPressure','bar',1,1060,190)
    s.instrument('TI901','TI','steamTemp','°C',1,1060,260)
    s.instrument('LIC901','LI','drumLevel','%',1,820,360,colour='#a7eef0')
    s.instrument('FI902','FI','gasFlow','Nm³/h',0,300,380)
    s.instrument('FI901','FI','steamFlow','t/h',2,1250,160)
    s.instrument('PIC902','PI','headerPressure','bar',2,1250,230,colour='#ffe044')
    s.text(40,480,'COMPRESSED AIR',11,700,'start','#6d7270')
    for y,tag,run in [(520,'AC901',True),(720,'AC902',False)]:
        s.box(200,y,140,90,tag,'Compressor (duty)' if run else 'Compressor (standby)')
        s.device('M-'+tag,'motor',270,y-35,'compAmps' if run else '','A',1,standby=not run)
        s.pipe('M340 %s H420'%(y+45),AIR,1.7)
    s.pipe('M420 565 V765',AIR,1.7);s.pipe('M420 640 H520',AIR,1.7)
    s.vessel(520,520,80,220,'AR901','Air receiver');s.pipe('M600 640 H700',AIR,1.7)
    s.box(700,580,120,120,'AD901','Adsorption dryer');s.pipe('M820 640 H1540',AIR,1.7);s.stream('Compressed air to plant',1540,626,190)
    s.instrument('II901','II','compAmps','A',1,450,470)
    s.instrument('PI903','PI','airPressure','bar',2,1000,540,lead=640)
    s.instrument('TI903','TI','dewPoint','°C',1,860,720)
    s.trend('headerPressure',980,400,240,70,'Steam header (bar)','#626b75',3.5)
    s.trend('airPressure',1270,400,240,70,'Compressed air (bar)','#626b75',7.2)
    s.build()

def overview():
    s=Scene('overview')
    # Two rows instead of one: six stages side by side made the drawing so wide that it fit
    # a laptop viewport at about 68 %. Top row: receiving to kiln, with utilities feeding
    # steam; bottom row: the three lines and packing.
    x=[20+i*270 for i in range(5)];top,bottom=40,300
    place={'intake':(x[0],top),'cleaning':(x[1],top),'dehulling':(x[2],top),'kiln':(x[3],top),'utilities':(x[4],top),
           'flaking':(x[1],bottom),'cutting':(x[2],bottom),'milling':(x[3],bottom),'packing':(x[4],bottom)}
    def head(x0,y0,direction,colour=INK):
        tip={'right':'l-10 -6 v12','left':'l10 -6 v12','down':'l-6 -10 h12','up':'l-6 10 h12'}[direction]
        s.under.append('<path d="M%s %s %s Z" fill="%s"/>'%(x0,y0,tip,colour))
    mid=top+85
    for a in range(3):s.pipe('M%s %s H%s'%(x[a]+230,mid,x[a+1]),INK,2.2);head(x[a+1],mid,'right')
    manifold=top+170+45
    s.pipe('M%s %s V%s'%(x[3]+115,top+170,manifold),INK,2.2);s.pipe('M%s %s H%s'%(x[1]+115,manifold,x[3]+115),INK,2.2)
    for c in (1,2,3):s.pipe('M%s %s V%s'%(x[c]+115,manifold,bottom),INK,2.2);head(x[c]+115,bottom,'down')
    collector=bottom+170+35
    for c in (1,2,3):s.pipe('M%s %s V%s'%(x[c]+115,bottom+170,collector),INK,2.2)
    s.pipe('M%s %s H%s V%s'%(x[1]+115,collector,x[4]+115,bottom+170),INK,2.2);head(x[4]+115,bottom+170,'up')
    s.steam('M%s %s H%s'%(x[4],top+130,x[3]+230));head(x[3]+230,top+130,'left',STEAM)
    for col,y,title in ((0,top,'RECEIVING'),(2,top,'GROAT PROCESSING'),(4,top,'UTILITIES'),(1,bottom,'PRODUCTION LINES'),(4,bottom,'FINISHED GOODS')):
        s.text(x[col],y-14,title,10,700,'start','#6d7270')
    s.text(x[0],bottom+10,'Click a process area',13,400,'start','#5a5e5c');s.text(x[0],bottom+28,'to open its screen.',13,400,'start','#5a5e5c')
    s.pipe('M%s %s h40'%(x[0],bottom+50),INK,2.2);s.text(x[0]+50,bottom+54,'Product flow',12,anchor='start')
    s.steam('M%s %s h40'%(x[0],bottom+80));s.text(x[0]+50,bottom+84,'Steam',12,anchor='start')
    for key,(x0,y0) in place.items():
        s.parts.append(at(embed(key.title()+'Tile',TILE,{'tagPath':'%s/%s/Area'%(TAG_ROOT,key.title()),'route':ROUTE[key]}),x0,y0,230,170))
    s.build()


OVERVIEW_W,OVERVIEW_H=20+4*270+230+20,530
def page(name,title,subtitle,drawing,area=None,width=W,height=H):
    nav=[]
    if area:
        keys=[a[0] for a in AREAS];i=keys.index(area)
        nav.append(button('Overview','‹ Plant overview',page='/scada',classes='Demo/QuietButton'))
        if i>0:nav.append(button('Previous','‹ '+TITLE[keys[i-1]],page=ROUTE[keys[i-1]],classes='Demo/QuietButton'))
        if i<len(keys)-1:nav.append(button('Next',TITLE[keys[i+1]]+' ›',page=ROUTE[keys[i+1]],classes='Demo/QuietButton'))
    group=next((a[3] for a in AREAS if a[0]==area),'')
    for b in nav:b['props'].setdefault('style',{})['classes']='Demo/QuietButton Hmi/NavButton'
    header=flex('Header',[flex('Identity',[label('Eyebrow','OATMAKERS / SCADA'+(' / '+group.upper() if group else ''),'Demo/Eyebrow'),label('Title',title,'Demo/PageTitle')],grow=1),flex('Navigation',nav,'row','Hmi/Navigation'),theme_badge(label('Mode','SIMULATED FACTORY','Demo/DemoBadge'))],'row','Demo/PageHeader')
    pan=node('mustrysolutions.perspective.display.panzoomview','ProcessViewport',{
        'config':{'viewPath':drawing,'viewParams':[],'contentWidth':width,'contentHeight':height,'minZoom':0.2,'maxZoom':4,
                  'zoomStep':1.25,'wheelZoom':True,'doubleClickZoom':True,'showControls':True,'showMinimap':True,'showPoiList':False,
                  'flyToMs':250,'home':{'x':-1,'y':-1,'zoom':0}},
        'state':{'zoom':0,'center':{'x':0,'y':0},'target':''},'data':{'pois':[]},'style':{'classes':'Hmi/PanZoom','minHeight':'0px'}},basis='0px',grow=1)
    pan['position']['shrink']=1
    view(name,theme_root(flex('root',[header,pan],classes='Demo/Page Hmi/Page')),height=939)

def build_scada():
    # Templates used to be grouped by kind of view; they are now grouped per UDT.
    for old in ('Instrument','AreaState','Device','Trend','Silo','Tile','Detail'):
        if (V/HMI/old).exists():shutil.rmtree(V/HMI/old)
    if (V/'Popups/Faceplates').exists():shutil.rmtree(V/'Popups/Faceplates')
    components()
    for fn in (overview,intake,cleaning,dehulling,kiln,flaking,cutting,milling,packing,utilities):fn()
    equipment_templates()
    build_tags(AREA_TAGS)
    page('Pages/Scada/Overview','Plant overview','From truck intake to pallet: live status of every process area.',DRAWINGS+'Overview',width=OVERVIEW_W,height=OVERVIEW_H)
    for key,route,title,group,subtitle in AREAS:
        page(SCREENS+key.title(),title,subtitle,DRAWINGS+key.title(),key)
    return [(route,title,SCREENS+key.title()) for key,route,title,*_ in AREAS]


SCADA_CSS='''
.psc-Hmi\\/Page { background:#e6e6e6; color:#565957; overflow:hidden; width:100%; height:100%; font-family:Arial,sans-serif; }
.psc-Hmi\\/Navigation { gap:8px; align-items:center; flex-wrap:wrap; justify-content:flex-end; }
.psc-Hmi\\/Navigation { flex:0 1 auto !important; }
.psc-Hmi\\/NavButton { flex:0 0 auto !important; height:34px; padding:6px 12px; font-size:12px; white-space:nowrap; }
/* The page title is chrome, not process: same ink as every other page's title. */
.psc-Hmi\\/Page .psc-Demo\\/PageTitle { color:var(--demo-ink); }
.psc-Hmi\\/PanZoom.mustry-panzoom { border:0; border-radius:0; --pz-canvas:#e6e6e6; --pz-bg:#e6e6e6; --pz-accent:#565957; }
.psc-Hmi\\/PanZoom .mustry-pz-content { background:transparent; box-shadow:none; border:0; }
.psc-Hmi\\/Text { color:#555; font-family:Arial,sans-serif; white-space:nowrap; overflow:visible; pointer-events:none; text-shadow:0 0 2px #e6e6e6,0 0 2px #e6e6e6,0 0 3px #e6e6e6,0 0 4px #e6e6e6; }
.psc-Hmi\\/Tag { font-size:12px; font-weight:600; color:#555; align-items:center; line-height:16px; white-space:nowrap; pointer-events:none; }
.psc-Hmi\\/Title { font-size:10.5px; color:#777; align-items:center; line-height:14px; }
.psc-Hmi\\/InstrumentTag { font-family:Arial,sans-serif; font-size:13px; font-weight:600; color:#565957; align-items:flex-start; justify-content:flex-end; white-space:nowrap; pointer-events:none; }
.psc-Hmi\\/Shape { font-family:Arial,sans-serif; white-space:nowrap; justify-content:center; pointer-events:none; line-height:1; }
.psc-Hmi\\/LabelToggle { gap:4px; align-items:center; margin-right:8px; }
.psc-Hmi\\/DetailValue { font-size:28px; color:#444; }
.psc-Hmi\\/Faceplate { gap:12px; }
.psc-Hmi\\/FaceplateHeader { gap:2px; }
.psc-Hmi\\/TagPath { font-family:Menlo,Consolas,monospace; font-size:11px; color:#6d7270; }
.psc-Hmi\\/FaceplateValues { gap:12px; align-items:center; flex-wrap:wrap; }
.psc-Hmi\\/Chip { padding:3px 8px; border-radius:3px; color:#fff; font-size:11px; font-weight:700; letter-spacing:0.4px; }
.psc-Hmi\\/FaceplateSettings { gap:16px; flex-wrap:wrap; padding:10px 12px; background:rgba(63,90,115,0.06); border:1px solid #dde1e4; border-radius:4px; }
.psc-Hmi\\/FieldGroup { gap:4px; }
.psc-Hmi\\/Field { height:32px; font-size:13px; }
.psc-Hmi\\/ModeButtons { height:32px; font-size:12px; }
.psc-Hmi\\/FaceplateRanges { gap:6px; align-items:center; }
.psc-Hmi\\/RangeButton { flex:0 0 auto !important; height:30px; padding:4px 12px; font-size:12px; }
.psc-Hmi\\/ActionButton { flex:0 0 auto !important; height:32px; padding:4px 16px; font-size:12px; }
.psc-Hmi\\/ActionButton:disabled,.psc-Hmi\\/ActionButton.ia_button--disabled { opacity:0.45; box-shadow:none; cursor:default; }
.psc-Hmi\\/FaceplateActions { gap:8px; align-items:flex-end; align-self:flex-end; }
.psc-Hmi\\/Faceplate,.psc-Hmi\\/Faceplate .psc-Hmi\\/FaceplateSettings,.psc-Hmi\\/Faceplate .psc-Hmi\\/FaceplateRanges,.psc-Hmi\\/FieldGroup,.psc-Hmi\\/FaceplateActions,.psc-Hmi\\/ModeButtons,.psc-Hmi\\/Navigation,.psc-Hmi\\/HeaderDock,.psc-Hmi\\/LabelToggle { overflow:visible !important; }
.psc-Hmi\\/FaceplateRanges,.psc-Hmi\\/FaceplateSettings,.psc-Hmi\\/Navigation { padding-bottom:4px; }
.psc-Hmi\\/HeaderDock { height:100%; align-items:center; justify-content:space-between; padding:0 20px; background:#f4f5f5; border-bottom:1px solid #dde1e4; }
.psc-Hmi\\/HeaderWhere { font-size:11px; font-weight:700; letter-spacing:1.2px; color:#6d7270; }
.psc-Hmi\\/RangeActive { background:#3f5a73 !important; color:#fff !important; border-color:#3f5a73 !important; }
.psc-Demo\\/Menu { background:transparent; color:#d5dade; font-size:12px; }
.psc-Demo\\/Menu .menu-wrapper,.psc-Demo\\/Menu .wrapper-submenu { background:#2b3238 !important; height:100%; }
.psc-Demo\\/Menu .ia_menuTreeComponent__item { background:transparent; color:#d5dade; border:0; border-radius:4px; min-height:36px; padding:6px 10px !important; margin-bottom:2px; cursor:pointer; }
/* Perspective's theme fixes menu rows at 3rem; at that height the thirteen entries
   overflow a 900 px screen and Trends disappears under Settings. */
.psc-Demo\\/Menu .menu-wrapper .menu-item { height:36px !important; align-items:center; }
.psc-Demo\\/Menu .menu-item .label-icon { margin-top:0; display:flex; }
.psc-Demo\\/Menu .ia_menuTreeComponent__item:hover { background:#3d474f; }
.psc-Demo\\/Menu .ia_menuTreeComponent__item__text { color:#d5dade; font-size:12px; }
.psc-Demo\\/Menu .ia_menuTreeComponent__item__icon,.psc-Demo\\/Menu .ia_menuTreeComponent__item__navIcon { fill:#a6aeb4; color:#a6aeb4; }
.psc-Demo\\/Menu .ia_menuTreeComponent__header { background:transparent; color:#f2f4f5; font-size:12px; font-weight:700; letter-spacing:0.6px; border:0; border-bottom:1px solid #3d474f; padding:8px 10px; }
.psc-Demo\\/Menu .ia_menuTreeComponent__backAction { background:transparent; color:#a6aeb4; font-size:11px; border:0; padding:8px 10px; cursor:pointer; }
.psc-Demo\\/Menu .ia_menuTreeComponent__backAction:hover { color:#f2f4f5; }
.psc-Demo\\/Menu .ia_menuTreeComponent__header__icon,.psc-Demo\\/Menu .ia_menuTreeComponent__backAction svg { fill:#a6aeb4; }
.psc-Demo\\/Menu .psc-Demo\\/MenuActive { background:#3d474f; box-shadow:inset 3px 0 0 #c8902f; }
.psc-Demo\\/Menu .psc-Demo\\/MenuActive .ia_menuTreeComponent__item__text { color:#fff; font-weight:700; }
.psc-Demo\\/Menu .psc-Demo\\/MenuTrail .ia_menuTreeComponent__item__text { color:#fff; font-weight:700; }
'''
