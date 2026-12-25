"""Rule/SQLite mode uses stdlib. RAG uses the isolated .venv and local model files."""
import argparse
import json
import re
import threading
import uuid
import webbrowser
import sqlite3
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import appointments
from data.csv_exports import export_csv, save_appointment_log
from data.patient_profiles import ProfileError, appointments_by_last_four, check_profile, contains_ic
import rag
import voice
import scribe
import conversation
import receptionist
from engine import respond, local_models, read_data, APP_VERSION

ROOT = Path(__file__).resolve().parent
MODEL_LOCK = threading.Lock()
TTS_LOCK = threading.Lock()
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Do not write user questions to terminal logs.

    def send(self, status, body, mime="application/json; charset=utf-8", filename=None):
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if isinstance(body, dict) else body
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self' wss://api.elevenlabs.io; media-src 'self' blob:; img-src 'self' data:; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def local_request(self):
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host") not in allowed:
            self.send(403, {"error": "Local access only"})
            return False
        origin = self.headers.get("Origin")
        if origin and origin not in {"http://" + host for host in allowed}:
            self.send(403, {"error": "Origin not allowed"})
            return False
        return True

    def do_GET(self):
        if not self.local_request():
            return
        if self.path in ('/guide','/guide.css'):
            name,mime=('RAG_GUIDE.html','text/html; charset=utf-8') if self.path=='/guide' else ('guide.css','text/css; charset=utf-8')
            return self.send(200, (ROOT / name).read_bytes(), mime)
        if self.path == '/clinic-guide':
            return self.send(200,(ROOT/'DERMKLINIK_EDIT_GUIDE.html').read_bytes(),'text/html; charset=utf-8')
        if self.path == "/api/info":
            data, digest = read_data()
            return self.send(200, {"version": APP_VERSION, "data": data, "data_hash": digest})
        if self.path == "/api/models":
            try:
                return self.send(200, {"models": local_models()})
            except Exception:
                return self.send(503, {"error": "Model AI belum dapat dihubungi. Semak tetapan .env.local atau sambungan internet. Mod peraturan masih boleh digunakan."})
        if self.path == '/api/rag/status':
            return self.send(200,rag.status())
        if self.path == '/api/voice/status':
            return self.send(200,{**voice.status(), 'scribe':scribe.status()})
        if self.path == '/voice-guide':
            return self.send(200,(ROOT/'VOICE_GUIDE.html').read_bytes(),'text/html; charset=utf-8')
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            if parsed.path == '/api/appointments/catalog':
                return self.send(200, appointments.catalog())
            if parsed.path == '/api/appointments/slots':
                return self.send(200, {'slots':appointments.available_slots(query.get('specialist_id',[''])[0])})
            if parsed.path == '/api/appointments/list':
                return self.send(200, {'appointments':appointments.recent_appointments()})
            if parsed.path == '/api/appointments/find':
                ref = query.get('reference', [''])[0].strip()
                if re.fullmatch(r'[0-9]{4}', ref):
                    found = appointments_by_last_four(ref)
                    if not found['appointments']:
                        raise appointments.AppointmentError('Tiada temu janji ditemui untuk profil ' + found['name'] + '.')
                    return self.send(200, {'appointment': found['appointments'][0], 'appointments': found['appointments'], 'profile_name': found['name']})
                return self.send(200, {'appointment': appointments.find_appointment(ref)})
        except (appointments.AppointmentError, ProfileError) as error:
            return self.send(400, {'error':str(error)})
        except sqlite3.Error:
            return self.send(503, {'error':'Pangkalan data temu janji belum tersedia. Cuba semula.'})
        if re.fullmatch(r'/exports/FYP_(Development_Tests|Appointment_Log)_[0-9T]+_[a-f0-9]{8}\.csv', self.path):
            file = ROOT / self.path.lstrip('/')
            if file.is_file():
                return self.send(200, file.read_bytes(), 'text/csv; charset=utf-8', filename=file.name)
            return self.send(404, {'error': 'Export not found'})
        assets = {"/": ("pages/index.html", "text/html; charset=utf-8"), "/app.js": ("pages/app.js", "text/javascript; charset=utf-8"), "/appointments.js": ("pages/appointments.js", "text/javascript; charset=utf-8"), "/style.css": ("components/style.css", "text/css; charset=utf-8")}
        assets['/registration.js'] = ('pages/registration.js', 'text/javascript; charset=utf-8')
        assets['/patient-intake.js'] = ('pages/patient-intake.js', 'text/javascript; charset=utf-8')
        assets['/scribe.js'] = ('components/scribe.js', 'text/javascript; charset=utf-8')
        assets['/voice.js'] = ('components/voice.js', 'text/javascript; charset=utf-8')
        assets['/conversation.js'] = ('pages/conversation.js', 'text/javascript; charset=utf-8')
        assets['/call-microphone.js'] = ('components/call-microphone.js', 'text/javascript; charset=utf-8')
        assets['/conversation-call.js'] = ('pages/conversation-call.js', 'text/javascript; charset=utf-8')
        assets['/conversation-voice.js'] = ('pages/conversation-voice.js', 'text/javascript; charset=utf-8')
        if self.path in assets:
            name, mime = assets[self.path]
            return self.send(200, (ROOT / "static" / name).read_bytes(), mime)
        self.send(404, {"error": "Not found"})

    def do_POST(self):
        if not self.local_request():
            return
        if self.path == '/api/voice/scribe-token':
            # Unlike existing legacy endpoints this paid capability requires explicit same-origin JSON.
            allowed_origin = {'http://127.0.0.1:'+str(self.server.server_port), 'http://localhost:'+str(self.server.server_port)}
            if self.headers.get('Origin') not in allowed_origin or self.headers.get('Content-Type') != 'application/json':
                return self.send(403, {'error':'Same-origin JSON required'})
            try:
                if int(self.headers.get('Content-Length','0')) != 2:
                    return self.send(400, {'error':'Invalid token request'})
                self.connection.settimeout(10)
                if self.rfile.read(2) != b'{}':
                    return self.send(400, {'error':'Invalid token request'})
                return self.send(200, scribe.token())
            except scribe.ScribeError as error:
                return self.send(503, {'error':str(error)})
            except (ValueError, TimeoutError):
                return self.send(400, {'error':'Invalid token request'})
        if self.path in ('/api/voice/transcribe', '/api/voice/speak'):
            return self.handle_voice()
        if self.path not in ("/api/question", "/api/export", '/api/rag/rebuild', '/api/patients/profile', '/api/appointments/preview', '/api/appointments/confirm', '/api/appointments/export', '/api/conversation', '/api/receptionist'):
            return self.send(404, {"error": "Not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            limit = 2000000 if self.path == '/api/export' else 12000
            if not 0 < length <= limit or "application/json" not in self.headers.get("Content-Type", ""):
                return self.send(400, {"error": "Permintaan tidak sah."})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError('Invalid payload')
            if self.path in ('/api/receptionist', '/api/conversation', '/api/question'):
                if contains_ic(payload.get('question' if self.path=='/api/question' else 'message')):
                    return self.send(400, {'error':'Jangan masukkan IC penuh dalam perbualan.'})
            if self.path == '/api/receptionist':
                if not MODEL_LOCK.acquire(blocking=False):
                    return self.send(429,{'error':'Proses lain sedang berjalan. Cuba lagi sebentar.'})
                try:return self.send(200,receptionist.STORE.turn(payload))
                except ValueError as error:return self.send(400,{'error':str(error)})
                finally:MODEL_LOCK.release()
            if self.path == '/api/conversation':
                try:return self.send(200,conversation.STORE.turn(payload))
                except ValueError as error:return self.send(400,{'error':str(error)})
            if self.path == '/api/rag/rebuild':
                if not MODEL_LOCK.acquire(blocking=False):
                    return self.send(429,{'error':'Proses model sedang berjalan. Cuba selepas selesai.'})
                try:
                    appointments.initialise()
                    return self.send(200,rag.rebuild())
                finally:
                    MODEL_LOCK.release()
            if self.path == '/api/patients/profile':
                return self.send(200, check_profile(payload))
            if self.path == '/api/appointments/preview':
                return self.send(200, appointments.preview_action(payload))
            if self.path == '/api/appointments/confirm':
                result = appointments.confirm_action(payload.get('token'),payload.get('confirmed'))
                return self.send(200 if result['success'] else 409,result)
            if self.path == '/api/appointments/export':
                rows = appointments.event_log()
                name = save_appointment_log(rows, ROOT / 'exports')
                return self.send(200,{'url':'/exports/'+name,'filename':name,'rows':len(rows)})
            if self.path == '/api/export':
                if not isinstance(payload, dict):
                    raise ValueError('Invalid payload')
                content = export_csv(payload.get('records'))
                folder = ROOT / 'exports'
                folder.mkdir(exist_ok=True)
                name = 'FYP_Development_Tests_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '_' + uuid.uuid4().hex[:8] + '.csv'
                (folder / name).write_bytes(content)
                return self.send(200, {'url': '/exports/' + name, 'filename': name})
            if not isinstance(payload, dict) or type(payload.get("use_llm", False)) is not bool:
                raise ValueError("Permintaan tidak sah.")
            acquired = False
            try:
                if payload.get("use_llm") or payload.get('answer_mode')=='rag':
                    acquired = MODEL_LOCK.acquire(blocking=False)
                    if not acquired:
                        return self.send(429, {"error": "Model sedang digunakan. Cuba lagi selepas respons selesai."})
                answer = respond(payload.get("question"), payload.get("use_llm", False), payload.get("model", ""),payload.get('answer_mode','baseline'))
                self.send(200, answer)
            finally:
                if acquired:
                    MODEL_LOCK.release()
        except (appointments.AppointmentError, ProfileError) as error:
            self.send(400, {'error':str(error)})
        except rag.RagError as error:
            self.send(503,{'error':str(error)})
        except sqlite3.Error:
            self.send(503, {'error':'Perubahan tidak dapat disimpan. Sila semak tempahan dan cuba semula.'})
        except (ValueError, TypeError, UnicodeError):
            self.send(400, {"error": "Masukkan soalan antara 1 hingga 1,500 aksara."})
        except Exception:
            self.send(500, {"error": "Permintaan tidak dapat diselesaikan. Semak data dan cuba semula. Perubahan yang gagal tidak disahkan."})

    def handle_voice(self):
        is_stt = self.path.endswith('/transcribe')
        lock = MODEL_LOCK if is_stt else TTS_LOCK
        acquired = False
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= (voice.MAX_BYTES if is_stt else 16000):
                return self.send(413, {'error':'Rakaman atau permintaan terlalu besar atau kosong.'})
            content_type = self.headers.get('Content-Type', '').split(';')[0].lower()
            allowed = ('audio/webm','audio/wav','audio/x-wav','audio/mpeg','audio/mp4','audio/ogg','video/webm','application/octet-stream')
            if (is_stt and content_type not in allowed) or (not is_stt and content_type != 'application/json'):
                return self.send(415, {'error':'Format permintaan suara tidak disokong.'})
            acquired = lock.acquire(blocking=False)
            if not acquired:
                return self.send(429, {'error':'Pemprosesan sedang berjalan. Cuba selepas selesai.'})
            self.connection.settimeout(60)
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError('Incomplete upload')
            if is_stt:
                return self.send(200, voice.transcribe(raw))
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError('Invalid payload')
            audio = voice.speak(payload.get('text'))
            mime = 'audio/wav' if audio[:4] == b'RIFF' else 'audio/mpeg'
            return self.send(200, audio, mime)
        except voice.VoiceError as error:
            self.send(422 if is_stt else 503, {'error':str(error),'error_code':error.code,'provider_status':error.provider_status})
        except (ValueError, UnicodeError, TimeoutError):
            self.send(400, {'error':'Permintaan suara tidak sah atau tidak lengkap.'})
        except Exception:
            self.send(503, {'error':'Komponen suara belum dapat digunakan. Semak pemasangan suara.'})
        finally:
            if acquired:
                lock.release()

def main():
    parser = argparse.ArgumentParser(description="VisKlinik - local fictional FYP prototype")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    appointments.initialise()
    def _prewarm_tts():
        for phrase in (
            "Selamat datang ke VisKlinik. Saya pembantu maya klinik. Ada apa yang boleh saya bantu hari ini?",
            "Pernahkah anda berdaftar dengan VisKlinik? Sebut pernah atau belum.",
            "Sebut atau taip empat digit terakhir IC latihan anda sahaja.",
        ):
            try:
                voice.speak(phrase)
            except Exception:
                break
    threading.Thread(target=_prewarm_tts, daemon=True, name="tts-prewarm").start()
    try:
        # Prevent two Windows processes from accidentally sharing one listener port.
        class LocalServer(ThreadingHTTPServer):
            allow_reuse_address = False
        server = LocalServer(("127.0.0.1", args.port), Handler)
    except OSError:
        print(f"Port {args.port} is in use. If this app is already running, open http://127.0.0.1:{args.port}")
        raise SystemExit(1)
    url = f"http://127.0.0.1:{args.port}"
    print(f"{read_data()[0]['name']} is ready: {url}\nKeep this window open. Press Ctrl+C to stop.", flush=True)
    if args.open:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
