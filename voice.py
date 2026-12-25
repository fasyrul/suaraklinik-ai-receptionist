"""Local Whisper or Cloud Gemini/Groq/OpenAI STT with local VAD gate; opt-in Edge TTS."""
import asyncio
from collections import OrderedDict
import importlib.util
from importlib.metadata import version, PackageNotFoundError
import io
import json
import threading
import time
import uuid
import wave
from pathlib import Path
from data import cloud_client, cloud_credentials, tts_providers

ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT / 'models/whisper-base'
MAX_BYTES = 12 * 1024 * 1024
MAX_SECONDS = 60
VOICE = 'ms-MY-YasminNeural'
TTS_RATE = '+8%'
_TTS_CACHE = OrderedDict()
_TTS_CACHE_MAX = 64
_TTS_CACHE_LOCK = threading.Lock()
_TTS_LOOP = None
_TTS_LOOP_LOCK = threading.Lock()
STT_POLICY = 'ms-beam5-vad-clinic-v2'
# Vocabulary context, not a target sentence or a post-processing replacement.
# Change the policy version if this prompt or decoding settings change.
STT_PROMPT = ('VisKlinik. Pertanyaan klinik pakar mata dalam Bahasa Melayu Malaysia dan English. '
              'Panel insurans, insurance, cover, coverage. '
              'Isnin, Selasa, Rabu, Khamis, Jumaat, Sabtu, Ahad. '
              'Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday. '
              'Klinik, clinic, open, tutup, tak, doktor, temu janji, appointment.')
_model = None


class VoiceError(Exception):
    def __init__(self, message, code='voice_error', provider_status=None):
        super().__init__(message)
        self.code = code
        self.provider_status = provider_status


def tts_version():
    try:
        return version('edge-tts')
    except PackageNotFoundError:
        return ''


def status():
    stt_provider, stt_key, stt_model = cloud_credentials.active_stt()
    tts_provider, tts_key, tts_model = cloud_credentials.active_tts()
    tts_ok = bool(tts_key) if tts_provider != 'edge' else (importlib.util.find_spec('edge_tts') is not None)
    tts_label = f'{tts_provider}/{tts_model}' if tts_provider != 'edge' else VOICE
    if stt_provider != 'local':
        cloud_ready = bool(stt_key)
        return {'ready': cloud_ready, 'provider': stt_provider,
                'model': f'{stt_provider}/{stt_model}', 'language': 'ms',
                'device': 'Cloud API', 'compute_type': 'cloud', 'stt_policy': 'cloud-vad-ms-v1',
                'max_seconds': MAX_SECONDS, 'tts_voice': tts_label, 'tts_available': tts_ok,
                'tts_package_version': tts_version(),
                'message': f'STT awan ({stt_provider}/{stt_model}) sedia dengan penapis senyap tempatan.'
                if cloud_ready else f'Kunci API untuk {stt_provider} belum ditetapkan dalam .env.local.'}
    ready = (MODEL_DIR / 'model_manifest.json').is_file() and all(
        (MODEL_DIR / name).is_file() for name in ('model.bin', 'config.json', 'tokenizer.json'))
    installed = importlib.util.find_spec('faster_whisper') is not None
    return {'ready': ready and installed, 'provider': 'local', 'model': 'Whisper base (multilingual)',
            'language': 'ms', 'device': 'CPU', 'compute_type': 'int8', 'stt_policy': STT_POLICY,
            'max_seconds': MAX_SECONDS, 'tts_voice': tts_label, 'tts_available': tts_ok,
            'tts_package_version': tts_version(),
            'message': 'Whisper sedia. Rakaman ditranskripsikan pada komputer ini.' if ready and installed
            else 'Whisper belum tersedia. Jalankan SETUP_VOICE.cmd dahulu.'}


def _decode_pcm_wav(raw):
    import numpy as np
    with wave.open(io.BytesIO(raw), 'rb') as wf:
        ch, sw, rate, frames = wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getnframes()
        if sw != 2 or rate <= 0:
            raise ValueError('Unsupported WAV PCM')
        if frames / rate > MAX_SECONDS:
            raise VoiceError('Rakaman melebihi 60 saat. Gunakan satu soalan pendek.')
        pcm = np.frombuffer(wf.readframes(frames), dtype=np.int16)
        if ch > 1:
            pcm = pcm.reshape(-1, ch).mean(axis=1)
        if rate != 16000:
            target = int(round(len(pcm) * 16000 / rate))
            pcm = np.interp(np.linspace(0, len(pcm) - 1, target), np.arange(len(pcm)), pcm)
        if len(pcm) < 1600:
            raise VoiceError('Rakaman terlalu pendek. Sila rakam soalan anda semula.')
        return pcm.astype(np.float32) / 32768.0


