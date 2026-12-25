'use strict';
let appointmentSlots=[], changeSlots=[], selectedAppointment=null, pendingAppointment=null;
let bookingLoad=0, changeLoad=0, previewGeneration=0;
let bookingAccess=null;
const appointmentLabels={book:'Tempahan baharu',cancel:'Pembatalan',reschedule:'Perubahan masa'};
const statusLabels={confirmed:'Disahkan',cancelled:'Dibatalkan'};
function appointmentTime(value){const [h,m]=value.split(':').map(Number);return `${h%12||12}.${String(m).padStart(2,'0')} ${h<12?'pagi':h<14?'tengah hari':h<19?'petang':'malam'}`;}
function appointmentDate(value){return new Intl.DateTimeFormat('ms-MY',{weekday:'short',day:'numeric',month:'short',year:'numeric'}).format(new Date(value+'T12:00:00'));}
function fillOptions(id,items,selected=''){
  const select=$(id);select.replaceChildren();
  if(!items.length){const option=textElement('option','Tiada slot tersedia');option.value='';select.append(option);select.disabled=true;return;}
  select.disabled=false;items.forEach(([value,label])=>{const option=textElement('option',label);option.value=value;select.append(option);});
  if(items.some(item=>item[0]===selected))select.value=selected;
}
function clearAppointmentPreview(){previewGeneration++;pendingAppointment=null;$('confirmation').hidden=true;}
function appointmentTab(manage){clearAppointmentPreview();$('appointmentStatus').textContent='';$('bookingProfile').hidden=manage;$('bookForm').hidden=manage||!bookingAccess;$('managePane').hidden=!manage;$('tabBook').classList.toggle('active',!manage);$('tabManage').classList.toggle('active',manage);$('tabBook').setAttribute('aria-pressed',String(!manage));$('tabManage').setAttribute('aria-pressed',String(manage));$('appointmentOutcome').hidden=true;}
function fillTimes(manage){
  const slots=manage?changeSlots:appointmentSlots;const day=$(manage?'newDate':'slotDate').value;const id=manage?'newTime':'slotTime';
  fillOptions(id,slots.filter(slot=>slot.slot_date===day).map(slot=>[slot.slot_id,appointmentTime(slot.slot_time)]));
  if(!manage)$('previewBook').disabled=!bookingAccess||!$(id).value;
  else $('previewReschedule').disabled=!$(id).value||!selectedAppointment||selectedAppointment.status!=='confirmed';
}
async function loadBookingSlots(){
  const generation=++bookingLoad;const sid=$('specialist').value;const previous=$('slotDate').value;
  clearAppointmentPreview();$('previewBook').disabled=true;$('slotStatus').textContent='Menyemak slot…';
  try{const data=await request('/api/appointments/slots?specialist_id='+encodeURIComponent(sid));if(generation!==bookingLoad)return;appointmentSlots=data.slots;
    fillOptions('slotDate',[...new Set(appointmentSlots.map(slot=>slot.slot_date))].map(day=>[day,appointmentDate(day)]),previous);fillTimes(false);
    $('slotStatus').textContent=appointmentSlots.length?appointmentSlots.length+' slot tersedia. Kekosongan disemak semula semasa pengesahan.':'Tiada slot akan datang untuk pakar ini.';
  }catch(error){if(generation===bookingLoad){appointmentSlots=[];fillOptions('slotDate',[]);fillOptions('slotTime',[]);$('slotStatus').textContent=error.message;}}
}
async function loadChangeSlots(){
  const generation=++changeLoad;if(!selectedAppointment)return;
  $('previewReschedule').disabled=true;
  const data=await request('/api/appointments/slots?specialist_id='+encodeURIComponent(selectedAppointment.specialist_id));
  if(generation!==changeLoad)return;changeSlots=data.slots;
  fillOptions('newDate',[...new Set(changeSlots.map(slot=>slot.slot_date))].map(day=>[day,appointmentDate(day)]));fillTimes(true);
}
function addDetail(list,label,value){list.append(textElement('dt',label),textElement('dd',value));}
function renderAppointmentDetails(id,item){const list=$(id);list.replaceChildren();
  if(item.appointment_id)addDetail(list,'Kod temu janji',item.appointment_id);
  addDetail(list,'Pesakit',item.profile_name||patientLabel(item.patient_alias));addDetail(list,'Pakar',specialistLabel(item.specialist_name));addDetail(list,'Jenis',item.appointment_type==='followup'?'Susulan':'Konsultasi baharu');
  addDetail(list,item.new_slot_date?'Masa asal':'Tarikh dan masa',appointmentDate(item.slot_date)+' · '+appointmentTime(item.slot_time));
  if(item.new_slot_date)addDetail(list,'Masa baharu',appointmentDate(item.new_slot_date)+' · '+appointmentTime(item.new_slot_time));
  if(item.status)addDetail(list,'Status',statusLabels[item.status]||item.status);
}
async function selectFoundAppointment(item,profileName=''){
  clearAppointmentPreview();selectedAppointment=item;
  renderAppointmentDetails('existingDetails',selectedAppointment);$('appointmentDetails').hidden=false;
  const active=selectedAppointment.status==='confirmed';$('previewCancel').disabled=!active;
  if(active)await loadChangeSlots();else{changeSlots=[];fillOptions('newDate',[]);fillOptions('newTime',[]);$('previewReschedule').disabled=true;}
  const prefix=profileName?'Profil '+profileName+': ':'';
  $('appointmentStatus').textContent=prefix+(active?'Tempahan ditemukan. Pilih urusan dan semak butiran dahulu.':'Tempahan ini telah dibatalkan.');
}
async function refreshAppointmentList(){
  const list=$('appointmentList');if(!list)return;
  const data=await request('/api/appointments/list');list.replaceChildren();
  if(!data.appointments.length){list.append(textElement('p','Belum ada tempahan.','muted'));return;}
  data.appointments.forEach(item=>{const card=document.createElement('article');card.className='record-card';const button=textElement('button',item.appointment_id);button.type='button';button.addEventListener('click',async()=>{appointmentTab(true);location.hash='appointments';$('reference').value=item.appointment_id;await lookupAppointment();});card.append(button,textElement('span',statusLabels[item.status]||item.status,'record-status'),textElement('p',patientLabel(item.patient_alias)+' · '+specialistLabel(item.specialist_name)),textElement('p',appointmentDate(item.slot_date)+' · '+appointmentTime(item.slot_time),'muted'));list.append(card);});
}
async function lookupAppointment(){
  clearAppointmentPreview();$('appointmentDetails').hidden=true;$('appointmentOutcome').hidden=true;selectedAppointment=null;
  const picker=$('profileAppointments');if(picker){picker.hidden=true;picker.replaceChildren();}
  $('appointmentStatus').textContent='Menyemak profil dan temu janji…';
  try{const data=await request('/api/appointments/find?reference='+encodeURIComponent($('reference').value.trim().toUpperCase()));
    const items=data.appointments&&data.appointments.length?data.appointments:[data.appointment];
    if(picker&&items.length>1){
      items.forEach(item=>{
        const btn=textElement('button',`${specialistLabel(item.specialist_name)} · ${appointmentDate(item.slot_date)} · ${appointmentTime(item.slot_time)} (${statusLabels[item.status]||item.status})`);
        btn.type='button';btn.addEventListener('click',()=>selectFoundAppointment(item,data.profile_name||''));picker.append(btn);
      });
      picker.hidden=false;
    }
    await selectFoundAppointment(data.appointment,data.profile_name||'');
  }catch(error){$('appointmentStatus').textContent=error.message;}
}
async function prepareAppointment(body){
  clearAppointmentPreview();$('appointmentOutcome').hidden=true;$('appointmentStatus').textContent='Menyediakan semakan…';
  const generation=previewGeneration;
  try{const preview=await request('/api/appointments/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(generation!==previewGeneration)return;
    pendingAppointment=preview;
    $('confirmationTitle').textContent=appointmentLabels[pendingAppointment.operation];renderAppointmentDetails('confirmationDetails',pendingAppointment.details);
    $('confirmationNote').textContent=pendingAppointment.message+' Semakan sah selama '+(pendingAppointment.valid_for_minutes||10)+' minit.';
    $('confirmAction').textContent=({book:'Sahkan tempahan',cancel:'Sahkan pembatalan',reschedule:'Sahkan perubahan masa'})[pendingAppointment.operation];$('confirmation').hidden=false;$('appointmentStatus').textContent='Sila semak butiran di bawah.';
  }catch(error){if(generation===previewGeneration)$('appointmentStatus').textContent=error.message;}
}
$('tabBook').addEventListener('click',()=>appointmentTab(false));$('tabManage').addEventListener('click',()=>appointmentTab(true));
$('specialist').addEventListener('change',loadBookingSlots);$('slotDate').addEventListener('change',()=>{clearAppointmentPreview();fillTimes(false);});$('newDate').addEventListener('change',()=>{clearAppointmentPreview();fillTimes(true);});
['appointmentType','slotTime','newTime','reference'].forEach(id=>$(id).addEventListener('input',clearAppointmentPreview));
$('reference').addEventListener('input',()=>{selectedAppointment=null;changeLoad++;$('appointmentDetails').hidden=true;if($('profileAppointments')){$('profileAppointments').hidden=true;$('profileAppointments').replaceChildren();}});
$('bookingProfileOpen').addEventListener('click',()=>patientIntake.open(profile=>{
  clearAppointmentPreview();
  bookingAccess=profile.patient_access;
  $('bookingProfileName').textContent='Profil pesakit: '+profile.name;
  $('bookingProfileOpen').textContent='Tukar profil';
  $('appointmentType').value='';
  appointmentTab(false);
  $('appointmentType').focus();
  $('previewBook').disabled=!$('slotTime').value;
}));
$('bookForm').addEventListener('submit',async event=>{
  event.preventDefault();
  if(!bookingAccess)return;
  $('previewBook').disabled=true;
  await prepareAppointment({operation:'book',patient_access:bookingAccess,appointment_type:$('appointmentType').value,slot_id:$('slotTime').value});
  $('previewBook').disabled=!$('slotTime').value;
});
$('lookupForm').addEventListener('submit',async event=>{event.preventDefault();await lookupAppointment();});
$('previewCancel').addEventListener('click',async()=>{if(selectedAppointment)await prepareAppointment({operation:'cancel',appointment_id:selectedAppointment.appointment_id});});
$('previewReschedule').addEventListener('click',async()=>{if(selectedAppointment)await prepareAppointment({operation:'reschedule',appointment_id:selectedAppointment.appointment_id,slot_id:$('newTime').value});});
$('discardPreview').addEventListener('click',()=>{clearAppointmentPreview();$('appointmentStatus').textContent='Semakan ditutup. Tiada perubahan dibuat.';});
$('confirmAction').addEventListener('click',async()=>{
  if(!pendingAppointment)return;const token=pendingAppointment.token;$('confirmAction').disabled=true;$('appointmentStatus').textContent='Menyemak kekosongan dan menyimpan perubahan…';
  try{const result=await request('/api/appointments/confirm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token,confirmed:true})});
    clearAppointmentPreview();$('outcomeMessage').textContent=result.message;renderAppointmentDetails('outcomeDetails',result.appointment);$('referenceReminder').textContent='Anda boleh menyemak atau mengubah temu janji ini menggunakan 4 digit terakhir IC latihan anda (rujukan: '+result.appointment.appointment_id+').';$('appointmentOutcome').hidden=false;$('appointmentStatus').textContent='';
    if(selectedAppointment&&selectedAppointment.appointment_id===result.appointment.appointment_id){selectedAppointment=result.appointment;renderAppointmentDetails('existingDetails',selectedAppointment);$('previewCancel').disabled=selectedAppointment.status!=='confirmed';if(selectedAppointment.status==='confirmed')await loadChangeSlots();else{changeSlots=[];fillOptions('newDate',[]);fillOptions('newTime',[]);$('previewReschedule').disabled=true;}}
    await refreshAppointmentList();await loadBookingSlots();
  }catch(error){clearAppointmentPreview();$('appointmentStatus').textContent=error.message;try{await refreshAppointmentList();await loadBookingSlots();if(selectedAppointment)await loadChangeSlots();}catch(ignored){}}
  finally{$('confirmAction').disabled=false;}
});
if($('refreshAppointments'))$('refreshAppointments').addEventListener('click',async()=>{try{await refreshAppointmentList();$('appointmentStatus').textContent='Rekod dikemas kini.';}catch(error){$('appointmentStatus').textContent=error.message;}});
if($('exportAppointments'))$('exportAppointments').addEventListener('click',async()=>{const button=$('exportAppointments');button.disabled=true;
  try{const data=await request('/api/appointments/export',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});const link=document.createElement('a');link.href=data.url;link.download=data.filename;link.textContent='Muat turun log';$('appointmentExportStatus').replaceChildren(document.createTextNode(data.rows+' peristiwa disimpan dalam folder exports. '),link);link.click();}
  catch(error){$('appointmentExportStatus').textContent=error.message;}finally{button.disabled=false;}
});
request('/api/appointments/catalog').then(async data=>{fillOptions('specialist',data.specialists.map(item=>[item.specialist_id,specialistLabel(item.name)+' · '+specialistLabel(item.specialty)]));await loadBookingSlots();await refreshAppointmentList();}).catch(error=>{$('appointmentStatus').textContent=error.message;$('previewBook').disabled=true;});
