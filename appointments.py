"""Fictional SQLite appointment workflows; no medical or model-generated actions."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import json
import re
import sqlite3
import uuid
import scenario
from data.appointment_database import DB_PATH, connection, transaction
from data.patient_profiles import ProfileError, initialise_profiles, verified_patient

ROOT = Path(__file__).resolve().parent
MY_TIME = timezone(timedelta(hours=8))
DEMO_PATIENTS = {f'P{i:03d}': f'Pesakit Demo {i:02d}' for i in range(1, 6)}
TYPES = {'new': 'Konsultasi baharu', 'followup': 'Susulan'}
SCHEMA_VERSION = 'appointments-1.0'

class AppointmentError(ValueError):
    pass

def now():
    return datetime.now(MY_TIME)

def timestamp():
    return now().isoformat(timespec='seconds')

def database_scenario(conn):
    row=conn.execute("SELECT value FROM metadata WHERE key='scenario_snapshot'").fetchone()
    return json.loads(row['value']) if row else {}


def slot_permitted(slot, data):
    if not scenario.is_derm(data):return date.fromisoformat(slot['slot_date']).weekday()<5
    day=date.fromisoformat(slot['slot_date'])
    if day>now().date()+timedelta(days=data['appointment_settings']['horizon_days']):return False
    cal=data.get('calendar_snapshot') or scenario.calendar(data)
    if not scenario.calendar_allows(day,data,cal):return False
    hours=data['hours'].get(scenario.DAY_KEYS[day.weekday()])
    if not hours:return False
    doctor=next((d for d in data['specialists'] if d['id']==slot['specialist_id']),None)
    if not doctor:return False
    def minutes(t):return int(t[:2])*60+int(t[3:])
    start=minutes(slot['slot_time']);duration=data['appointment_settings']['slot_minutes']
    if start<minutes(hours['open']) or start+duration>minutes(hours['close']):return False
    lunch=data['appointment_settings']['lunch']
    if day.weekday()<5 and start<minutes(lunch['end']) and start+duration>minutes(lunch['start']):return False
    for entry in doctor['roster']:
        if day.weekday() in entry['weekdays']:
            for a,b in entry['sessions']:
                left,right=minutes(a),minutes(b)
                if left<=start and start+duration<=right and (start-left)%duration==0:return True
    return False

def initialise(path=DB_PATH, seed_day=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    start = seed_day or now().date()
    data=scenario.load()
    derm=scenario.is_derm(data)
    if derm:
        # Snapshot the reviewed calendar with the schedule for reproducible slot checks.
        data={**data,'calendar_snapshot':scenario.calendar(data)}
        doctors=data['specialists'];days=data['appointment_settings']['horizon_days']
        interval=data['appointment_settings']['slot_minutes']
        if type(interval) is not int or not 5<=interval<=120 or type(days) is not int or not 1<=days<=90:
            raise AppointmentError('Tetapan slot atau tempoh tempahan tidak sah.')
    else:
        doctors=[{'id':'S001','name':'Dr. Ahmad (rekaan)','specialty':'Pakar mata'}, {'id':'S002','name':'Dr. Aina (rekaan)','specialty':'Pakar mata'}];days=30;interval=60
    with connection(path) as conn:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.executescript('''
        CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS specialists(
          specialist_id TEXT PRIMARY KEY, name TEXT NOT NULL, specialty TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS patients(
          patient_id TEXT PRIMARY KEY, alias TEXT NOT NULL, contact_number TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS slots(
          slot_id TEXT PRIMARY KEY, specialist_id TEXT NOT NULL REFERENCES specialists,
          slot_date TEXT NOT NULL, slot_time TEXT NOT NULL,
          UNIQUE(specialist_id,slot_date,slot_time));
        CREATE TABLE IF NOT EXISTS appointments(
          appointment_id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients,
          slot_id TEXT NOT NULL REFERENCES slots, appointment_type TEXT NOT NULL CHECK(appointment_type IN ('new','followup')),
          status TEXT NOT NULL CHECK(status IN ('confirmed','cancelled')),
          version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE UNIQUE INDEX IF NOT EXISTS one_confirmed_booking_per_slot
          ON appointments(slot_id) WHERE status='confirmed';
        CREATE TABLE IF NOT EXISTS pending_actions(
          token TEXT PRIMARY KEY, operation TEXT NOT NULL, payload TEXT NOT NULL,
          expires_at TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending', result TEXT);
        CREATE TABLE IF NOT EXISTS events(
          event_id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL,
          operation TEXT NOT NULL, outcome TEXT NOT NULL, appointment_id TEXT,
          before_json TEXT, after_json TEXT, message TEXT NOT NULL);
        ''')
        with transaction(conn):
            version = conn.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone()
            if version and version['value'] != SCHEMA_VERSION:
                raise RuntimeError('Unsupported appointment database version')
            conn.execute("INSERT OR IGNORE INTO metadata VALUES('schema_version',?)", (SCHEMA_VERSION,))
            for doctor in doctors:
                existing=conn.execute('SELECT name FROM specialists WHERE specialist_id=?',(doctor['id'],)).fetchone()
                if existing and existing['name']!=doctor['name']:
                    raise AppointmentError('Nama pakar bagi ID sedia ada telah berubah. Gunakan ID pakar baharu atau migrasi yang disemak supaya sejarah tempahan kekal tepat.')
            conn.execute("INSERT INTO metadata VALUES('scenario_snapshot',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(data,ensure_ascii=False),))
            conn.executemany('INSERT OR IGNORE INTO specialists VALUES(?,?,?)', [(d['id'],d['name'],d['specialty']) for d in doctors])
            conn.executemany('INSERT OR IGNORE INTO patients VALUES(?,?,?)', [(pid, alias, '012-0000000') for pid, alias in DEMO_PATIENTS.items()])
            initialise_profiles(conn, DEMO_PATIENTS)
            for offset in range(days+1):
                day = start + timedelta(days=offset)
                for doctor in doctors:
                    sid=doctor['id']
                    if derm:
                        starts=set()
                        for entry in doctor['roster']:
                            if day.weekday() in entry['weekdays']:
                                for left,right in entry['sessions']:
                                    a=int(left[:2])*60+int(left[3:]);b=int(right[:2])*60+int(right[3:])
                                    starts.update(range(a,b-interval+1,interval))
                        times=[f'{minute//60:02d}:{minute%60:02d}' for minute in sorted(starts)]
                    else:times=[f'{hour:02d}:00' for hour in (9,10,11,14,15,16)]
                    for value in times:
                        slot={'specialist_id':sid,'slot_date':day.isoformat(),'slot_time':value}
                        if not slot_permitted(slot,data):continue
                        slot_id=sid+'-'+day.strftime('%Y%m%d')+'-'+value.replace(':','')
                        conn.execute('INSERT OR IGNORE INTO slots VALUES(?,?,?,?)',(slot_id,sid,day.isoformat(),value))

def catalog(path=DB_PATH):
    with connection(path) as conn:
        data=database_scenario(conn)
        doctors=[dict(r) for r in conn.execute('SELECT * FROM specialists ORDER BY specialist_id')]
        if scenario.is_derm(data):doctors=[r for r in doctors if r['specialist_id'] in {d['id'] for d in data['specialists']}]
        return {'specialists': doctors,
                'patients': [dict(r) for r in conn.execute('SELECT patient_id,alias FROM patients ORDER BY patient_id') if r['patient_id'] in DEMO_PATIENTS],
                'types': TYPES, 'timezone': 'Asia/Kuala_Lumpur', 'schema_version': SCHEMA_VERSION,
                'scenario_version':data.get('version','legacy'),'calendar_coverage_end':data.get('calendar_snapshot',{}).get('coverage_end','')}

SLOT_QUERY = '''SELECT s.*, d.name AS specialist_name, d.specialty,
 EXISTS(SELECT 1 FROM appointments a WHERE a.slot_id=s.slot_id AND a.status='confirmed') AS occupied
 FROM slots s JOIN specialists d ON d.specialist_id=s.specialist_id'''
APPOINTMENT_QUERY = '''SELECT a.*, p.alias AS patient_alias, p.contact_number,
 s.specialist_id, s.slot_date, s.slot_time, d.name AS specialist_name, d.specialty
 FROM appointments a JOIN patients p ON p.patient_id=a.patient_id
 JOIN slots s ON s.slot_id=a.slot_id JOIN specialists d ON d.specialist_id=s.specialist_id'''

def future_slot(slot):
    return datetime.fromisoformat(slot['slot_date']+'T'+slot['slot_time']).replace(tzinfo=MY_TIME) > now()

def available_slots(specialist_id, path=DB_PATH):
    if not isinstance(specialist_id, str) or not re.fullmatch(r'[A-Z][A-Z0-9-]{2,29}', specialist_id):
        raise AppointmentError('Pilih pakar yang sah.')
    with connection(path) as conn:
        rows = [dict(r) for r in conn.execute(SLOT_QUERY+' WHERE s.specialist_id=? ORDER BY s.slot_date,s.slot_time', (specialist_id,))]
        data=database_scenario(conn)
        return [r for r in rows if not r['occupied'] and future_slot(r) and slot_permitted(r,data)]

def get_appointment(conn, reference):
    if not isinstance(reference, str) or not re.fullmatch(r'A-[A-F0-9]{10}', reference):
        raise AppointmentError('Masukkan kod temu janji yang sah, contohnya A-012345ABCD.')
    row = conn.execute(APPOINTMENT_QUERY+' WHERE a.appointment_id=?', (reference,)).fetchone()
    if row is None:
        raise AppointmentError('Kod temu janji tidak ditemukan.')
    return dict(row)

def find_appointment(reference, path=DB_PATH):
    with connection(path) as conn:
        return get_appointment(conn, reference)

def recent_appointments(path=DB_PATH):
    with connection(path) as conn:
        return [dict(r) for r in conn.execute(APPOINTMENT_QUERY+' ORDER BY a.created_at DESC, a.appointment_id LIMIT 50')]

def get_slot(conn, slot_id):
    if not isinstance(slot_id, str) or len(slot_id) > 40:
        raise AppointmentError('Pilih slot yang sah.')
    row = conn.execute(SLOT_QUERY+' WHERE s.slot_id=?', (slot_id,)).fetchone()
    if row is None:
        raise AppointmentError('Slot tidak ditemukan.')
    return dict(row)

def check_slot(slot, conn=None):
    if not future_slot(slot):
        raise AppointmentError('Slot ini telah berlalu. Pilih masa akan datang.')
    if slot['occupied']:
        raise AppointmentError('Slot ini sudah ditempah. Sila semak semula slot yang tersedia.')
    if conn is not None and not slot_permitted(slot,database_scenario(conn)):
        raise AppointmentError('Slot tidak dibenarkan oleh jadual pakar atau kalendar klinik yang disahkan.')

def _audit(conn, operation, outcome, reference, before, after, message):
    conn.execute('INSERT INTO events(timestamp,operation,outcome,appointment_id,before_json,after_json,message) VALUES(?,?,?,?,?,?,?)',
                 (timestamp(), operation, outcome, reference, json.dumps(before,ensure_ascii=False) if before else None,
                  json.dumps(after,ensure_ascii=False) if after else None, message))

def preview_action(body, path=DB_PATH):
    if not isinstance(body, dict):
        raise AppointmentError('Permintaan tidak sah.')
    op = body.get('operation')
    if op not in ('book','cancel','reschedule'):
        raise AppointmentError('Pilih operasi temu janji yang sah.')
    with connection(path) as conn, transaction(conn):
        payload = {}
        before = None
        if op == 'book':
            pid, kind = body.get('patient_id'), body.get('appointment_type')
            access = body.get('patient_access')
            if access is not None:
                try:
                    pid = verified_patient(access)
                except ProfileError as error:
                    raise AppointmentError(str(error)) from None
            elif not isinstance(pid, str) or pid not in DEMO_PATIENTS:
                raise AppointmentError('Sila semak profil pesakit dahulu.')
            patient = conn.execute('SELECT alias FROM patients WHERE patient_id = ?', (pid,)).fetchone()
            if not patient or not isinstance(kind, str) or kind not in TYPES:
                raise AppointmentError('Pilih profil pesakit dan jenis temu janji.')
            slot = get_slot(conn, body.get('slot_id'))
            check_slot(slot,conn)
            payload = {'patient_id':pid,'appointment_type':kind,'slot_id':slot['slot_id']}
            details = {**slot,'patient_alias':patient['alias'],'appointment_type':kind}
        else:
            before = get_appointment(conn, body.get('appointment_id'))
            if before['status'] != 'confirmed':
                raise AppointmentError('Temu janji ini telah dibatalkan.')
            old_slot = get_slot(conn, before['slot_id'])
            if not future_slot(old_slot):
                raise AppointmentError('Temu janji yang telah berlalu tidak boleh diubah.')
            payload = {'appointment_id':before['appointment_id'],'version':before['version']}
            details = before
            if op == 'reschedule':
                slot = get_slot(conn, body.get('slot_id'))
                if slot['specialist_id'] != before['specialist_id']:
                    raise AppointmentError('Pilih slot lain untuk pakar yang sama.')
                if slot['slot_id'] == before['slot_id']:
                    raise AppointmentError('Pilih slot yang berbeza daripada tempahan asal.')
                check_slot(slot,conn)
                payload['slot_id'] = slot['slot_id']
                details = {**before, 'new_slot_date':slot['slot_date'], 'new_slot_time':slot['slot_time']}
        token = uuid.uuid4().hex
        minutes=database_scenario(conn).get('appointment_settings',{}).get('preview_minutes',10)
        if type(minutes) is not int or not 1<=minutes<=60:raise AppointmentError('Tempoh semakan tidak sah.')
        expiry = (now()+timedelta(minutes=minutes)).isoformat(timespec='seconds')
        conn.execute('INSERT INTO pending_actions(token,operation,payload,expires_at) VALUES(?,?,?,?)', (token,op,json.dumps(payload),expiry))
        message = 'Semakan disediakan. Tiada perubahan tempahan sehingga anda mengesahkan.'
        _audit(conn,op,'preview',before['appointment_id'] if before else None,before,details,message)
        return {'token':token,'operation':op,'details':details,'expires_at':expiry,'valid_for_minutes':minutes,'message':message}

def confirm_action(token, confirmed, path=DB_PATH):
    if confirmed is not True:
        raise AppointmentError('Pengesahan jelas diperlukan sebelum perubahan dibuat.')
    if not isinstance(token,str) or not re.fullmatch(r'[a-f0-9]{32}',token):
        raise AppointmentError('Semakan tidak sah. Sediakan semakan baharu.')
    with connection(path) as conn, transaction(conn):
        draft = conn.execute('SELECT * FROM pending_actions WHERE token=?',(token,)).fetchone()
        if draft is None:
            raise AppointmentError('Semakan tidak ditemukan. Sediakan semakan baharu.')
        if draft['state'] != 'pending':
            # Idempotent retry: return the recorded result, never execute a second write.
            result = json.loads(draft['result'])
            result['replayed'] = True
            return result
        op, payload = draft['operation'], json.loads(draft['payload'])
        before = None
        reference = payload.get('appointment_id')
        try:
            if datetime.fromisoformat(draft['expires_at']) <= now():
                raise AppointmentError('Semakan telah tamat tempoh. Sediakan semakan baharu.')
            if op == 'book':
                check_slot(get_slot(conn,payload['slot_id']),conn)
                reference = 'A-'+uuid.uuid4().hex[:10].upper()
                conn.execute('INSERT INTO appointments VALUES(?,?,?,?,?,?,?,?)', (reference,payload['patient_id'],payload['slot_id'],payload['appointment_type'],'confirmed',1,timestamp(),timestamp()))
                message = 'Tempahan berjaya disahkan.'
            else:
                before = get_appointment(conn,reference)
                if before['status'] != 'confirmed' or before['version'] != payload['version']:
                    raise AppointmentError('Tempahan telah berubah sejak semakan. Sediakan semakan baharu.')
                if not future_slot(get_slot(conn,before['slot_id'])):
                    raise AppointmentError('Masa temu janji telah berlalu. Perubahan tidak dibuat.')
                if op == 'cancel':
                    conn.execute("UPDATE appointments SET status='cancelled',version=version+1,updated_at=? WHERE appointment_id=?", (timestamp(),reference))
                    message = 'Tempahan berjaya dibatalkan. Slot telah dilepaskan.'
                else:
                    slot = get_slot(conn,payload['slot_id'])
                    if slot['specialist_id'] != before['specialist_id']:
                        raise AppointmentError('Pakar bagi slot baharu tidak sepadan.')
                    check_slot(slot,conn)
                    conn.execute('UPDATE appointments SET slot_id=?,version=version+1,updated_at=? WHERE appointment_id=?', (slot['slot_id'],timestamp(),reference))
                    message = 'Tempahan berjaya dijadualkan semula.'
            after = get_appointment(conn,reference)
            result = {'success':True,'operation':op,'message':message,'appointment':after,'replayed':False}
            _audit(conn,op,'committed',reference,before,after,message)
        except AppointmentError as error:
            # All expected business failures above occur before changing appointment rows.
            result = {'success':False,'operation':op,'message':str(error),'replayed':False}
            _audit(conn,op,'rejected',reference,before,None,str(error))
        conn.execute('UPDATE pending_actions SET state=?,result=? WHERE token=?', ('committed' if result['success'] else 'rejected',json.dumps(result,ensure_ascii=False),token))
        return result

def event_log(path=DB_PATH):
    with connection(path) as conn:
        return [dict(r) for r in conn.execute('SELECT * FROM events ORDER BY event_id')]
