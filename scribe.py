"""Short-lived browser tokens. Never expose the account API key or provider errors."""
import json
from data.scribe_credentials import load_api_key
from urllib.request import Request, urlopen
from urllib.error import HTTPError


class ScribeError(Exception):
    pass


def status():
    return {'configured': bool(load_api_key()),
            'model': 'scribe_v2_realtime', 'online': True}


def token():
    key = load_api_key()
    if not key:
        raise ScribeError('Kunci ElevenLabs belum ditetapkan. Semak fail api key.txt atau pemboleh ubah ELEVENLABS_API_KEY.')
    request = Request('https://api.elevenlabs.io/v1/single-use-token/realtime_scribe',
                      data=b'', headers={'xi-api-key': key}, method='POST')
    try:
        with urlopen(request, timeout=15) as response:
            result = json.loads(response.read(16384))
        value = result.get('token')
        if not isinstance(value, str) or not value or len(value) > 8192:
            raise ValueError('Invalid token response')
        return {'token': value}
    except HTTPError as error:
        if error.code in (401, 403):
            raise ScribeError('ElevenLabs menolak akses. Semak kunci dan kebenaran Speech-to-Text.') from None
        if error.code in (402, 429):
            raise ScribeError('Semak kredit atau had penggunaan ElevenLabs.') from None
        raise ScribeError('Perkhidmatan ElevenLabs tidak tersedia. Cuba lagi atau pilih Whisper.') from None
    except Exception:
        raise ScribeError('Sambungan ElevenLabs gagal. Semak internet atau pilih Whisper.') from None
