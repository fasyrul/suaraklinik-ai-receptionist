"""Browser receptionist for clinic questions and appointments."""
import re
from conversation import ConversationStore, normalize, rule_intents
from engine import respond
from data import natural_chat
from data.patient_profiles import ProfileError, check_profile, verified_patient
from spoken_input import last_four_digits

SPOKEN_CONFIRMATION = {
    'book': 'sahkan tempahan',
    'reschedule': 'sahkan perubahan',
    'cancel': 'sahkan pembatalan',
}

SUBJECT = r'(?:saya|i)'
REQUEST = rf'(?:(?:boleh(?:kah)? )?(?:{SUBJECT} )?(?:nak|mahu|ingin)|boleh(?:kah)?(?: (?:{SUBJECT}|tolong))?|tolong|i (?:want to|would like to)|can i) '
POLITE_END = r'(?: (?:boleh(?: tak)?|ya|lah|please))?'
CLINIC = r'(?:klinik|clinik|(?:the )?clinic|visklinik|dermklinik)(?: (?:ini|ni))?'
ASK = r'(?:tanya|bertanya|bertanyakan|ask)'
FAQ_REQUEST = (
    rf'(?:faq|soalan faq|(?:{REQUEST})?{ASK}'
    rf'(?: (?:soalan(?: faq| {CLINIC})?|faq|(?:tentang|pasal|mengenai|about) {CLINIC}))?){POLITE_END}'
)
BOOK_REQUEST = (
    rf'(?:(?:{REQUEST})?(?:buat |membuat )?(?:book|booking|tempah)(?: (?:an? )?'
    r'(?:appointment|temu ?janji|janji temu|consultation|konsultasi|konsultation))?'
    rf'|(?:{REQUEST}(?:buat |membuat )?|(?:buat|membuat) )(?:tempahan|temu ?janji|janji temu|appointment)'
    rf'|(?:{REQUEST})?(?:buat|membuat) (?:consultation|konsultasi))(?: baharu| baru)?{POLITE_END}'
)
END_REQUEST = (
    rf'(?:itu sahaja|itu saja|setakat itu sahaja|tiada lagi|tak ada lagi'
    rf'|(?:tak ada|tiada|takde|tak ada lagi) soalan(?: lagi| dah| lain)?'
    rf'|(?:{REQUEST})?(?:tamat|tamatkan|hentikan|tutup) (?:sesi|panggilan)(?: (?:ini|ni))?'
    rf'|(?:{REQUEST})?(?:end|stop|close) (?:(?:this|the) )?(?:session|call))'
    rf'{POLITE_END}(?: terima kasih)?'
)

def menu_choice(text, flow):
    """Exact bounded navigation grammar; numbers mean current menu choices only."""
    t=transition_text(text)
    back=r'(?:kembali ke+ |balik ke |ke )?menu utama'
    if re.fullmatch(back,t):return 'menu utama'
    if flow=='faq':
        if re.fullmatch(FAQ_REQUEST,t):return 'faq'
        if re.fullmatch(r'(?:pilihan |nombor )?(?:2|dua)(?: (?:buat temu janji|tempahan baharu))?',t):return 'book'
        if re.fullmatch(r'(?:pilihan |nombor )?(?:3|tiga)(?: (?:tamat panggilan|tamat sesi|tak ada soalan terima kasih))?',t):return 'end'
        if re.fullmatch(r'(?:(?:pilihan |nombor )?(?:1|satu))(?: '+back+r')?',t):return 'menu utama'
        return None
    if flow=='appointment':
        if re.fullmatch(FAQ_REQUEST,t):return 'faq'
        return None
    if flow!='menu':return None
    if re.fullmatch(r'(?:pilihan |nombor )?(?:3|tiga)(?: (?:tamat panggilan|tamat sesi|tak ada soalan terima kasih))?',t):return 'end'
    appointment=r'(?:appointment|temu janji|mengurus temu janji|saya (?:nak|mahu) (?:buat|membuat) (?:appointment|temu janji))'
    for number,word,label,value in [('1','satu',FAQ_REQUEST,'faq'),('2','dua',appointment,'appointment')]:
        if re.fullmatch(r'(?:(?:pilihan |nombor )?(?:'+number+'|'+word+'))(?: '+label+r')?',t) or re.fullmatch(label,t):return value
    return None

