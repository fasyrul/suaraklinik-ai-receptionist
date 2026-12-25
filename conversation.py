"""Server-owned guided demo appointment flow; no model may author a DB action."""

import copy

from datetime import date

import re

import threading

import time

import uuid

import appointments as ap
from data.patient_profiles import ProfileError, appointments_by_last_four, patient_label

from engine import normalize, has, rule_intents, respond, clock_label
from spoken_input import choice_text, date_label, last_four_digits, match_spoken_date, spoken_date, spoken_number, spoken_time


class ConversationStore:
    def __init__(self,path=ap.DB_PATH,ttl=1800):
        self.path=path;self.ttl=ttl;self.sessions={};self.lock=threading.RLock()


    def reply(self,s,message,choices=()):
        s['choices']=[{'value':v,'label':label} for v,label in choices]
        return {'session_id':s['id'],'revision':s['revision'],'step':s['step'],
                'message':message,'choices':s['choices'],'completed':s['step']=='done',
                'appointment':s.get('result')}


    def prompt(self,s,prefix=''):
        step=s['step'];catalog=ap.catalog(self.path)
        choices=[]
        if step in ('idle','done'):
            message='Apakah urusan temu janji anda?'
            choices=[('book','Tempahan baharu'),('reschedule','Tukar masa temu janji'),('cancel','Batalkan temu janji')]
        elif step=='patient':
            message='Pilih profil pesakit latihan atau taip kod profil, contohnya P001.'
            choices=[(p['patient_id'],patient_label(p['alias'])+' ('+p['patient_id']+')') for p in catalog['patients']]
        elif step=='kind':
            message='Adakah ini konsultasi baharu atau susulan?'
            choices=list(catalog['types'].items())
        elif step=='doctor':
            message='Pilih pakar yang anda mahu jumpa.'
            choices=[(d['specialist_id'],ap.scenario.specialist_label(d['name'])) for d in catalog['specialists']]
        elif step=='reference':
            message='Sila masukkan empat digit terakhir IC latihan anda untuk menyemak temu janji aktif anda.'
        elif step=='choose_appointment':
            items=s.get('active_appointments',[])
            message='Anda mempunyai lebih daripada satu temu janji aktif. Pilih temu janji yang ingin diubah:'
            choices=[(item['appointment_id'],ap.scenario.specialist_label(item['specialist_name'])+' · '+date_label(item['slot_date'])+' · '+clock_label(item['slot_time'])) for item in items]
        elif step in ('date','time'):
            slots=ap.available_slots(s['doctor'],self.path)
            if s['op']=='reschedule':slots=[r for r in slots if r['slot_id']!=s['existing']['slot_id']]
            if step=='date':
                message='Pilih tarikh daripada slot tersedia. Sebut tarikh seperti esok, 16 Disember, atau pilih nombor pilihan.'
                choices=[(day,date_label(day)) for day in dict.fromkeys(r['slot_date'] for r in slots)]
            else:
                message='Pilih masa pada '+date_label(s['date'])+'.'
                choices=[(r['slot_id'],clock_label(r['slot_time'])) for r in slots if r['slot_date']==s['date']]
            if not choices:
                s['step']='date'
                message='Tiada slot yang sepadan sekarang. Taip “tukar masa” untuk semak semula atau “batal proses” untuk berhenti.'
        else:raise ValueError('Langkah perbualan tidak sah.')
        return self.reply(s,(prefix+'\n\n' if prefix else '')+message,choices)


    def preview(self,s):
        body={'operation':s['op']}
        if s['op']=='book':
            body.update(patient_id=s['patient'],appointment_type=s['kind'],slot_id=s['slot'])
            if 'patient_access' in s:body['patient_access']=s['patient_access']
        else:
            body['appointment_id']=s['existing']['appointment_id']
            if s['op']=='reschedule':body['slot_id']=s['slot']
        draft=ap.preview_action(body,self.path);s['preview']=draft['token'];s['step']='confirm'
        d=draft['details']
        label={'book':'Tempahan baharu','reschedule':'Perubahan masa','cancel':'Pembatalan'}[s['op']]
        patient_name=s.get('profile_name') or patient_label(d['patient_alias'])
        lines=[label, 'Pesakit: '+patient_name,'Pakar: '+ap.scenario.specialist_label(d['specialist_name']),
               'Jenis: '+ap.TYPES[d['appointment_type']],
               'Tarikh: '+date_label(d['slot_date']), 'Masa: '+clock_label(d['slot_time'])]
        if s['op']!='book':lines.insert(1,'Kod: '+d['appointment_id'])
        if s['op']=='reschedule':lines.extend(['Tarikh baharu: '+date_label(d['new_slot_date']),'Masa baharu: '+clock_label(d['new_slot_time'])])
        lines.append('Semakan sah selama '+str(draft['valid_for_minutes'])+' minit. Belum ada perubahan disimpan. Taip “sahkan” hanya jika semua butiran betul.')
        choices=[('sahkan','Sahkan')]
        if s['op']!='cancel':choices.append(('tukar masa','Tukar masa'))
        choices.append(('batal proses','Batal proses'))
        return self.reply(s,'\n'.join(lines),choices)


    def turn(self,body):
        if not isinstance(body,dict):raise ValueError('Permintaan tidak sah.')
        text=body.get('message','');rid=body.get('request_id');sid=body.get('session_id')
        if not isinstance(text,str) or len(text)>500 or not isinstance(rid,str) or not re.fullmatch(r'[a-f0-9-]{32,36}',rid):
            raise ValueError('Mesej atau kod permintaan tidak sah.')
        if sid is not None and (not isinstance(sid,str) or not re.fullmatch(r'[a-f0-9]{32}',sid)):
            raise ValueError('Kod sesi tidak sah.')
        with self.lock:
            tick=time.monotonic()
            for key in list(self.sessions):
                if tick-self.sessions[key]['touched']>self.ttl:del self.sessions[key]
            if sid:
                if sid not in self.sessions:raise ValueError('Sesi tamat atau pelayan dimulakan semula. Mulakan perbualan baharu.')
                s=self.sessions[sid]
                if rid in s['cache']:return copy.deepcopy(s['cache'][rid])
                if type(body.get('revision')) is not int or body['revision']!=s['revision']:
                    raise ValueError('Langkah telah berubah. Mulakan semula jika paparan tidak sepadan.')
            else:
                if len(self.sessions)>=128:raise ValueError('Terlalu banyak sesi aktif. Cuba sebentar lagi.')
                s={'id':uuid.uuid4().hex,'revision':0,'step':'idle','choices':[],'cache':{},'touched':tick}
                self.sessions[s['id']]=s
            s['touched']=tick;s['revision']+=1
            try:result=self.advance(s,text.strip())
            except ap.AppointmentError as error:
                # Failed previews/confirmations never become conversational success.
                s.pop('preview',None)
                if s['step']=='confirm':s['step']='reference' if s['op']=='cancel' else 'date'
                result=self.prompt(s,str(error))
            s['cache'][rid]=copy.deepcopy(result)
            if len(s['cache'])>32:del s['cache'][next(iter(s['cache']))]
            return result


    def advance(self,s,text):
        t=normalize(text).strip(' .,!?:;')
        if rule_intents(t) in (['medical'],['emergency']):
            answer=respond(text)['answer']
            return self.reply(s,answer+'\n\nUrusan belum diubah. Taip “teruskan” untuk kembali atau “batal proses” untuk berhenti.')
        if t in ('batal proses','hentikan proses','cancel process','stop'):
            s['step']='idle';s.pop('preview',None);s.pop('result',None);s.pop('active_appointments',None)
            return self.prompt(s,'Proses dihentikan. Tiada perubahan temu janji dibuat oleh langkah ini.')
        if t in ('teruskan','continue'):
            if s['step']=='confirm':return self.reply(s,'Sila semak butiran semakan yang dipaparkan sebelum ini. Taip “sahkan” untuk mengesahkan, atau “batal proses”.', [('sahkan','Sahkan'),('batal proses','Batal proses')])
            return self.prompt(s)
        if s['step']!='confirm' and has(t,('bukan','jangan','not',"don't",'dont')):
            return self.prompt(s,'Sila nyatakan pilihan yang anda mahu secara jelas, atau pilih butang di bawah.')
        if s['step'] in ('idle','done'):
            number=spoken_number(t)
            if number in (1,2,3):op={1:'book',2:'reschedule',3:'cancel'}[number]
            elif has(t,('reschedule','tukar masa','tukar temu janji','jadualkan semula')):op='reschedule'
            elif has(t,('cancel','batal','batalkan','pembatalan')):op='cancel'
            elif has(t,('book','tempah','tempahan','temu janji','temujanji','appointment')):op='book'
            else:return self.prompt(s)
            s.update(op=op,step='patient' if op=='book' else 'reference');s.pop('result',None);s.pop('preview',None)
            return self.prompt(s)
        if t in ('tukar masa','change time') and s.get('op') in ('book','reschedule') and 'doctor' in s:
            s.pop('preview',None);s['step']='date'
            return self.prompt(s,'Semakan lama tidak akan digunakan. Pilih tarikh dan masa semula.')
        if has(t,('tukar doktor','tukar pakar','change doctor')) and s.get('op')=='book' and s['step'] in ('date','time','confirm'):
            s.pop('preview',None);s['step']='doctor'
            return self.prompt(s,'Baik, sila pilih pakar lain.')
        if t in ('kembali','balik','back','langkah sebelum','undo') and s['step'] in ('doctor','date','time','confirm'):
            s.pop('preview',None)
            prev={'doctor':'kind','date':'doctor' if s.get('op')=='book' else 'reference','time':'date','confirm':'time' if s.get('op')!='cancel' else 'reference'}
            s['step']=prev[s['step']]
            return self.prompt(s,'Baik, kita kembali ke langkah sebelumnya.')
        if s['step']=='confirm':
            if t not in ('sahkan','confirm','ya sahkan','sahkan tempahan','sahkan perubahan','sahkan pembatalan'):
                return self.reply(s,'Belum disahkan. Taip “sahkan”, “tukar masa” atau “batal proses”.',[(x['value'],x['label']) for x in s['choices']])
            result=ap.confirm_action(s['preview'],True,self.path);s.pop('preview',None)
            if not result['success']:
                s['step']='reference' if s['op']=='cancel' else 'date'
                return self.prompt(s,result['message'])
            s['result']=result['appointment'];s['step']='done';d=result['appointment']
            return self.prompt(s,result['message']+'\nKod: '+d['appointment_id']+'\nPakar: '+ap.scenario.specialist_label(d['specialist_name'])+'\nTarikh: '+date_label(d['slot_date'])+'\nMasa: '+clock_label(d['slot_time'])+'\nStatus: '+{'confirmed':'Disahkan','cancelled':'Dibatalkan'}.get(d['status'],d['status']))
        if s['step']=='reference':
            refs=re.findall(r'\bA-[A-F0-9]{10}\b',text.upper())
            if len(refs)==1:
                existing=ap.find_appointment(refs[0],self.path)
                if existing['status']!='confirmed':return self.prompt(s,'Temu janji ini sudah dibatalkan. Masukkan nombor lain atau “batal proses”.')
                return self.select_existing(s,existing)
            digits=last_four_digits(t)
            if not digits:return self.prompt(s,'Masukkan empat digit terakhir IC latihan anda atau kod temu janji yang lengkap.')
            try:found=appointments_by_last_four(digits,self.path,active_only=True)
            except ProfileError as error:return self.prompt(s,str(error))
            items=found['appointments']
            if not items:return self.prompt(s,'Tiada temu janji aktif ditemui untuk profil '+found['name']+'. Cuba nombor lain atau “batal proses”.')
            s['profile_name']=found['name']
            if len(items)==1:return self.select_existing(s,items[0],found['name'])
            s['active_appointments']=items;s['step']='choose_appointment'
            return self.prompt(s,'Terima kasih, '+found['name']+'.')
        choices=s['choices'];selected=None
        number=spoken_number(t)
        if number is not None and 1<=number<=len(choices):selected=choices[number-1]['value']
        for choice in choices:
            cleaned=re.sub(r'^(?:pada|pukul|jam)\s+','',choice_text(t))
            if t==normalize(choice['value']) or cleaned==choice_text(choice['label']):selected=choice['value']
        step=s['step']
        if step=='patient':
            matches=[x['value'] for x in choices if has(t,(x['value'].casefold(),ap.DEMO_PATIENTS[x['value']].casefold()))]
            if len(matches)==1:selected=matches[0]
            spoken=re.fullmatch(r'pesakit (?:demo |nombor )?(.+)',t)
            if spoken:
                number=spoken_number(spoken[1]);pid=f'P{number:03d}' if number is not None else ''
                if pid in ap.DEMO_PATIENTS:selected=pid
        elif step=='kind':
            is_new=has(t,('baharu','baru','new','kali pertama','pertama kali','first time'))
            is_follow=has(t,('susulan','follow up','followup','repeat'))
            if is_new and is_follow:selected=None
            elif is_new:selected='new'
            elif is_follow:selected='followup'
        elif step=='doctor':
            doctors=ap.catalog(self.path)['specialists']
            matches=[d['specialist_id'] for d in doctors if has(t,(normalize(d['name']),normalize(d['name'].split()[1])))]
            if len(matches)==1:selected=matches[0]
        elif step=='date':
            day=match_spoken_date(t,[x['value'] for x in choices],ap.now().date())
            if day is not None:
                selected=day
        elif step=='time':
            clock=spoken_time(t)
            if clock is not None:
                matches=[x['value'] for x in choices if clock==x['value'][-4:-2]+':'+x['value'][-2:]]
                selected=matches[0] if len(matches)==1 else None
        if selected is None:
            if step=='time':return self.prompt(s,'Saya belum dapat memadankan satu masa yang tersedia. Nyatakan satu masa yang anda mahu, contohnya pukul dua setengah petang, atau pilih butang di bawah.')
            return self.prompt(s,'Saya belum dapat memadankan pilihan itu. Sila pilih salah satu pilihan atau taip nombornya.')
        if step=='choose_appointment':
            match=next((item for item in s.get('active_appointments',[]) if item['appointment_id']==selected),None)
            if match:return self.select_existing(s,match,s.get('profile_name',''))
        if step=='patient':s['patient']=selected;s['step']='kind'
        elif step=='kind':s['kind']=selected;s['step']='doctor'
        elif step=='doctor':s['doctor']=selected;s['step']='date'
        elif step=='date':s['date']=selected;s['step']='time'
        elif step=='time':s['slot']=selected;return self.preview(s)
        return self.prompt(s)

    def select_existing(self,s,existing,name=''):
        s['existing']=existing;s['doctor']=existing['specialist_id'];s.pop('active_appointments',None)
        if s['op']=='cancel':return self.preview(s)
        s['step']='date'
        lead=('Terima kasih, '+name+'. ') if name else ''
        return self.prompt(s,lead+'Temu janji anda dengan '+ap.scenario.specialist_label(existing['specialist_name'])+' pada '+date_label(existing['slot_date'])+', '+clock_label(existing['slot_time'])+' ditemui. Pilih slot baharu.')





STORE=ConversationStore()
