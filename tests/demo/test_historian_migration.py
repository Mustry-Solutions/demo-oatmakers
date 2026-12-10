"""Migration 000007 moves the OatmakersHistory tables while the historian keeps writing them.

Seeds the layout of the TimescaleDB Historian 0.9.x in a disposable `_test` database,
keeps inserting history from another connection, and runs the migration with
golang-migrate the way the Deploy workflow does. Needs Docker and a TimescaleDB
container on a Docker network (the `postgres` service of docker-compose.yaml);
never the live demo.
"""
import os
import pathlib
import subprocess
import threading
import time
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONTAINER = os.environ.get('DEMO_TEST_CONTAINER', 'oatmakers-postgres')
MIGRATIONS = pathlib.Path(os.environ.get('MIGRATIONS_DIR', ROOT/'db-migration/migrate'))
MIGRATE_IMAGE = 'migrate/migrate:v4.17.1'
SECRETS = ROOT/'local-development/secrets'
USER = os.environ.get('POSTGRES_USER') or (SECRETS/'POSTGRES_USERNAME').read_text().strip()
PASSWORD = os.environ.get('POSTGRES_PASSWORD') or (SECRETS/'POSTGRES_PASSWORD').read_text().strip()
DB = 'oatmakers_historian_test'
PSQL = ['docker', 'exec', '-i', CONTAINER, 'psql', '-U', USER, '-X', '-tA']
# Enough history that the copy takes a while, as production's half a million rows did.
ROWS = 400000
WRITER_TAG = 1

def sql(text, db=DB):
    p = subprocess.run(PSQL+['-d', db, '-v', 'ON_ERROR_STOP=1'], input=text, text=True, capture_output=True)
    if p.returncode:
        raise AssertionError(p.stderr)
    return p.stdout.strip()

def check(ok, message):
    assert ok, message
    print('PASS', message, flush=True)

def migrate(*args):
    network = subprocess.check_output(['docker', 'inspect', CONTAINER, '--format',
                                       '{{range $k, $_ := .NetworkSettings.Networks}}{{$k}}{{end}}'], text=True).strip()
    q = lambda s: urllib.parse.quote(s, safe='')
    url = 'postgres://%s:%s@%s:5432/%s?sslmode=disable' % (q(USER), q(PASSWORD), CONTAINER, DB)
    cid = subprocess.check_output(['docker', 'create', '--network', network, MIGRATE_IMAGE,
                                   '-path=/migrations', '-database', url, *args], text=True).strip()
    try:
        subprocess.run(['docker', 'cp', str(MIGRATIONS)+'/.', cid+':/migrations/'], check=True, capture_output=True)
        return subprocess.run(['docker', 'start', '-a', cid], text=True, capture_output=True)
    finally:
        subprocess.run(['docker', 'rm', '-f', cid], capture_output=True)

class Writer(threading.Thread):
    """The historian: one autocommitted INSERT after another, in the 0.9.x layout."""
    def __init__(self):
        super().__init__(daemon=True)
        self.stop = threading.Event()
        self.process = subprocess.Popen(PSQL+['-d', DB, '-q'], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.PIPE, text=True)

    def run(self):
        n = 0
        while not self.stop.is_set():
            n += 1
            self.process.stdin.write("INSERT INTO tsdb_data (time, tag_id, value_double, value_string, quality) "
                                     "VALUES ((extract(epoch FROM clock_timestamp())*1000)::bigint, %d, %d, NULL, 192);\n" % (WRITER_TAG, n))
            self.process.stdin.flush()
            time.sleep(0.002)

    def finish(self):
        self.stop.set()
        self.join()
        self.process.stdin.close()
        return self.process.communicate(timeout=60)[1]

