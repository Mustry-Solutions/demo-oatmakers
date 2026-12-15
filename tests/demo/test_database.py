"""Integration checks against a disposable PostgreSQL database, never the live demo."""
import json
import os
import pathlib
import subprocess
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]


def stack_name():
    """The compose project, like scripts/lib.sh: environment, then .env, then the default."""
    if os.environ.get('COMPOSE_PROJECT_NAME'):
        return os.environ['COMPOSE_PROJECT_NAME']
    env = ROOT / '.env'
    for line in env.read_text().splitlines() if env.exists() else []:
        key, _, value = line.strip().partition('=')
        if key == 'COMPOSE_PROJECT_NAME' and value.strip('"\''):
            return value.strip('"\'')
    return 'oatmakers'


CONTAINER = os.environ.get('DEMO_TEST_CONTAINER', stack_name() + '-postgres')
DB = 'oatmakers_demo_test'
PREFIX = ['docker','exec','-i',CONTAINER,'psql','-U','ignition'] if CONTAINER else ['psql','-U',os.environ.get('PGUSER','ignition')]

def sql(text, db=DB, expected=True):
    p = subprocess.run(PREFIX+['-d',db,'-X','-tA','-v','ON_ERROR_STOP=1'],input=text,text=True,capture_output=True)
    if expected and p.returncode:
        raise AssertionError(p.stderr)
    return p.stdout.strip() if expected else p.returncode

def value(text):
    return json.loads(sql(text))

def check(ok, message):
    assert ok, message
    print('PASS',message,flush=True)