def transition_text(text):
    t=normalize(re.sub(r'[,.!?;:]',' ',text))
    t=re.sub(r'^(?:(?:a{2,}|a+h+|e+r+m*|h+m+|um+|uh+|oh+|okay|okey|ok|baik|baiklah|faham|terima kasih|hai|hi|hello|helo|kalau macam tu|so|jadinya)\s+)+','',t)
    return t


def natural_action(text):
    t=transition_text(text)
    if re.fullmatch(END_REQUEST,t):return 'end'
    if re.search(r"\b(?:tak|tidak|taknak|takpelah|jangan|bukan|do not|don't)\b", t) and not re.search(r'\b(?:tak|tidak) (?:dapat|boleh) hadir\b|\b(?:tak|tidak) boleh datang\b', t):
        return None
    # Strip attached Malay particles (e.g. janjilah, bookinglah) and trailing urgency words
    t_clean = re.sub(r'(janji|appointment|booking|book|tempah|tempahan|konsultasi|consultation)(?:lah|la|je|ja|ni|tu)\b', r'\1', t)
    t_clean = re.sub(r'(?:\s+(?:sekarang|hari ini|hari ni|esok|lusa|nanti|cepat|dulu|sahaja|saja|lah|la|ya|please|boleh(?: tak)?|minggu depan|minggu ni))+$', '', t_clean).strip()
    is_question = bool(re.search(r'\b(?:tanya|berapa|bila|bagaimana|macam mana|cara|walk ?in|syarat|yuran|harga|caj|lewat|fee|fees|how)\b', t_clean) or '?' in text)
    if re.fullmatch(rf'(?:{REQUEST})?(?:tukar|ubah|reschedule|jadualkan semula) (?:(?:tarikh|masa|slot) )?(?:temu ?janji|janji temu|appointment|booking)(?: saya)?{POLITE_END}',t_clean):return 'reschedule'
    if not is_question and re.search(r'\b(?:nak|mahu|ingin|tolong|boleh|want to|would like to)\b.{0,24}\b(?:tukar|ubah|reschedule|jadualkan semula|pindah(?:kan)?|tangguh(?:kan)?)\b.{0,24}\b(?:tarikh|masa|slot|temu ?janji|appointment|booking)\b', t_clean):
        return 'reschedule'
    if re.fullmatch(rf'(?:{REQUEST})?(?:batal|batalkan|cancel) (?:temu ?janji|janji temu|appointment|booking)(?: saya)?{POLITE_END}',t_clean):return 'cancel'
    if not is_question and (re.search(r'\b(?:nak|mahu|ingin|tolong|boleh|want to|would like to)\b.{0,24}\b(?:batal(?:kan)?|cancel)\b', t_clean) or re.search(r'\b(?:tak|tidak) (?:boleh|dapat) (?:datang|hadir)\b.*\b(?:batal(?:kan)?|cancel)\b', t_clean)):
        return 'cancel'
    if re.fullmatch(BOOK_REQUEST,t) or re.fullmatch(BOOK_REQUEST,t_clean):return 'book'
    if not is_question and re.search(r'\b(?:nak|mahu|ingin|tolong|boleh|want to|would like to)\b.{0,24}\b(?:buat |membuat )?(?:temu ?janji|janji temu|appointment|booking|book|tempah(?:an)?)\b', t_clean) and not re.search(r'\b(?:batal(?:kan)?|pembatalan|cancel|tukar|ubah|reschedule)\b', t_clean):
        return 'book'
    return None

