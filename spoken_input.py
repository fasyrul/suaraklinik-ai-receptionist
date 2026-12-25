"""Parse spoken Malay menu choices, dates and times."""

from datetime import date
import re

from engine import normalize

MONTHS=('Januari','Februari','Mac','April','Mei','Jun','Julai','Ogos','September','Oktober','November','Disember')
MONTH_ALIASES={
    'januari':1,'january':1,'jan':1,'februari':2,'february':2,'feb':2,'mac':3,'march':3,'mar':3,
    'april':4,'apr':4,'mei':5,'may':5,'jun':6,'june':6,'julai':7,'july':7,'jul':7,
    'ogos':8,'august':8,'aug':8,'september':9,'sept':9,'sep':9,'oktober':10,'october':10,'oct':10,
    'november':11,'nov':11,'disember':12,'december':12,'dec':12,
}
WEEKDAY_ALIASES={
    'isnin':0,'monday':0,'selasa':1,'tuesday':1,'rabu':2,'wednesday':2,
    'khamis':3,'thursday':3,'jumaat':4,'jumat':4,'friday':4,'sabtu':5,'saturday':5,'ahad':6,'sunday':6,
}
DIGIT_WORDS={'kosong':0,'sifar':0,'zero':0,'o':0,'satu':1,'one':1,'dua':2,'two':2,'tiga':3,'three':3,
             'empat':4,'four':4,'lima':5,'five':5,'enam':6,'six':6,'tujuh':7,'seven':7,'lapan':8,'eight':8,'sembilan':9,'nine':9}
SPOKEN_YEARS={'dua ribu dua puluh enam':2026,'dua ribu dua puluh tujuh':2027,'dua ribu dua puluh lapan':2028}

NUMBERS={'satu':1,'dua':2,'tiga':3,'empat':4,'lima':5,'enam':6,'tujuh':7,'lapan':8,'sembilan':9,'sepuluh':10,'sebelas':11,

         'dua belas':12,'tiga belas':13,'empat belas':14,'lima belas':15,'enam belas':16,'tujuh belas':17,'lapan belas':18,'sembilan belas':19,'dua puluh':20,

         'pertama':1,'kedua':2,'ketiga':3}



def spoken_number(text):

    value=re.sub(r'^(?:pilihan|nombor|yang)\s+','',text)

    return int(value) if re.fullmatch(r'\d{1,2}',value) else NUMBERS.get(value)



def choice_text(text):

    return normalize(re.sub(r'[,.!?]',' ',text))



def malay_number(text):

    """Exact number words only; never repair a recognizer's spelling."""

    if re.fullmatch(r'\d{1,2}',text):return int(text)

    if text=='kosong':return 0

    if text in NUMBERS and text not in ('pertama','kedua','ketiga'):return NUMBERS[text]

    match=re.fullmatch(r'(dua|tiga|empat|lima) puluh(?: (satu|dua|tiga|empat|lima|enam|tujuh|lapan|sembilan))?',text)

    if match:return NUMBERS[match[1]]*10+(NUMBERS[match[2]] if match[2] else 0)

    return None



def last_four_digits(text):
    """Accept four exact digits, including Malay/English digits dictated one by one."""
    text = choice_text(text).strip()
    text = re.sub(r'^(?:nombor (?:ic )?saya|empat digit terakhir(?: ic)?(?: saya)?|ic saya) ', '', text)
    if re.fullmatch(r'[0-9]{4}', text):
        return text
    parts = text.split()
    if not re.fullmatch(r'[0-9 ]+', text):
        parts = [p if re.fullmatch(r'[0-9]+', p) else (str(DIGIT_WORDS[p]) if p in DIGIT_WORDS else '') for p in parts]
        if any(not p for p in parts):
            return None
    digits = ''.join(parts)
    return digits if re.fullmatch(r'[0-9]{4}', digits) else None


def exact_spoken_time(text):

    """Return an explicit clock value; availability is checked separately."""

    text=re.sub(r'^(?:pada )?(?:pukul|jam|kul)\s+','',normalize(text).strip(' .,!?:;'))
    text=re.sub(r'(\d)\s*(am|pm)\b',r'\1 \2',text)

    military=re.fullmatch(r'(\d{1,2}):(\d{2})',text)

    if military:

        h,m=map(int,military.groups())

        return f'{h:02d}:{m:02d}' if h<24 and m<60 else None

    match=re.fullmatch(r'(.+?)\s+(pagi|pg|tengah hari|tengahhari|tgh hari|petang|ptg|malam|mlm|am|pm)',text)

    if not match:return None

    body,period=match.groups();h=m=None
    period={'pg':'pagi','ptg':'petang','mlm':'malam','tgh hari':'tengah hari'}.get(period,period)

    digits=re.fullmatch(r'(\d{1,2})(?:[:. ](\d{1,2}))?',body)

    if digits:h=int(digits[1]);m=int(digits[2] or 0)

    else:

        # A clock hour contains at most two Malay number words (dua belas).

        parts=body.split()

        for size in (2,1):

            hour=malay_number(' '.join(parts[:size]))

            if hour is None or not 1<=hour<=12:continue

            rest=' '.join(parts[size:]);rest=re.sub(r' minit$','',rest)

            minute=0 if not rest else 30 if rest=='setengah' else 15 if rest=='suku' else malay_number(rest)

            if minute is not None:h,m=hour,minute;break

    if h is None or m is None or not 1<=h<=12 or not 0<=m<60:return None

    if period in ('pagi','am'):h=h%12

    elif period in ('petang','pm'):h=h%12+12

    elif period in ('tengah hari','tengahhari'):

        if h not in (12,1):return None

        h=12 if h==12 else 13

    else:

        if h<7 and h!=12:return None

        h=0 if h==12 else h+12

    return f'{h:02d}:{m:02d}'