# The name guard keeps time-travel fixtures away from the production database.
assert DB.endswith('_test')
sql('DROP DATABASE IF EXISTS '+DB, 'postgres')
sql('CREATE DATABASE '+DB, 'postgres')
started=time.monotonic()
try:
    for p in sorted((ROOT/'db-migration/migrate').glob('*.up.sql')):
        sql('BEGIN;\n'+p.read_text()+'\nCOMMIT;')
    health=value('SELECT oat_demo.health()')
    check(health['ok'] and health['lineCount']==3,'initial history is fresh and covers all lines')
    # 90 days of minutes for three lines, plus the extra hour of a window that crosses the end of summer time.
    check(380000 <= health['sampleCount'] <= 388983,'history volume is bounded to three months')
    check(value("SELECT oat_demo.tick((SELECT last_tick FROM oat_demo.runtime))")['inserted']==0,'same-timestamp tick is idempotent')
    check(sql('SELECT count(*) FROM oat_demo.sample WHERE good_kg>total_kg OR good_kg<0 OR total_kg<0')=='0','production and quality quantities remain consistent')
    for scene,line,state in [('stoppage',1,'Stopped'),('quality',2,'Quality hold'),('recovery',1,'Recovering')]:
        d=value("SELECT oat_demo.snapshot('%s','day',%d)"%(scene,line))
        check(d['lines'][0]['state']==state,'replay '+scene+' selects recorded '+state+' state')
        check(bool(d['trend']) and bool(d['orders']) and bool(d['quality']),'replay '+scene+' has trends, batches and quality records')
    for period,count in [('shift',30),('day',20),('week',40),('month',25)]:
        d=value("SELECT oat_demo.snapshot('live','%s',0)"%period)
        check(len(d['trend'])>=count,period+' has populated historical buckets')
        oee=float(d['metrics'][1]['value']); calc=d['availability']*d['performance']*d['yield']/10000
        check(abs(oee-calc)<0.2,period+' OEE reconciles with its factors')
    d=value("SELECT oat_demo.snapshot('live','day',0)")
    selected=d['orders'][3]['reference']
    b=value("SELECT oat_demo.snapshot('live','day',0,'%s')->'selectedBatch'"%selected)
    check(b['reference']==selected,'batch drill-down preserves the selected record')
    check(sql("SELECT oat_demo.snapshot('invalid','day',0)",expected=False)!=0,'invalid scenario is rejected')
    check(sql("SELECT oat_demo.tick(now()-interval '1 day')",expected=False)!=0,'clock regression cannot rewind or delete current history')
    check(not value("SELECT oat_demo.health(now()-interval '1 hour')")['ok'],'health detects a regressed clock instead of reporting future data as fresh')
    # Visitor records: each visitor's own versions of the starting records.
    sql("""SELECT oat_demo.save_visitor_record('device:a','calendar','job-1','{"title":"Mine"}');
           SELECT oat_demo.save_visitor_record('device:a','calendar','job-1','{"title":"Mine, changed"}');
           SELECT oat_demo.save_visitor_record('device:a','schedule','Always','{}',true);
           SELECT oat_demo.save_visitor_record('device:b','calendar','job-1','{"title":"Theirs"}');""")
    mine=value("SELECT oat_demo.visitor_records('device:a','calendar')")
    check(len(mine)==1 and mine[0]['body']['title']=='Mine, changed','a visitor record is saved once and replaced by its next version')
    check(value("SELECT oat_demo.visitor_records('device:b','calendar')")[0]['body']['title']=='Theirs','visitors never read each other\'s records')
    check(value("SELECT oat_demo.visitor_records('device:a','schedule')")[0]['deleted'] is True,'a deleted starting record is kept as a deleted row')
    check(sql("SELECT oat_demo.save_visitor_record('device:a','password','x','{}')",expected=False)!=0,'an unknown kind of record is refused')
    check(sql("SELECT oat_demo.save_visitor_record('device:a','handover','big',jsonb_build_object('content',repeat('x',40000)))",expected=False)!=0,'a record over 32 kB is refused')
    sql("INSERT INTO oat_demo.visitor_record(visitor,kind,id) SELECT 'device:full','calendar','n'||n FROM generate_series(1,300) n")
    check(sql("SELECT oat_demo.save_visitor_record('device:full','calendar','one-more','{}')",expected=False)!=0,'a visitor keeps at most 300 records')
    check(sql("SELECT oat_demo.save_visitor_record('device:full','calendar','n1','{}')",expected=False)==0,'a full visitor can still change a record it has')
    sql("INSERT INTO oat_demo.visitor_record(visitor,kind,id,body) SELECT 'device:heavy','handover','n'||n,jsonb_build_object('content',repeat('x',30000)) FROM generate_series(1,34) n")
    check(sql("SELECT oat_demo.save_visitor_record('device:heavy','handover','n35',jsonb_build_object('content',repeat('x',30000)))",expected=False)!=0,'a visitor keeps at most 1 MB')
    sql("INSERT INTO oat_demo.visitor_record(visitor,kind,id,updated_at) SELECT 'device:crowd'||n,'calendar','one',now()-interval '1 day'-n*interval '1 second' FROM generate_series(1,5000) n")
    sql("SELECT oat_demo.save_visitor_record('device:new','calendar','fresh','{}')")
    check(sql('SELECT count(*) FROM oat_demo.visitor_record')=='5000' and sql("SELECT count(*) FROM oat_demo.visitor_record WHERE visitor IN ('device:new','device:b','device:crowd1')")=='3' and sql("SELECT count(*) FROM oat_demo.visitor_record WHERE visitor='device:crowd5000'")=='0','the table holds 5,000 records at most, and the least recently changed go first')
    sql("DELETE FROM oat_demo.visitor_record WHERE visitor LIKE 'device:crowd%' OR visitor IN ('device:heavy','device:new')")
    check(sql("SELECT oat_demo.reset_visitor_records('device:a','calendar','job-1')")=='1' and sql("SELECT oat_demo.reset_visitor_records('device:a')")=='1','reset removes one record, or all of a visitor')
    sql("UPDATE oat_demo.visitor_record SET updated_at=now()-interval '31 days' WHERE visitor='device:full' AND id<>'n1'; UPDATE oat_demo.runtime SET last_tick=now();")
    check(sql("SELECT count(*) FROM oat_demo.visitor_record WHERE visitor='device:full'")=='1' and sql("SELECT count(*) FROM oat_demo.visitor_record WHERE visitor='device:b'")=='1','visitor records are pruned 30 days after their last change')
    sql('TRUNCATE oat_demo.visitor_record')
    record="SELECT oat_demo.record_notification('%s',%d,'event-1','6 alarms','Kiln/FN401','Critical',6,'shift.lead','token-%s')"
    check([sql(record%('control-room',503,n)) for n in 'abc']==['1','2','3'] and sql(record%('on-call',200,'d'))=='1','a notification attempt is numbered per channel and alarm event')
    check(sql("SELECT string_agg(coalesce(ack_token,'-'),' ' ORDER BY id) FROM oat_demo.notification")=='- - - token-d','only a delivered notification keeps its acknowledgement token')
    check(sql("SELECT oat_demo.record_notification('teams',200,'e','s','p','High',1,'r','t')",expected=False)!=0,'an unknown channel is refused')
    sql("INSERT INTO oat_demo.notification(channel,answered,attempt,event_id,summary) SELECT 'on-call',200,1,'bulk','old' FROM generate_series(1,500)")
    sql(record%('on-call',200,'e'))
    check(sql('SELECT count(*) FROM oat_demo.notification')=='400' and sql("SELECT count(*) FROM oat_demo.notification WHERE ack_token='token-e'")=='1','the newest 400 notification attempts are kept')
    sql('TRUNCATE oat_demo.notification')
    # The Secrets scene: the stand-in ERP and the audit trail of the Mustry Secrets module.
    a,b,c=('a'*64,'b'*64,'c'*64)
    check(sql("SELECT * FROM oat_demo.erp_sign_in('%s')"%a)=='f||f','an ERP that has issued no key accepts none')
    sql("SELECT oat_demo.erp_issue_key(1,'%s')"%a)
    check(sql("SELECT * FROM oat_demo.erp_sign_in('%s')"%a)=='t|1|t' and sql("SELECT * FROM oat_demo.erp_sign_in('%s')"%b)=='f||f','the ERP accepts its newest key and no other')
    sql("SELECT oat_demo.erp_issue_key(2,'%s')"%b)
    check(sql("SELECT * FROM oat_demo.erp_sign_in('%s')"%a)=='t|1|f' and sql("SELECT * FROM oat_demo.erp_sign_in('%s')"%b)=='t|2|t','after a rotation the previous key is still accepted')
    sql("UPDATE oat_demo.erp_key SET issued_at=now()-interval '61 seconds' WHERE vault_version=2")
    check(sql("SELECT * FROM oat_demo.erp_sign_in('%s')"%a)=='f|1|f' and sql("SELECT * FROM oat_demo.erp_sign_in('%s')"%b)=='t|2|t','but only for a minute')
    sql("SELECT oat_demo.erp_issue_key(3,'%s')"%c)
    check(sql("SELECT * FROM oat_demo.erp_sign_in('%s')"%a)=='f|1|f','and never the key before that')
    check(sql("SELECT oat_demo.erp_issue_key(4,'the key itself')",expected=False)!=0,'the ERP stores a SHA-256, nothing that could be a key')
    sql("SELECT oat_demo.erp_issue_key(n,md5(n::text)||md5(n::text)) FROM generate_series(5,20) n")
    check(sql('SELECT count(*), min(vault_version) FROM oat_demo.erp_key')=='5|16','the ERP keeps its newest five keys')
    sql("INSERT INTO oat_demo.secret_audit(event_timestamp,actor,actor_host,action,action_target,action_value,status_code,originating_system,originating_context) SELECT now(),'gateway','gateway','secret-read','Test:erp-api-key','v'||n,0,'Mustry Secrets',1 FROM generate_series(1,700) n")
    sql('SELECT oat_demo.trim_secret_audit()')
    # A running gateway may add its own records meanwhile, so look at the test's own: the oldest went, the newest stayed.
    check(sql("SELECT count(*)<=600, bool_or(action_value='v700' AND action_target='Test:erp-api-key'), bool_or(action_value='v100' AND action_target='Test:erp-api-key') FROM oat_demo.secret_audit")=='t|t|f','the newest 600 audit records are kept')
    sql('TRUNCATE oat_demo.erp_key, oat_demo.secret_audit')
    # The AMQP scene: what the ERP sent and what the plant took from the queue (migration 000011).
    first=sql("SELECT row_to_json(o) FROM oat_demo.erp_order_create('visitor') o")
    order=json.loads(first)
    check(order['order_no']==100001 and order['product'] in ('Rolled oats','Steel-cut oats','Oat flour') and order['quantity_kg']%600==0 and 600<=order['quantity_kg']<=4800,'an ERP order is generated: the next number, a product of the plant and whole pallets')
    check(sql("SELECT oat_demo.erp_order_create('someone')",expected=False)!=0,'an order from an unknown source is refused')
    receive="SELECT oat_demo.plant_order_receive(%d,'Rolled oats',1200)"
    check([sql(receive%100001),sql(receive%100001)]==['1','2'] and sql('SELECT count(*) FROM oat_demo.plant_order')=='1','an order the broker delivers twice is stored once and counted twice')
    check(sql("SELECT oat_demo.plant_order_receive(5,'Muesli',1200)",expected=False)!=0,'an order of a product the plant does not make is refused')
    sql("SELECT oat_demo.erp_order_create('schedule') FROM generate_series(1,150)")
    sql("SELECT oat_demo.plant_order_receive(n,'Oat flour',600) FROM generate_series(100002,100151) n")
    check(sql('SELECT count(*) FROM oat_demo.erp_order_sent')=='100' and sql('SELECT count(*) FROM oat_demo.plant_order')=='100' and sql('SELECT min(order_no) FROM oat_demo.plant_order')=='100052','both lists keep the newest 100 orders')
    sql('TRUNCATE oat_demo.erp_order_sent, oat_demo.plant_order')
    live=value('SELECT oat_demo.health_live()')
    check(live['ok'] and 64000<live['liveSampleCount']<=64800,'one-second telemetry is fresh and bounded to 6 hours')
    check(live['liveIntervalSeconds']==1 and live['liveRetentionHours']==6,'health reports the one-second grid the screens poll at')
    check(value('SELECT oat_demo.tick_live((SELECT last_tick FROM oat_demo.live_runtime))')['inserted']==0,'fine telemetry ticks are idempotent')
    check(sql("WITH minute AS (SELECT date_trunc('minute',at) t FROM oat_demo.live_sample WHERE line_id=1 AND state='Running' AND at<now()-interval '1 minute' ORDER BY at DESC LIMIT 1) SELECT count(DISTINCT total_kg)>1 FROM oat_demo.live_sample,minute WHERE line_id=1 AND at>=t AND at<t+interval '1 minute'")=='t','production rates visibly change within a minute')
    check(sql("WITH fine AS (SELECT sum(total_kg) kg FROM generate_series(date_trunc('minute',now()),date_trunc('minute',now())+interval '59 seconds',interval '1 second') t CROSS JOIN LATERAL oat_demo.measure_live(t,1)) SELECT abs(fine.kg-m.total_kg)<0.00001 FROM fine CROSS JOIN oat_demo.measure(date_trunc('minute',now()),1) m")=='t','fine production quantities reconcile with minute history')
    check(sql("SELECT count(*) FROM oat_demo.live_sample WHERE good_kg>total_kg OR good_kg<0 OR total_kg<0 OR energy_kwh<0")=='0','fine production and energy remain physically consistent')
    check(sql("SELECT oat_demo.tick_live(now()-interval '1 day')",expected=False)!=0,'fine clock regression cannot overwrite current samples')
    for days,metric in [(1,'rate'),(7,'temperature'),(30,'power'),(89,'moisture')]:
        query="SELECT oat_demo.history_range((extract(epoch FROM now()-interval '%s days')*1000)::bigint,(extract(epoch FROM now())*1000)::bigint,2,'%s')"%(days,metric)
        history=value(query)
        check(0<len(history['points'])<=901,str(days)+'-day '+metric+' history is populated and downsampled')
        check(all(p['line1'] is None and p['line3'] is None and p['line2'] is not None for p in history['points']),'history line filter is exact for '+metric)
    bounds="(extract(epoch FROM now()-interval '10 days')*1000)::bigint,(extract(epoch FROM now()-interval '9 days')*1000)::bigint"
    history=value('SELECT oat_demo.history_range('+bounds+",1,'pressure')")
    check(history['points'] and history['points'][0]['ts']>=history['startEpochMs'],'a manually selected historical window returns recorded points from that window')
    batches=value('SELECT oat_demo.batches_range('+bounds+',1)')
    check(len(batches)>0 and all(b['lineNumber']==1 for b in batches),'planning and quality can inspect an older arbitrary date range')
    detail=value("SELECT oat_demo.batch_detail('%s')"%batches[0]['reference'])
    check(detail['available'] and detail['reference']==batches[0]['reference'],'batch popup resolves historical references outside the old three-day window')
    check(sql("SELECT oat_demo.history_range(1,9999999999999,0,'invalid')",expected=False)!=0,'invalid history measurements are rejected')

    # The board has to look like a factory, not a ruled sheet: the lines must not
    # share start times, batches must not all be the same length, there must be
    # real gaps between them, and the stops in the telemetry must reach the board.
    window="(extract(epoch FROM now()-interval '24 hours')*1000)::bigint,(extract(epoch FROM now()+interval '12 hours')*1000)::bigint"
    plan=value('SELECT oat_demo.batches_range('+window+',0)')
    starts={}
    for b in plan:
        starts.setdefault(b['lineNumber'],[]).append((b['startEpochMs'],b['endEpochMs'],b['plannedMinutes']))
    check(len(starts)==3,'every line appears on the board')
    check(len({tuple(sorted(s for s,_,_ in v)) for v in starts.values()})==3,'no two lines run the same start times')
    check(len({m for v in starts.values() for _,_,m in v})>1,'batches are not all the same length')
    gaps=[]
    for runs in starts.values():
        runs.sort()
        gaps += [runs[i+1][0]-runs[i][1] for i in range(len(runs)-1)]
    check(gaps and all(g>0 for g in gaps),'every line has a real gap between consecutive batches')
    check(any(g>=30*60*1000 for g in gaps),'at least one gap is a full changeover or CIP window')
    board=value('SELECT oat_demo.timeline_range('+window+',0)')
    stops=[e for e in board if e.get('isDowntime')]
    check(len(board)>len(plan) and stops,'the board carries downtime alongside the planned batches')
    check({e['category'] for e in stops} & {'stop','quality','changeover'},'downtime is categorised for the timeline legend')
    check(all(e['endEpochMs']>e['startEpochMs'] for e in board),'no board entry ends before it starts')
    check(sql('SELECT oat_demo.timeline_range(1,9999999999999,0)',expected=False)!=0,'an unbounded planning window is rejected')
    detail=value("SELECT oat_demo.batch_detail('%s')"%plan[0]['reference'])
    check(detail['available'],'a batch from the varied plan still resolves to a popup record')
    completed=sql("SELECT reference FROM oat_demo.plan_batches(now()-interval '2 days',now(),0) WHERE ends<=now() ORDER BY ends DESC LIMIT 1")
    unfinished=sql("SELECT reference FROM oat_demo.plan_batches(now(),now()+interval '1 day',0) WHERE ends>now() LIMIT 1")
    call="SELECT oat_demo.record_batch_output('11111111-1111-1111-1111-111111111111','%s',1250.5,50)"%completed
    output=value(call)
    check(output['created'] and float(output['quantity_kg'])==1250.5 and output['bags']==50,'completed batch output is saved with actual quantities')
    check(output['product'] in ('Rolled oats','Steel-cut oats','Oat flour'),'output product comes from the selected batch')
    check(not value(call)['created'] and sql('SELECT count(*) FROM oat_demo.batch_output')=='1','repeated submission records output once')
    check(sql("SELECT oat_demo.record_batch_output('22222222-2222-2222-2222-222222222222','%s',1400,50)"%completed,expected=False)!=0,'a second quantity cannot overwrite recorded batch output')
    check(sql("SELECT oat_demo.record_batch_output('22222222-2222-2222-2222-222222222222','%s',100,4)"%unfinished,expected=False)!=0,'unfinished batches cannot receive a completed-output record')
    check(sql("SELECT oat_demo.record_batch_output('22222222-2222-2222-2222-222222222222','missing',100,4)",expected=False)!=0,'unknown batch references are rejected')
    check(sql("SELECT oat_demo.record_batch_output('22222222-2222-2222-2222-222222222222','%s',-1,4)"%completed,expected=False)!=0,'negative output is rejected by the database')
    bulk=sql("SELECT reference FROM oat_demo.plan_batches(now()-interval '2 days',now(),0) WHERE ends<=now() AND reference<>'%s' ORDER BY ends DESC LIMIT 1"%completed)
    check(value("SELECT oat_demo.record_batch_output('33333333-3333-3333-3333-333333333333','%s',800,0)"%bulk)['created'],'bulk output can be recorded with zero bags')
    # Keep one minute absent to test a real outage catch-up from a committed watermark.
    count=int(sql('SELECT count(*) FROM oat_demo.sample'))
    future="(SELECT last_tick+interval '21 days' FROM oat_demo.runtime)"
    sql('SELECT oat_demo.tick('+future+')')
    h=value('SELECT oat_demo.health((SELECT last_tick FROM oat_demo.runtime))')
    # Calendar-day intervals can include a DST transition in Europe/Brussels.
    maximum=int(sql("SELECT ceil(extract(epoch FROM last_tick-greatest(last_tick-interval '90 days',last_tick-interval '3 months'))/60)::bigint*3+3 FROM oat_demo.runtime"))
    check(h['ok'] and h['sampleCount']<=maximum,'three-week unattended jump catches up and retains a bounded window')
    sql('SELECT oat_demo.tick_live((SELECT last_tick FROM oat_demo.runtime))')
    fine=value('SELECT oat_demo.health_live((SELECT last_tick FROM oat_demo.live_runtime))')
    check(fine['ok'] and fine['liveSampleCount']<=64800,'fine telemetry catches up after three weeks and retains only 6 hours')
    check(sql("SELECT count(*) FROM oat_demo.sample WHERE at<(SELECT greatest(last_tick-interval '90 days',last_tick-interval '3 months') FROM oat_demo.runtime)")=='0','no samples exceed either retention limit')
    sql("INSERT INTO oat_demo.operator_order VALUES('00000000-0000-0000-0000-000000000001',now()-interval '100 days','OLD','Rolled oats',100,4,'Trial','Operator demo')")
    sql("INSERT INTO oat_demo.inspection VALUES('OLD',now()-interval '100 days','Released',11.5,82.0)")
    sql("SELECT oat_demo.tick((SELECT last_tick+interval '121 days' FROM oat_demo.runtime))")
    check(sql("SELECT count(*) FROM oat_demo.operator_order WHERE reference='OLD'")=='0','retention also prunes old operator demo requests')
    check(sql("SELECT count(*) FROM oat_demo.inspection WHERE batch_reference='OLD'")=='0','retention prunes old inspections')
    check(sql('SELECT count(*) FROM oat_demo.batch_output')=='0','retention prunes recorded output after a four-month outage')
    h=value('SELECT oat_demo.health((SELECT last_tick FROM oat_demo.runtime))')
    maximum=int(sql("SELECT ceil(extract(epoch FROM last_tick-greatest(last_tick-interval '90 days',last_tick-interval '3 months'))/60)::bigint*3+3 FROM oat_demo.runtime"))
    check(h['ok'] and h['sampleCount']<=maximum,'four-month outage regenerates only the retained history')
    sql('SELECT oat_demo.tick_live((SELECT last_tick FROM oat_demo.runtime))')
    check(value('SELECT oat_demo.health_live((SELECT last_tick FROM oat_demo.live_runtime))')['ok'],'both history resolutions recover after a four-month outage')
    # Test the shortest calendar quarter across February.
    sql('TRUNCATE oat_demo.sample; UPDATE oat_demo.runtime SET last_tick=NULL,watermark=NULL;')
    sql("SELECT oat_demo.tick('2027-05-01T12:00:00Z')")
    check(sql("SELECT count(*) FROM oat_demo.sample WHERE at<'2027-02-01T12:00:00Z'")=='0','three-calendar-month retention also holds across February')
    before=sql('SELECT count(*) FROM oat_demo.sample')
    # A second worker must skip rather than generate concurrently.
    process=subprocess.Popen(PREFIX+['-d',DB,'-X','-tA'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    process.stdin.write('BEGIN; SELECT pg_advisory_xact_lock(70831901); SELECT 1; SELECT pg_sleep(2); COMMIT;\n');process.stdin.close()
    process.stdout.readline();process.stdout.readline();process.stdout.readline()
    check(value("SELECT oat_demo.tick('2027-05-01T12:01:00Z')").get('busy') is True,'overlapping continuity workers are excluded by the database lock')
    process.wait(timeout=10)
    check(sql('SELECT count(*) FROM oat_demo.sample')==before,'a skipped worker does not alter history')
    print('Integration checks completed in %.1fs'%(time.monotonic()-started),flush=True)
finally:
    sql('DROP DATABASE IF EXISTS '+DB, 'postgres')
