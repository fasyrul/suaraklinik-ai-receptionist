import csv
import io
import json
import threading
import unittest
import wave
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch, Mock
import numpy as np
import voice
from app import Handler, MODEL_LOCK, export_csv


def wav(seconds=1, silent=False):
    samples = np.zeros(int(16000 * seconds), dtype=np.int16) if silent else (
        np.sin(np.arange(int(16000 * seconds)) * 2 * np.pi * 440 / 16000) * 8000).astype(np.int16)
    result = io.BytesIO()
    with wave.open(result, 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(samples.tobytes())
    return result.getvalue()


class VoiceTests(unittest.TestCase):
    def test_audio_decode_and_duration(self):
        self.assertEqual(len(voice.decode_audio(wav())), 16000)
        with self.assertRaisesRegex(voice.VoiceError, '60 saat'):
            voice.decode_audio(wav(61))

    def test_invalid_empty_and_short_audio(self):
        for raw in (b'', b'not audio', wav(0.01), b'a'*(voice.MAX_BYTES+1)):
            with self.subTest(size=len(raw)), self.assertRaises(voice.VoiceError):
                voice.decode_audio(raw)

    def test_silence_does_not_invent_a_question(self):
        with patch('voice.status', return_value={'ready':True}), patch('voice._model') as model:
            with self.assertRaisesRegex(voice.VoiceError, 'Tiada pertuturan'):
                voice.transcribe(wav(silent=True))
            model.transcribe.assert_not_called()

    def test_missing_model_is_actionable(self):
        with patch('voice.status', return_value={'ready':False,'message':'Run SETUP_VOICE.cmd'}):
            with self.assertRaisesRegex(voice.VoiceError, 'SETUP_VOICE'):
                voice.transcribe(wav())

    def test_empty_vad_result_not_forwarded(self):
        with patch('voice.status', return_value={'ready':True}), patch('voice._model') as model:
            model.transcribe.return_value = ([], None)
            with self.assertRaisesRegex(voice.VoiceError, 'Tiada pertuturan'):
                voice.transcribe(wav())
            self.assertEqual(model.transcribe.call_args.kwargs['language'],'ms')
            self.assertTrue(model.transcribe.call_args.kwargs['vad_filter'])

    def test_bad_tts_text_and_network_failure(self):
        for text in (None, '', 'a'*3001):
            with self.assertRaises(voice.VoiceError):
                voice.speak(text)
        async def fail(_):
            raise ConnectionError('offline')
        with patch('voice._synthesize', fail):
            with self.assertRaises(voice.VoiceError) as result:
                voice.speak('Klinik tutup pada Ahad.')
            self.assertEqual(result.exception.code,'tts_connection_error')
            self.assertIn('jawapan teks',str(result.exception).lower())

    def test_vocabulary_hint_preserves_the_actual_model_output(self):
        # The recognizer's raw wording must stay available even when still wrong.
        with patch('voice.status',return_value={'ready':True}),patch('voice._model') as model:
            model.transcribe.return_value=([Mock(text='Hari satadeh open top.')],None)
            result=voice.transcribe(wav())
            self.assertEqual(result['transcript'],'Hari satadeh open top.')
            self.assertEqual(result['stt_policy'],'ms-beam5-vad-clinic-v2')
            self.assertEqual(model.transcribe.call_args.kwargs['initial_prompt'],voice.STT_PROMPT)

    def test_export_preserves_raw_and_reviewed_transcripts(self):
        row = {'input_method':'microphone','raw_transcript':'hari senin',
               'reviewed_transcript':'hari Isnin','transcript_edited':True,'stt_id':'STT-test'}
        exported = next(csv.DictReader(io.StringIO(export_csv([row]).decode('utf-8-sig'))))
        self.assertEqual(exported['raw_transcript'],'hari senin')
        self.assertEqual(exported['reviewed_transcript'],'hari Isnin')
        self.assertEqual(exported['stt_id'],'STT-test')
        self.assertEqual(exported['stt_reference_text'],'')

    def test_provider_rejection_is_specific_and_does_not_leak_url(self):
        class ServiceDenied(Exception):
            status = 403
        async def denied(_):
            raise ServiceDenied('wss://example.invalid/?secret=DO_NOT_EXPORT')
        with patch('voice._synthesize', denied):
            with self.assertRaises(voice.VoiceError) as result:
                voice.speak('Klinik tutup pada Ahad.')
        self.assertEqual(result.exception.code,'tts_http_403')
        self.assertEqual(result.exception.provider_status,403)
        self.assertIn('403',str(result.exception))
        self.assertNotIn('DO_NOT_EXPORT',str(result.exception))
        row={'tts_error_code':result.exception.code,'tts_provider_status':403,
             'tts_error_message':str(result.exception),'tts_package_version':'7.3.1'}
        exported=next(csv.DictReader(io.StringIO(export_csv([row]).decode('utf-8-sig'))))
        self.assertEqual(exported['tts_error_code'],'tts_http_403')
        self.assertEqual(exported['tts_provider_status'],'403')
        self.assertNotIn('DO_NOT_EXPORT',exported['tts_error_message'])

    def test_timeout_is_not_misreported_as_internet_failure(self):
        async def timeout(_):
            raise TimeoutError()
        with patch('voice._synthesize',timeout):
            with self.assertRaises(voice.VoiceError) as result:
                voice.speak('Klinik tutup pada Ahad.')
        self.assertEqual(result.exception.code,'tts_timeout')
        self.assertNotIn('Semak internet',str(result.exception))


class VoiceHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()

    def post(self, path, raw, headers=None):
        conn=HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        conn.request('POST',path,raw,headers or {'Content-Type':'audio/wav'})
        response=conn.getresponse(); data=response.read(); status=response.status
        conn.close()
        return status,data

    def test_transcription_only_does_not_call_rag_or_book(self):
        with patch('voice.transcribe',return_value={'transcript':'Ahad buka?'}) as stt, patch('app.respond') as rag, patch('appointments.confirm_action') as book, patch('app.conversation.STORE.turn') as guided:
            status,data=self.post('/api/voice/transcribe',wav())
            self.assertEqual(status,200)
            self.assertEqual(json.loads(data)['transcript'],'Ahad buka?')
            stt.assert_called_once();rag.assert_not_called();book.assert_not_called()
            guided.assert_not_called()

    def test_spoken_prompt_never_advances_a_conversation(self):
        with patch('voice.speak',return_value=b'MP3'),patch('app.conversation.STORE.turn') as guided,patch('appointments.confirm_action') as book:
            status,_=self.post('/api/voice/speak',json.dumps({'text':'Sila semak butiran sebelum mengesahkan.'}).encode(),{'Content-Type':'application/json'})
            self.assertEqual(status,200);guided.assert_not_called();book.assert_not_called()

    def test_origin_invalid_type_and_busy_model(self):
        status,_=self.post('/api/voice/transcribe',b'x',{'Content-Type':'audio/wav','Origin':'https://example.org'})
        self.assertEqual(status,403)
        status,_=self.post('/api/voice/transcribe',b'x',{'Content-Type':'text/plain'})
        self.assertEqual(status,415)
        MODEL_LOCK.acquire()
        try:
            status,_=self.post('/api/voice/transcribe',wav())
            self.assertEqual(status,429)
        finally:
            MODEL_LOCK.release()

    def test_speech_failure_and_success(self):
        body=json.dumps({'text':'Klinik tutup pada Ahad.'}).encode()
        with patch('voice.speak',return_value=b'MP3'):
            status,data=self.post('/api/voice/speak',body,{'Content-Type':'application/json'})
            self.assertEqual((status,data),(200,b'MP3'))
        with patch('voice.speak',side_effect=voice.VoiceError('Offline')):
            status,_=self.post('/api/voice/speak',body,{'Content-Type':'application/json'})
            self.assertEqual(status,503)
        with patch('voice.speak',side_effect=voice.VoiceError('Service rejected','tts_http_403',403)):
            status,data=self.post('/api/voice/speak',body,{'Content-Type':'application/json'})
            self.assertEqual(status,503)
            self.assertEqual(json.loads(data)['error_code'],'tts_http_403')
            self.assertEqual(json.loads(data)['provider_status'],403)

if __name__ == '__main__':
    unittest.main()