def conversational_clock_text(text):
    """Remove only supported edge fillers/endings, never arbitrary words."""
    text=normalize(text).strip(' .,!?:;')
    text=normalize(text.replace(',', ' '))
    filler=r'(?:a{2,}|a+h+|e{2,}|e+r+m*|h+m+|uh+|um+)'
    text=re.sub(r'^(?:'+filler+r'\s+)+','',text)
    text=re.sub(r'\s+(?:(?:macam\s+)?(?:okay|okey|ok)(?:\s+(?:jugak|juga))?|boleh|ya|lah|tolong)$','',text)
    return text


def spoken_time(text):
    """One explicit time, with bounded conversational wrappers."""
    text=conversational_clock_text(text)
    text=re.sub(r'^(?:saya rasa|saya nak|saya mahu|saya pilih|saya ambil|nak|mahu|pilih|ambil|boleh)\s+','',text)
    return exact_spoken_time(text)


def exact_spoken_date(text):

    """Explicit Malay day/month/year only; availability is checked by the caller.



    Preserve raw ASR evidence. Never infer omitted years or repair misspellings.

    Bare numbers still refer to menu choices, not calendar days.

    """

    text=normalize(text).strip(' .,!?:;')

    text=re.sub(r'^(?:pada\s+)?(?:tarikh\s+)?','',text)

    slash=re.fullmatch(r'(\d{1,2})[/-](\d{1,2})[/-]([0-9]{4})',text)
    if slash:
        try:return date(int(slash[3]),int(slash[2]),int(slash[1])).isoformat()
        except ValueError:return None

    for spoken_yr, yr_num in SPOKEN_YEARS.items():
        if text.endswith(' '+spoken_yr):
            text=text[:-len(spoken_yr)]+str(yr_num)
            break

    match=re.fullmatch(r'(.+?)\s+('+'|'.join(MONTH_ALIASES)+r')\s+(?:tahun\s+)?([0-9]{4})',text)

    if not match:return None

    day=malay_number(match[1])

    if day is None:return None

    try:return date(int(match[3]),MONTH_ALIASES[match[2]],day).isoformat()

    except ValueError:return None





def spoken_date(text):
    """One explicit date with the same bounded edge fillers as times."""
    text=conversational_clock_text(text)
    text=re.sub(r'^saya (?:free|lapang|nak|mahu|pilih)\s+','',text)
    return exact_spoken_date(text)


def match_spoken_date(text, available_dates, today=None):
    """Resolve explicit, year-omitted, or relative Malay/English dates against offered dates."""
    explicit=spoken_date(text)
    if explicit is not None:
        return explicit if explicit in available_dates else None
    t=conversational_clock_text(text)
    t=re.sub(r'^(?:saya (?:free|lapang|nak|mahu|pilih)\s+|pada\s+|tarikh\s+|hari\s+)+','',t)
    ref=today or date.today()
    rel={'hari ini':0,'hari ni':0,'today':0,'esok':1,'besok':1,'tomorrow':1,'lusa':2}
    if t in rel:
        from datetime import timedelta
        target=(ref+timedelta(days=rel[t])).isoformat()
        return target if target in available_dates else None
    if t in WEEKDAY_ALIASES:
        wd=WEEKDAY_ALIASES[t]
        matches=[d for d in available_dates if date.fromisoformat(d).weekday()==wd]
        return matches[0] if matches else None
    short=re.fullmatch(r'(.+?)\s+('+'|'.join(MONTH_ALIASES)+r')',t)
    if short:
        day=malay_number(short[1])
        month=MONTH_ALIASES[short[2]]
        if day is not None:
            matches=[d for d in available_dates if date.fromisoformat(d).month==month and date.fromisoformat(d).day==day]
            return matches[0] if len(matches)==1 else None
    return None


def date_label(value):

    y,m,d=map(int,value.split('-'))

    return f'{d} {MONTHS[m-1]} {y}'
