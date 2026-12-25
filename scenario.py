"""Editable fictional clinic settings and approved FAQ templates."""
from datetime import date
import re
from pathlib import Path
from string import Template

from data.json_files import read_json

ROOT = Path(__file__).resolve().parent
DAY_KEYS = ('isnin','selasa','rabu','khamis','jumaat','sabtu','ahad')


def load():
    return read_json(ROOT/'clinic_data.json')


def is_derm(data):
    return data.get('scenario_id') in ('visklinik', 'dermklinik')


is_managed = is_derm


def clock(value):
    h,m=map(int,value.split(':'))
    label='pagi' if h<12 else 'tengah hari' if h<14 else 'petang' if h<19 else 'malam'
    return f'{h%12 or 12}.{m:02d} {label}'


def specialist_label(name):
    return name.removesuffix(" (rekaan)")


def fields(data):
    """All variable FAQ values come from this single editable master."""
    from engine import opening_answer
    doctors=data['specialists']
    hours=data['hours']; slot=data['appointment_settings']; policy=data['policies']
    first,second=doctors[:2]
    rosters=[]
    for doctor in doctors:
        parts=[]
        for entry in doctor['roster']:
            days=', '.join(DAY_KEYS[d].capitalize() for d in entry['weekdays'])
            sessions=' serta '.join(clock(a)+' hingga '+clock(b) for a,b in entry['sessions'])
            parts.append(days+': '+sessions)
        rosters.append('. '.join(parts)+'.')
    return {
        'clinic_name':data['name'],'hours_summary':opening_answer(data,''),
        'saturday_hours': ('tutup' if not hours.get('sabtu') else clock(hours['sabtu']['open'])+' hingga '+clock(hours['sabtu']['close'])),
        'sunday_hours': ('tutup' if not hours.get('ahad') else clock(hours['ahad']['open'])+' hingga '+clock(hours['ahad']['close'])),
        'holiday_policy':policy['holiday'],'lunch':clock(slot['lunch']['start'])+' hingga '+clock(slot['lunch']['end']),
        'city':data['location'],'address':data['full_address'],'phone':data['contact']['phone'],
        'whatsapp':data['contact']['whatsapp'],'email':data['contact']['email'],'website':data['contact']['website'],
        'consultation_scope':policy['consultation_scope'],'service_examples':policy['service_examples'],
        'procedures':policy['procedures'],'cosmetic_exclusions':policy['cosmetic_exclusions'],
        'test_results':policy['test_results'],'doctor_one':specialist_label(first['name']),'doctor_two':specialist_label(second['name']),
        'doctor_one_short':first['short_name'],'doctor_two_short':second['short_name'],
        'doctor_one_roster':rosters[0],'doctor_two_roster':rosters[1],
        'new_fee':data['consultation_price'],'followup_fee':data['followup_price'],
        'additional_fees':policy['additional_fees'],'discounts':policy['discounts'],
        'payment_methods':', '.join(data['payment_methods']),'deposit_policy':policy['deposit'],
        'panels':', '.join(data['insurance_panels']),'panel_policy':policy['panel_verification'],
        'other_panel_policy':policy['other_panels'],'self_pay':policy['self_pay'],
        'referral':policy['referral'],'visit_documents':policy['visit_documents'],
        'slot_minutes':str(slot['slot_minutes']),'horizon_days':str(slot['horizon_days']),
        'preview_minutes':str(slot['preview_minutes']),'changes':policy['changes'],
        'change_fees':policy['change_fees'],'arrival':policy['arrival'],'late':policy['late'],
        'minors':policy['minors'],'parking':data['parking'],'accessibility':policy['accessibility'],
        'wifi':policy['wifi'],'languages':policy['languages'],'safety':policy['safety'],
        'emergency_scope':policy['emergency_scope'],'medical_preparation':policy['medical_preparation']}