def decode_audio(raw):
    """Bound decoded duration too, not just compressed upload size."""
    if not raw or len(raw) > MAX_BYTES:
        raise VoiceError('Rakaman kosong atau terlalu besar (maksimum 12 MB).')
    if raw[:4] == b'RIFF' and importlib.util.find_spec('av') is None:
        try:
            return _decode_pcm_wav(raw)
        except VoiceError:
            raise
        except Exception as error:
            raise VoiceError('Audio tidak dapat dibaca. Cuba rakam semula atau gunakan fail WAV, MP3, M4A atau WebM.') from error
    import av
    import numpy as np
    chunks, count = [], 0
    try:
        with av.open(io.BytesIO(raw)) as container:
            resampler = av.audio.resampler.AudioResampler(format='s16', layout='mono', rate=16000)
            for frame in container.decode(audio=0):
                for converted in resampler.resample(frame):
                    samples = converted.to_ndarray().flatten()
                    count += samples.size
                    if count > MAX_SECONDS * 16000:
                        raise VoiceError('Rakaman melebihi 60 saat. Gunakan satu soalan pendek.')
                    chunks.append(samples)
            for converted in resampler.resample(None):
                samples = converted.to_ndarray().flatten()
                count += samples.size
                if count > MAX_SECONDS * 16000:
                    raise VoiceError('Rakaman melebihi 60 saat.')
                chunks.append(samples)
    except VoiceError:
        raise
    except Exception as error:
        raise VoiceError('Audio tidak dapat dibaca. Cuba rakam semula atau gunakan fail WAV, MP3, M4A atau WebM.') from error
    if not chunks or count < 1600:
        raise VoiceError('Rakaman terlalu pendek. Sila rakam soalan anda semula.')
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def _samples_to_wav(samples):
    import numpy as np
    pcm = np.clip(samples * 32768.0, -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def transcribe(raw):
    global _model
    start = time.perf_counter()
    st = status()
    if not st['ready']:
        raise VoiceError(st['message'])
    samples = decode_audio(raw)
    import numpy as np
    rms = float(np.sqrt(np.mean(samples ** 2)))
    provider = st.get('provider', 'local')
    # Cloud STT needs a stricter local RMS silence gate (-54 dB) to prevent silence hallucinations.
    if rms < (0.002 if provider != 'local' else 0.0005):
        raise VoiceError('Tiada pertuturan yang jelas dikesan. Semak mikrofon dan rakam semula.')
    audio_sec = round(len(samples) / 16000, 3)
    if provider != 'local':
        _, _, stt_model = cloud_credentials.active_stt()
        try:
            res = cloud_client.transcribe_wav_bytes(provider, stt_model, _samples_to_wav(samples), audio_sec, language='ms')
            transcript = res['text'].strip()
        except Exception as error:
            raise VoiceError('Perkhidmatan transkripsi awan gagal memproses audio. Cuba semula.') from error
        if not transcript:
            raise VoiceError('Tiada pertuturan yang jelas dikesan. Cuba rakam semula.')
        if len(transcript) > 1500:
            raise VoiceError('Transkripsi terlalu panjang. Rakam satu soalan yang lebih pendek.')
        return {'stt_id': 'STT-' + uuid.uuid4().hex[:12], 'transcript': transcript,
                'stt_model': f'{provider}/{stt_model}', 'stt_revision': 'cloud',
                'stt_language': 'ms', 'stt_compute_type': 'cloud', 'stt_policy': 'cloud-vad-ms-v1',
                'audio_seconds': audio_sec, 'stt_seconds': round(time.perf_counter() - start, 3)}
    try:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel(str(MODEL_DIR), device='cpu', compute_type='int8',
                                  cpu_threads=4, num_workers=1, local_files_only=True)
        segments, _ = _model.transcribe(samples, language='ms', task='transcribe', beam_size=5,
                                       temperature=0, condition_on_previous_text=False,
                                       initial_prompt=STT_PROMPT,
                                       vad_filter=True, vad_parameters={'min_silence_duration_ms': 500})
        transcript = ' '.join(s.text.strip() for s in segments if s.text.strip()).strip()
    except Exception as error:
        raise VoiceError('Whisper gagal memproses audio. Cuba rakaman lebih pendek atau mulakan semula aplikasi.') from error
    if not transcript:
        raise VoiceError('Tiada pertuturan yang jelas dikesan. Cuba rakam semula.')
    if len(transcript) > 1500:
        raise VoiceError('Transkripsi terlalu panjang. Rakam satu soalan yang lebih pendek.')
    manifest = json.loads((MODEL_DIR / 'model_manifest.json').read_text(encoding='utf-8'))
    return {'stt_id': 'STT-' + uuid.uuid4().hex[:12], 'transcript': transcript,
            'stt_model': 'Systran/faster-whisper-base', 'stt_revision': manifest['revision'],
            'stt_language': 'ms', 'stt_compute_type': 'int8', 'stt_policy': STT_POLICY,
            'audio_seconds': audio_sec,
            'stt_seconds': round(time.perf_counter() - start, 3)}


def _get_tts_loop():
    global _TTS_LOOP
    with _TTS_LOOP_LOCK:
        if _TTS_LOOP is None or _TTS_LOOP.is_closed():
            loop = asyncio.new_event_loop()
            threading.Thread(target=loop.run_forever, daemon=True, name='edge-tts-loop').start()
            _TTS_LOOP = loop
        return _TTS_LOOP


async def _synthesize(text):
    import edge_tts
    chunks = []
    async for chunk in edge_tts.Communicate(text, VOICE, rate=TTS_RATE).stream():
        if chunk['type'] == 'audio':
            chunks.append(chunk['data'])
    return b''.join(chunks)


_DEFAULT_SYNTHESIZE = _synthesize


def speak(text):
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 3000:
        raise VoiceError('Teks jawapan tidak sah untuk bacaan suara.')
    clean = text.strip()
    tts_provider, tts_key, tts_model = cloud_credentials.active_tts()
    use_cloud = (_synthesize is _DEFAULT_SYNTHESIZE) and (tts_provider != 'edge') and bool(tts_key)
    cache_key = (clean, f'{tts_provider}/{tts_model}' if use_cloud else _synthesize)
    with _TTS_CACHE_LOCK:
        cached = _TTS_CACHE.get(cache_key)
        if cached is not None:
            _TTS_CACHE.move_to_end(cache_key)
            return cached
    try:
        if use_cloud:
            audio = tts_providers.synthesize(tts_provider, tts_model, clean)['audio']
        else:
            future = asyncio.run_coroutine_threadsafe(asyncio.wait_for(_synthesize(clean), timeout=40), _get_tts_loop())
            audio = future.result(timeout=42)
        if not audio:
            raise ValueError('Empty audio')
        with _TTS_CACHE_LOCK:
            _TTS_CACHE[cache_key] = audio
            if len(_TTS_CACHE) > _TTS_CACHE_MAX:
                _TTS_CACHE.popitem(last=False)
        return audio
    except Exception as error:
        # Return safe categories only: exception strings can contain provider URLs/tokens.
        status_code = getattr(error, 'status', None)
        provider_status = status_code if type(status_code) is int and 400 <= status_code <= 599 else None
        if provider_status:
            code = 'tts_http_' + str(provider_status)
            message = ('Perkhidmatan suara menolak sambungan (403). Komponen Edge TTS mungkin perlu dikemas kini.'
                       if provider_status == 403 else 'Perkhidmatan suara memberikan ralat (' + str(provider_status) + '). Cuba semula kemudian.')
        elif isinstance(error, TimeoutError):
            code, message = 'tts_timeout', 'Perkhidmatan suara mengambil masa terlalu lama. Cuba semula kemudian.'
        elif isinstance(error, ImportError):
            code, message = 'tts_dependency_missing', 'Komponen bacaan suara belum dipasang. Jalankan SETUP_VOICE.cmd.'
        elif isinstance(error, ConnectionError) or 'Connector' in type(error).__name__:
            code, message = 'tts_connection_error', 'Sambungan kepada perkhidmatan suara gagal. Semak sambungan rangkaian.'
        else:
            code, message = 'tts_provider_error', 'Audio tidak dapat dijana oleh perkhidmatan suara. Cuba semula kemudian.'
        raise VoiceError(message + ' Jawapan teks masih boleh digunakan.', code, provider_status) from error
