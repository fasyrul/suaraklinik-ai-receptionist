'use strict';
(() => {
  const form=$('registrationForm');
  const result=$('registrationResult');
  const status=$('registrationStatus');
  const ic=$('registrationIc');
  const toggleIc=$('toggleRegIc');
  const newButton=$('registrationNew');
  const editButton=$('registrationEdit');
  const submit=$('registrationSubmit');
  const fields=$('registrationFields');
  let mode='register';
  let selectedIc=null;

  function toggleFields(visible){
    fields.hidden=!visible;
    fields.disabled=!visible;
  }

  function start(operation){
    mode=operation;
    selectedIc=null;
    form.reset();
    ic.type='password';
    if(toggleIc){toggleIc.textContent='Tunjuk';toggleIc.setAttribute('aria-pressed','false');}
    ic.readOnly=false;
    form.hidden=false;
    result.hidden=true;
    status.textContent='';
    toggleFields(mode==='register');
    submit.textContent=mode==='register'?'Simpan profil baharu':'Cari profil';
    newButton.setAttribute('aria-pressed',String(mode==='register'));
    editButton.setAttribute('aria-pressed',String(mode!=='register'));
    ic.focus();
  }

  newButton.addEventListener('click',()=>start('register'));
  editButton.addEventListener('click',()=>start('edit_details'));
  if(toggleIc)toggleIc.addEventListener('click',()=>{
    const show=ic.type==='password';
    ic.type=show?'text':'password';
    toggleIc.textContent=show?'Sembunyi':'Tunjuk';
    toggleIc.setAttribute('aria-pressed',String(show));
  });

  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(submit.disabled)return;
    const operation=selectedIc?'update_details':mode;
    const body={operation,ic:selectedIc||ic.value.trim()};
    if(operation!=='edit_details'){
      body.name=$('registrationName').value.trim();
      body.age=Number($('registrationAge').value);
      body.gender=$('registrationGender').value;
    }
    submit.disabled=newButton.disabled=editButton.disabled=true;
    ic.readOnly=true;
    status.textContent=operation==='edit_details'?'Mencari profil.':'Menyimpan profil.';
    try{
      const data=await request('/api/patients/profile',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
      });
      if(operation==='edit_details'){
        selectedIc=body.ic;
        $('registrationName').value=data.name;
        $('registrationAge').value=data.age??'';
        $('registrationGender').value=data.gender??'';
        toggleFields(true);
        submit.textContent='Simpan perubahan';
        $('registrationName').focus();
      }else{
        form.reset();
        form.hidden=true;
        result.hidden=false;
        selectedIc=null;
        $('registrationResultTitle').textContent=operation==='register'?'Pendaftaran berjaya':'Profil dikemas kini';
        $('registrationResultMessage').textContent=data.name+
          ', guna empat digit terakhir IC latihan anda di kaunter digital untuk menyambung.';
        if(!$('registration').hidden)result.querySelector('a').focus();
      }
      status.textContent='';
    }catch(error){
      status.textContent=error.message;
    }finally{
      ic.readOnly=!!selectedIc;
      submit.disabled=newButton.disabled=editButton.disabled=false;
    }
  });
})();