def faq_records(data):
    if data.get('fictional') is not True or data.get('approval',{}).get('status')!='accepted_development':
        raise ValueError('Senario mesti rekaan dan diterima sebagai versi pembangunan.')
    context=fields(data); records=[];seen=set()
    for item in data['faq_records']:
        if item.get('approved') is not True:continue
        identifier=item['id']
        if not re.fullmatch(r'(?:VIS|DERM)-FAQ-\d{3}',identifier) or identifier in seen:
            raise ValueError('ID FAQ klinik tidak sah atau berulang.')
        seen.add(identifier)
        answer=Template(item['answer_template']).substitute(context)
        if not 1<=len(answer)<=2200 or not item['question'].strip():raise ValueError('FAQ kosong atau terlalu panjang.')
        question=Template(item.get('question_template',item['question'])).substitute(context)
        records.append({**item,'answer':answer,'title':question,
            'content':answer,'topic':item['facet'],
            'information_status':'known','verification_status':'approved_fictional',
            'source':'clinic_data.json','source_revision':data['version'],'fictional':True})
    return records


def facets(question, data):
    """Conservative subjects for retrieval; each names a separate approved answer."""
    from engine import normalize,has
    t=normalize(question); found=[]
    def add(key):
        if key not in found:found.append(key)
    # Administrative inquiries containing medical terms must not be read as treatment advice.
    medical_request=has(t,('cadangkan','recommend','sesuai','dos','dose','diagnosis','diagnose','merawat','menyembuhkan','henti ubat','berhenti guna','stop ubat','stop medication','fast','berpuasa','patutkah','perlukah','should i','ketumbit','rawatan rumah','rawatan terbaik','nasihat rawatan','ubat apa','ubat titis apa','eye drops apa','what medicine','what treatment'))
    if has(t,('ubat','ubat titis','medicine','medication','prosedur','procedure','ujian','imbasan','test')) and has(t,('termasuk','merangkumi','include','includes','included','caj tambahan','additional cost','additional fee')) and not medical_request:add('fees_additional')
    elif has(t,('diskaun','discount','harga khas','promosi','promotion')):add('fees_discounts')
    elif has(t,('deposit','pay first')) and not has(t,('claim','insurance','insurans')):add('payment_deposit')
    elif has(t,('cara bayar','kaedah bayaran','payment method','pay guna','bayar guna','tunai','cash','credit card','debit','qr')):add('payment_methods')
    elif has(t,('harga','bayaran','bayar berapa','kena bayar','yuran','fee','fees','cost','kos','berapa kena','how much','caj','tarif')) and not has(t,('parking','letak kereta','cancel','batal','reschedule')):add('fees')

    if has(t,('surat rujukan','referral letter')):add('referral')
    listed_panels=tuple(p.casefold() for p in data.get('insurance_panels',[])) + tuple(p.split()[0].casefold() for p in data.get('insurance_panels',[]) if p.split())
    if has(t,('guarantee letter','guarantee','surat jaminan')):add('insurance_guarantee')
    elif has(t,('claim','tuntutan','reimbursement')):add('insurance_claim')
    elif has(t,('aia','prudential','allianz','great eastern','zurich','takaful','etiqa','pmcare')):add('insurance_other')
    elif has(t,('panel','insurance','insurans','coverage','medical card','kad perubatan') + listed_panels):add('insurance')

    if has(t,('alamat','address','poskod','postcode')):add('address')
    elif has(t,('lokasi','location','di mana','dekat mana','kat mana','where is','terletak')):add('location')
    if has(t,('whatsapp','wasap')):add('whatsapp')
    elif has(t,('telefon','phone','call','hubungi','nombor')):add('phone')
    if has(t,('email','e-mel','website','laman web')):add('online_contact')

    named_one=any(has(t,(name,)) for name in (data['specialists'][0]['name'],data['specialists'][0]['short_name'],'farah','nadia'))
    named_two=any(has(t,(name,)) for name in (data['specialists'][1]['name'],data['specialists'][1]['short_name'],'daniel','amir'))
    schedule=has(t,('jadual','schedule','sesi','bilakah','bila','available','hari','sabtu','isnin','selasa','rabu','khamis','jumaat'))
    live=has(t,('slot kosong','kekosongan','slot available','slot free','slot hari ini','hari ini','today','esok','tomorrow'))
    booking=has(t,('book','booking','tempah','temu janji','temujanji','appointment','jumpa','berjumpa','see doctor','see a doctor','see dr'))
    if named_one and schedule and not live and not has(t,('nak','mahu','want','book','tempah')):add('doctor_one_roster')
    elif named_two and schedule and not live and not has(t,('nak','mahu','want','book','tempah')):add('doctor_two_roster')
    elif named_one and booking:add('booking_doctor_one')
    elif live and (named_one or named_two or has(t,('doktor','doctor','pakar','slot'))):add('availability')
    elif has(t,('siapakah','siapa','senarai','list','who','which','apa','mana','nama','bertugas','ada')) and has(t,('doktor','doctor','doctors','pakar','dr','specialist','specialists')):add('doctors')
    elif has(t,('choose','pilih')) and has(t,('doctor','doktor','pakar')):add('doctor_selection')

    if has(t,('lasik','refraktif','kosmetik kelopak mata','pembedahan kelopak mata','blepharoplasty','botox','filler','laser','kosmetik','cosmetic')) and not medical_request:add('cosmetic')
    elif has(t,('imbasan retina','retina','oct','tekanan mata','medan penglihatan','biopsi','biopsy','krioterapi','cryotherapy','ujian tampalan','patch test')) and not medical_request:add('procedures')
    elif has(t,('keputusan ujian','keputusan imbasan','test result','results')):add('test_results')
    elif has(t,('katarak','cataract','glaukoma','glaucoma','mata diabetes','kencing manis','retinopati','mata kering','dry eye','penglihatan kabur','mata kabur','jerawat','ekzema','eczema','psoriasis')) and has(t,('konsultasi','consultation','consult','perkhidmatan','service','saringan','susulan','pemeriksaan','periksa','check mata','cek mata','ada buat','buat rawatan')) and not medical_request:add('consultation_examples')
    elif has(t,('perkhidmatan','service','services','specialty','kepakaran','oftalmologi','ophthalmology','penglihatan','kesihatan mata','pakar mata','rambut','kuku')):add('services')

    if has(t,('cuti umum','public holiday','holiday')):add('hours_holiday')
    elif has(t,('rehat','lunch','1.30','13:30','1:30')):add('hours_lunch')
    elif has(t,('pukul','waktu operasi','jam operasi','buka','tutup','open','close','closing','hours','isnin','selasa','rabu','khamis','jumaat','sabtu','ahad','saturday','sunday','friday')) and not (named_one or named_two or booking):add('hours')

    if has(t,('kerusi roda','wheelchair','akses','accessible','accessibility')):add('accessibility')
    elif has(t,('parking','letak kereta','car park','parkir')):add('parking')
    if has(t,('wifi','wi-fi','wi fi','internet tetamu')):add('wifi')
    if has(t,('bahasa','language','in malay','in english','malay and english')):add('languages')
    if has(t,('bawah 18','kanak','children','child','penjaga','guardian','minor','umur')):add('minors')
    if has(t,('dokumen','document','ic','passport','pengenalan')) and not has(t,('referral','rujukan')):add('documents')
    if has(t,('berapa awal','hadir awal','arrive early','sebelum waktu','before appointment')):add('arrival')
    if has(t,('lewat','late','terlambat')):add('late')

    if has(t,('new slot','slot baharu','slot baru')) and has(t,('fails','fail','taken','penuh','gagal')):add('change_failure')
    elif has(t,('cancel','batal','batalkan','membatalkan','pembatalan','reschedule','jadualkan semula','penjadualan semula','tukar','menukar','ubah','mengubah')):
        if has(t,('fee','fees','caj','bayaran','kos','charge')):add('change_fees')
        elif has(t,('reschedule','jadualkan semula','penjadualan semula','tukar','menukar','ubah','mengubah')):add('reschedule')
        else:add('cancel')
    if has(t,('preview','semak butiran','confirmed','confirm','sahkan','pengesahan')) and not has(t,('deposit','cancel','batal','reschedule')):add('confirmation')
    if has(t,('walk in','walk-in','tanpa temu janji','tanpa appointment','tanpa tempahan','terus datang')):add('walkin')
    elif has(t,('selang','interval','berapa lama lebih awal','30 hari','horizon')):add('booking_window')
    elif has(t,('maklumat diperlukan','maklumat yang diperlukan','required information','details needed')):add('booking_fields')
    if booking and not found:add('booking')
    return found


def calendar(data):
    path=ROOT/data['appointment_settings']['calendar_file']
    result=read_json(path)
    return result


def calendar_allows(day,data,calendar_data=None):
    cal=calendar_data or calendar(data)
    if not date.fromisoformat(cal['coverage_start'])<=day<=date.fromisoformat(cal['coverage_end']):return False
    return day.isoformat() not in cal['closed_dates']
