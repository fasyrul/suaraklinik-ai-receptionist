'use strict';
const patientIntake=(()=>{
  const dialog=$('patientIntake');
  const form=$('intakeForm');
  let result=null, callback=null, requestId=0, accepted=false;

  function reset(){
    requestId++;
    form.reset();
    $('intakeIc').type='password';
    if($('toggleIntakeIc')){$('toggleIntakeIc').textContent='Tunjuk';$('toggleIntakeIc').setAttribute('aria-pressed','false');}
    $('intakeDecision').hidden=false;
    form.hidden=true;
    $('intakeResult').hidden=true;
    $('intakeStatus').textContent='';
    $('intakeHistory').replaceChildren();
    $('intakeResultName').textContent='';
    $('intakeSubmit').disabled=false;
    result=null;
  }

  function showLookup(){
    $('intakeDecision').hidden=true;
    form.hidden=false;
    $('intakeIcHint').textContent='Gunakan empat digit terakhir IC latihan yang anda gunakan semasa mendaftar.';
    $('intakeIc').focus();
  }

  $('intakeReturning').addEventListener('click',showLookup);
  if($('toggleIntakeIc'))$('toggleIntakeIc').addEventListener('click',()=>{
    const show=$('intakeIc').type==='password';
    $('intakeIc').type=show?'text':'password';
    $('toggleIntakeIc').textContent=show?'Sembunyi':'Tunjuk';
    $('toggleIntakeIc').setAttribute('aria-pressed',String(show));
  });
  $('intakeNew').addEventListener('click',()=>dialog.close());
  $('intakeBack').addEventListener('click',reset);
  $('intakeClose').addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{
    if(!accepted)window.dispatchEvent(new Event('clinic-profile-dismissed'));
    reset();callback=null;
  });

  form.addEventListener('submit',async event=>{
    event.preventDefault();
    const ref=++requestId;
    const body={operation:'lookup_last_four',last_four:$('intakeIc').value.trim()};
    $('intakeSubmit').disabled=true;
    $('intakeStatus').textContent='Menyemak profil…';
    try{
      const data=await request('/api/patients/profile',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
      });
      if(ref!==requestId||!dialog.open)return;
      result=data;
      form.reset();
      form.hidden=true;
      $('intakeResultName').textContent=data.name;
      const items=data.history.map(item=>textElement('li',
        appointmentDate(item.slot_date)+' · '+appointmentTime(item.slot_time)+' · '+
        (item.appointment_type==='followup'?'Susulan':'Konsultasi baharu')+' · '+
        (statusLabels[item.status]||item.status)));
      $('intakeHistory').replaceChildren(...(items.length?items:[textElement('li','Tiada rekod temu janji.')]));
      $('intakeResult').hidden=false;
      $('intakeStatus').textContent='';
      $('intakeContinue').focus();
    }catch(error){
      if(ref===requestId)$('intakeStatus').textContent=error.message;
    }finally{
      if(ref===requestId)$('intakeSubmit').disabled=false;
    }
  });

  $('intakeContinue').addEventListener('click',()=>{
    const next=callback;
    const profile=result;
    if(!next||!profile)return;
    accepted=true;
    dialog.close();
    next(profile);
  });

  return {
    open(onVerified){
      if(dialog.open)return;
      reset();
      callback=onVerified;
      accepted=false;
      dialog.showModal();
      window.dispatchEvent(new Event('clinic-profile-open'));
      $('intakeReturning').focus();
    }
  };
})();

function containsIc(text){
  if(typeof text!=='string')return false;
  if(/^[A-Z][A-Z0-9-]{2,15}-\d{8}-\d{4}$/.test(text.trim()))return false;
  return /(?<!\d)(?:\d{6}-\d{2}-\d{4}|\d{6} \d{2} \d{4}|\d{12})(?!\d)/.test(text);
}