assert DB.endswith('_test')
sql('DROP DATABASE IF EXISTS '+DB, 'postgres')
sql('CREATE DATABASE '+DB, 'postgres')
writer = None
started = time.monotonic()
try:
    # The tables as the TimescaleDB Historian 0.9.10 creates them.
    sql("""
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TABLE tsdb_drv (id SERIAL PRIMARY KEY, gateway TEXT NOT NULL, provider TEXT, created TIMESTAMPTZ NOT NULL DEFAULT NOW());
CREATE TABLE tsdb_te (id SERIAL PRIMARY KEY, driver_id INTEGER NOT NULL REFERENCES tsdb_drv(id), tag_path TEXT NOT NULL,
    data_type SMALLINT NOT NULL DEFAULT 1, created TIMESTAMPTZ NOT NULL DEFAULT NOW(), retired TIMESTAMPTZ, metadata JSONB);
CREATE TABLE tsdb_data (time BIGINT NOT NULL, tag_id INTEGER NOT NULL, value_double DOUBLE PRECISION, value_string TEXT,
    quality SMALLINT NOT NULL DEFAULT 192);
SELECT create_hypertable('tsdb_data', 'time', chunk_time_interval => 604800000::bigint);
CREATE INDEX idx_tsdb_data_tag_time ON tsdb_data (tag_id, time DESC);
CREATE TABLE tsdb_annotations (id SERIAL PRIMARY KEY, annotation_id UUID NOT NULL, tag_id INTEGER NOT NULL REFERENCES tsdb_te(id),
    start_time TIMESTAMPTZ NOT NULL, end_time TIMESTAMPTZ, type TEXT, data TEXT, author TEXT, last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW());
CREATE INDEX idx_tsdb_annotations_tag_time ON tsdb_annotations (tag_id, start_time);
CREATE UNIQUE INDEX idx_tsdb_annotations_uuid ON tsdb_annotations (annotation_id);
INSERT INTO tsdb_drv (gateway, provider) VALUES ('gateway', 'OatmakersHistory');
INSERT INTO tsdb_te (driver_id, tag_path, data_type) VALUES
    (1, 'Line1/Rate', 1), (1, 'Line1/Count', 0), (1, 'Line1/State', 2), (1, 'Line1/Running', 4);
INSERT INTO tsdb_data (time, tag_id, value_double, value_string, quality)
SELECT (extract(epoch FROM now())*1000)::bigint - i*5000, 1 + i%%4, i,
       CASE i%%4 WHEN 2 THEN 'Running' WHEN 3 THEN 'true' END, 192
FROM generate_series(1, %d) i;
INSERT INTO tsdb_annotations (annotation_id, tag_id, start_time, type, data, author)
VALUES (gen_random_uuid(), 1, now(), 'note', 'Changeover', 'operator');
""" % ROWS)
    out = migrate('force', '6')
    assert out.returncode == 0, out.stderr

    writer = Writer()
    writer.start()
    while int(sql('SELECT count(*) FROM tsdb_data WHERE tag_id=%d' % WRITER_TAG)) <= ROWS//4 + 50:
        time.sleep(0.05)
    out = migrate('up')
    time.sleep(0.5)
    errors = writer.finish()
    writer = None
    if out.returncode:
        print(out.stderr[-600:])
        print('ledger:', migrate('version').stderr.strip(),
              '| historian_ts exists:', sql("SELECT to_regnamespace('historian_ts') IS NOT NULL"),
              '| tsdb_data layout:', sql("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns WHERE table_schema='public' AND table_name='tsdb_data'"))
    check(out.returncode == 0, 'migration 000007 succeeds while the historian keeps writing')
    check(migrate('version').stderr.strip() == '7', 'the ledger is at 7 and clean')
    old = int(sql('SELECT count(*) FROM tsdb_data_old'))
    check(old > ROWS + 50, 'the historian committed rows during the test (%d beyond the seed)' % (old - ROWS))
    missing = sql("""SELECT count(*) FROM tsdb_data_old o WHERE NOT EXISTS (
        SELECT 1 FROM tsdb_data n WHERE n.tagid = o.tag_id AND n.t_stamp = o.time
        AND n.dataintegrity = o.quality AND n.floatvalue IS NOT DISTINCT FROM CASE WHEN o.tag_id IN (2, 3, 4) THEN NULL ELSE o.value_double END)""")
    check(missing == '0' and int(sql('SELECT count(*) FROM tsdb_data')) == old,
          'every row in tsdb_data_old, including the historian\'s last, is in the new tsdb_data')
    check('column "time" of relation "tsdb_data" does not exist' in errors,
          'a write that waited for the migration met the new layout instead of landing in tsdb_data_old')
    check(sql('SELECT count(*) FROM tsdb_annotations_old') == '1' and sql("SELECT to_regclass('public.tsdb_annotations')") == '',
          'annotations are kept as tsdb_annotations_old and the name is free for the module')
    check(sql("SELECT count(*) FROM pg_namespace WHERE nspname IN ('historian_ts', 'historian_sql')") == '2',
          'both historian schemas exist')
    print('Historian migration checks completed in %.1fs' % (time.monotonic()-started), flush=True)
finally:
    if writer:
        writer.finish()
    sql('DROP DATABASE IF EXISTS '+DB+' WITH (FORCE)', 'postgres')