class ReceptionistStore(ConversationStore):
    def turn(self,body):
        # Store model per request under the same lock as the existing session turn.
        model=body.get('model','') if isinstance(body,dict) else ''
        if not isinstance(model,str) or len(model)>200:raise ValueError('Model tidak sah.')
        with self.lock:
            self.request_model=model
            self.hands_free=isinstance(body,dict) and body.get('input_mode')=='hands_free'
            try:
                return super().turn(body)
            finally:
                self.hands_free=False

    def reply(self,s,message,choices=()):
        if self.hands_free and s['step']=='confirm':
            phrase=SPOKEN_CONFIRMATION[s['op']]
            message=re.sub(r'Taip “sahkan” hanya jika semua butiran betul\.',f'Sebut “{phrase}” hanya jika semua butiran betul.',message)
        result=super().reply(s,message,choices)
        result['call_active']=s.get('call_active',False)
        if s['step']=='confirm':
            result['spoken_confirmation']=SPOKEN_CONFIRMATION[s['op']]
        return result

    def prompt(self,s,prefix=''):
        lead=prefix+'\n\n' if prefix else ''
        if s['step']=='patient':
            if s.get('awaiting_last_four'):
                return self.ask_last_four(s,lead)
            result=self.reply(s,lead+'Pernahkah anda berdaftar dengan VisKlinik? Sebut pernah atau belum.')
            result['profile_required']=True
            return result
        if s['step']=='reference':
            result=self.reply(s,lead+'Sebut atau taip empat digit terakhir IC latihan anda untuk menyemak temu janji aktif anda.')
            return {**result,'profile_required':True,'profile_mode':'lookup'}
        if s.get('call_active') and s['step'] in ('idle','done') and s.get('flow')!='appointment':
            if s.get('flow')=='faq':
                message='Ada lagi yang boleh saya bantu?' if prefix else 'Boleh, apa yang anda ingin tahu tentang klinik?'
                return self.reply(s,lead+message,[('menu utama','Kembali ke menu utama'),('saya nak book','Buat temu janji'),('tak ada soalan terima kasih','Tamat sesi')])
            message='' if prefix.startswith('Selamat datang') else 'Ada lagi yang boleh saya bantu?' if s.get('helped') else 'Anda ingin bertanya tentang klinik atau mengurus temu janji?'
            return self.reply(s,(lead+message).strip(),[('faq','Tanya tentang klinik'),('appointment','Mengurus temu janji'),('tak ada soalan terima kasih','Tamat sesi')])
        return super().prompt(s,prefix)

    def remember(self, s, role, text):
        log = s.setdefault('chat_log', [])
        log.append((role, text))
        if len(log) > 10:
            del log[:-10]

    def chat_reply(self, s, text):
        msg = natural_chat.natural_reply(text, s.get('chat_log', []), self.request_model)
        if not msg:
            return None
        s['helped'] = True
        self.remember(s, 'user', text)
        self.remember(s, 'assistant', msg)
        choices = (
            [('menu utama', 'Kembali ke menu utama'), ('saya nak book', 'Buat temu janji'), ('tak ada soalan terima kasih', 'Tamat sesi')]
            if s.get('flow') == 'faq'
            else [('faq', 'Tanya tentang klinik'), ('appointment', 'Mengurus temu janji'), ('tak ada soalan terima kasih', 'Tamat sesi')]
        )
        return self.reply(s, msg, choices)

    def answer_question(self,s,text):
        answer=respond(text,model=self.request_model,answer_mode='rag')
        s['helped']=True
        spoken_ans=answer['answer']
        if self.request_model and answer.get('answer_method') in ('rag_grounded','rag_source_fallback'):
            spoken_ans=natural_chat.polish_faq_reply(text,spoken_ans,self.request_model)
        self.remember(s,'user',text)
        self.remember(s,'assistant',spoken_ans)
        if s['step']=='confirm':
            result=self.reply(s,spoken_ans+'\n\nKita sambung semakan tadi. Tempahan belum disahkan. Semak butiran sebelumnya; taip sahkan hanya jika betul, tukar masa atau batal proses.',[(c['value'],c['label']) for c in s['choices']])
        elif self.request_model and s['step'] in ('idle','done'):
            choices=[('menu utama','Kembali ke menu utama'),('saya nak book','Buat temu janji'),('tak ada soalan terima kasih','Tamat sesi')]
            result=self.reply(s,spoken_ans,choices)
        else:
            resume='\n\nKita sambung urusan temu janji tadi.' if s['step'] not in ('idle','done') else ''
            result=self.prompt(s,spoken_ans+resume)
        result['faq']=answer
        return result

    def advance(self,s,text):
        t=normalize(text).strip(' .,!?:;')
        if t in ('hubungi visklinik','hubungi dermklinik') and not s.get('call_active'):
            s['call_active']=True;s['step']='idle';s['flow']='menu'
            return self.prompt(s,'Selamat datang ke VisKlinik. Saya pembantu maya klinik. Ada apa yang boleh saya bantu hari ini?')
        if not s.get('call_active'):
            return self.reply(s,'Tekan Mulakan sesi untuk berhubung dengan kaunter digital.')
        navigation=menu_choice(text,s.get('flow'))
        action=natural_action(text) or (navigation if navigation in ('book','end') else None)
        if action=='end':
            had_draft=bool(s.get('preview'))
            s.pop('preview',None);s.pop('result',None);s.pop('awaiting_last_four',None);s.pop('active_appointments',None);s['step']='idle';s['call_active']=False
            message='Terima kasih kerana menghubungi VisKlinik. Semoga urusan anda dipermudahkan.'
            if had_draft:message+=' Draf yang belum disahkan tidak disimpan sebagai tempahan.'
            return self.reply(s,message)
        # Safety takes priority at every live-call stage, including the menu.
        intents=rule_intents(t)
        if 'emergency' in intents:
            return self.answer_question(s,text)
        if 'medical' in intents and not (action in ('book','reschedule','cancel') and not re.search(r'\b(?:ubat|eye drops|eyedrops|dos|dose|diagnos|simptom|cadangkan|recommend|patutkah|rawatan rumah|krim|salap|medicine|medication|treatment|jangkitan|ketumbit)\b', t)):
            return self.answer_question(s,text)
        if s['step'] in ('idle','done') and 'booking' in intents:
            if re.search(r"\b(?:(?:tak|tidak|taknak|jangan|bukan)(?: (?:nak|mahu|ingin))?|do not|don't) (?:nak )?(?:buat |membuat )?(?:book|booking|tempah|tempahan|appointment|temu janji)\b", t):
                return self.prompt(s, 'Baik. Ada urusan lain yang boleh saya bantu?')
        if action in ('book','reschedule','cancel'):
            if s['step'] not in ('idle','done'):
                if s['step']=='confirm':
                    return self.reply(s,'Urusan sebelumnya masih belum selesai. Semak butiran dahulu, atau taip batal proses sebelum memulakan urusan lain.',[(c['value'],c['label']) for c in s['choices']])
                return self.prompt(s,'Urusan sebelumnya masih belum selesai. Teruskan langkah ini atau taip batal proses sebelum memulakan urusan lain.')
            s['flow']='appointment';s['step']='idle'
            s.pop('awaiting_last_four',None);s.pop('active_appointments',None);s.pop('profile_name',None)
            return super().advance(s,{'book':'book','reschedule':'reschedule','cancel':'batalkan temu janji'}[action])
        if navigation=='menu utama':
            s.pop('preview',None);s.pop('active_appointments',None);s['step']='idle';s['flow']='menu'
            return self.prompt(s,'Baik, kita kembali ke menu utama.')
        if navigation=='faq' and s['step'] in ('idle','done'):
            s['flow']='faq';s['step']='idle';return self.prompt(s)
        if s.get('flow')=='menu' and s['step'] in ('idle','done'):
            if navigation=='appointment':
                s['flow']='appointment';s['step']='idle';return self.prompt(s)
            if natural_chat.is_clinic_query(text,intents) or (not self.request_model and (re.search(r'\b(berapa|bila|adakah|apakah|kenapa|bagaimana|termasuk|yuran|where|what|when|how)\b',t) or '?' in text)):
                s['flow']='faq';s['step']='idle';return self.answer_question(s,text)
            natural=self.chat_reply(s,text)
            if natural:return natural
            if re.fullmatch(r'(?:assalamualaikum|salam|hai|hi|hello|helo|selamat (?:pagi|tengah hari|petang|sejahtera))',t):
                return self.prompt(s,'Waalaikumussalam, selamat datang ke VisKlinik!' if 'salam' in t else 'Hai, selamat datang ke VisKlinik!')
            if re.fullmatch(r'(?:terima kasih(?: banyak)?|thanks|thank you|tq)',t):
                return self.prompt(s,'Sama-sama! Ada perkara lain yang boleh saya bantu?')
            return self.prompt(s,'Saya belum pasti urusan anda. Nyatakan soalan klinik atau pilih satu urusan.')
        if s.get('flow')=='faq':
            if not natural_chat.is_clinic_query(text,intents):
                natural=self.chat_reply(s,text)
                if natural:return natural
            return self.answer_question(s,text)
        intents=rule_intents(t)
        question=bool(re.search(r'\b(berapa|bila|adakah|apakah|kenapa|bagaimana|termasuk|panel|harga|yuran|parking|where|what|when|how)\b',t) or '?' in text)
        safety=any(i in ('medical','emergency') for i in intents)
        # Exact workflow commands and offered choices retain their old semantics.
        command=t in ('batal proses','hentikan proses','cancel process','stop','teruskan','continue','tukar masa','change time','kembali','balik','back','undo','sahkan','confirm','ya sahkan','sahkan tempahan','sahkan perubahan','sahkan pembatalan') or bool(re.search(r'\b(?:tukar doktor|tukar pakar|change doctor)\b', t))
        if not command and (question or safety):
            return self.answer_question(s,text)
        if s['step']=='patient' and not command:
            return self.patient_step(s, transition_text(text))
        if s['step']=='reference' and not command and not re.search(r'\bA-[A-F0-9]{10}\b', text.upper()):
            text = transition_text(text)
        if s.get('patient_access') and s['op']=='book' and s['step'] not in ('idle','done') and t not in ('batal proses','hentikan proses','cancel process','stop'):
            try:
                verified_patient(s['patient_access'])
            except ProfileError as error:
                s.pop('preview',None)
                s['step']='patient'
                return self.prompt(s,str(error))
        if self.hands_free and s['step']=='confirm':
            phrase=SPOKEN_CONFIRMATION[s['op']]
            spoken=transition_text(text)
            if spoken in (phrase, 'ya '+phrase):
                text=phrase
            elif t not in ('tukar masa','change time','batal proses','hentikan proses','cancel process','stop','teruskan','continue'):
                return self.reply(s,'Belum disahkan. Jika butiran tadi betul, sebut '+phrase+'.',
                    [(c['value'],c['label']) for c in s['choices']])
        result=super().advance(s,text)
        if result['step'] in ('idle','done') and t not in ('appointment','temu janji'):
            s['flow']='menu'
            s['helped']=True
            result=self.prompt(s,result['message'].replace('\n\nApakah urusan temu janji anda?',''))
        return result

    def patient_step(self, s, text):
        yes_exact = ('ya', 'yes', 'pernah', 'ya pernah', 'pernah berdaftar', 'saya pernah berdaftar',
                     'pesakit lama', 'dah daftar', 'sudah daftar', 'sudah berdaftar', 'saya dah daftar', 'saya sudah berdaftar')
        no_exact = ('tidak', 'no', 'belum', 'belum pernah', 'tak pernah', 'tidak pernah', 'belum berdaftar',
                    'saya belum berdaftar', 'pesakit baharu', 'pesakit baru', 'kali pertama', 'first time')
        if text in no_exact or re.search(r'\b(?:belum pernah|tak pernah|tidak pernah|belum (?:ber)?daftar|kali pertama|first time)\b', text):
            result = self.reply(s, 'Sila buka halaman Daftar pesakit di laman web VisKlinik dan isi profil anda. '
                                   'Selepas daftar, kembali ke kaunter digital dan sebut sudah daftar.')
            return {**result, 'profile_required': True, 'profile_mode': 'register'}
        if text in yes_exact or re.search(r'\b(?:pernah (?:datang|daftar|berdaftar)|dah (?:pernah|daftar)|sudah (?:pernah|daftar|berdaftar)|pesakit lama)\b', text):
            return self.ask_last_four(s)
        digits = last_four_digits(text)
        if not digits:
            return self.ask_last_four(s) if s.get('awaiting_last_four') else self.prompt(s)
        try:
            profile = check_profile({'operation': 'lookup_last_four', 'last_four': digits},
                                    self.path, include_history=False)
            s['patient'] = verified_patient(profile['patient_access'])
        except ProfileError:
            return self.ask_last_four(s, 'Tiada profil yang sepadan. ')
        s.pop('awaiting_last_four', None)
        s.update(patient_access=profile['patient_access'], profile_name=profile['name'], step='kind')
        result = self.prompt(s, 'Terima kasih, ' + profile['name'] + '. Saya jumpa profil anda.')
        return {**result, 'profile_matched': True}

    def ask_last_four(self, s, prefix=''):
        s['awaiting_last_four'] = True
        result = self.reply(s, prefix + 'Sebut atau taip empat digit terakhir IC latihan anda sahaja.')
        return {**result, 'profile_required': True, 'profile_mode': 'lookup'}


STORE=ReceptionistStore()
