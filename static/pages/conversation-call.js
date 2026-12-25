'use strict';
(() => {
  let enabled=false;
  let current=null;
  let generation=0;
  let pending=null;
  const status=$('cvStatus');
  const toggle=$('callVoiceToggle');
  const state=()=>window.clinicConversation.state();

  function controls(){
    toggle.hidden=!state().call_active;
    toggle.textContent=enabled?'Jeda suara':'Sambung suara';
    toggle.disabled=state().busy||state().retry||!!window.conversationVoice?.busy();
    toggle.setAttribute('aria-pressed',String(enabled));
  }

  function cancelTurn(){
    generation++;
    current?.abort();
    current=null;
    pending=null;
  }

  function pause(message='Suara dijeda. Anda boleh menaip atau sambung semula.'){
    cancelTurn();
    enabled=false;
    window.dispatchEvent(new Event('clinic-stop-speech'));
    window.dispatchEvent(new Event('conversation-state'));
    status.textContent=message;
  }

  function onDesk(){
    return !$('receptionist').hidden&&!document.hidden;
  }

  async function run(reply){
    const turn=new AbortController();
    current=turn;
    const index=++generation;
    const stillCurrent=()=>index===generation&&enabled&&onDesk()&&!turn.signal.aborted;
    try{
      if(!reply.resumeAfterRegistration){
        status.textContent='Pembantu sedang bercakap…';
        await window.conversationVoice.playReply();
      }
      if(!stillCurrent())return;
      if(!reply.call_active){
        pause('Panggilan selesai.');
        return;
      }
      if(reply.profile_mode==='register'){
        pause('Buka halaman Daftar pesakit. Selepas mendaftar, kembali dan tekan Sambung suara.');
        return;
      }
      if($('patientIntake').open){
        status.textContent='Mikrofon dijeda sementara anda mengisi borang profil.';
        return;
      }
      const provider=window.conversationVoice.callProvider(reply.profile_required);
      if(!provider)throw Error('Pengecaman suara belum tersedia.');
      for(let attempt=0;attempt<2;attempt++){
        if(!stillCurrent())return;
        status.textContent=attempt?'Masih mendengar. Sebut jawapan apabila bersedia.':'Mendengar… Sebut jawapan anda.';
        const data=await listenForCallReply(provider,turn.signal);
        if(!stillCurrent())return;
        if(!data)continue;
        const text=data.transcript.trim();
        if(containsIc(text)){
          pause('Jangan sebut IC penuh. Beri empat digit terakhir IC latihan apabila diminta.');
          return;
        }
        if(!text||text.length>500){
          pause('Jawapan tidak jelas atau terlalu panjang. Sambung suara untuk mencuba lagi.');
          return;
        }
        status.textContent='Memproses jawapan…';
        current=null;
        await window.clinicConversation.sendSpoken(text,{
          ...data, input_method:'microphone', stt_provider:data.stt_provider||'whisper',
          raw_transcript:text, reviewed_transcript:text, transcript_reviewed:false, transcript_edited:false,
          interaction_mode:'hands_free'
        });
        return;
      }
      pause('Tiada suara dikesan. Tekan Sambung suara apabila bersedia.');
    }catch(error){
      if(stillCurrent())pause(
        (error.name==='NotAllowedError'?'Benarkan akses mikrofon untuk meneruskan.':error.message)+
        ' Anda boleh sambung suara atau gunakan teks.'
      );
    }finally{
      if(current===turn)current=null;
    }
  }

  function advance(){
    if(!enabled||!pending||current||state().busy||state().retry||!onDesk())return;
    const reply=pending;
    pending=null;
    run(reply);
  }

  window.clinicCall={enabled:()=>enabled};
  window.addEventListener('clinic-call-start',event=>{
    cancelTurn();
    enabled=event.detail.handsFree;
    status.textContent='';
    controls();
  });
  window.addEventListener('clinic-call-input',cancelTurn);
  window.addEventListener('clinic-profile-open',()=>{
    if(!enabled||!current)return;
    cancelTurn();
    window.dispatchEvent(new Event('clinic-stop-speech'));
    status.textContent='Mikrofon dijeda sementara anda mengisi borang profil.';
  });
  window.addEventListener('clinic-profile-dismissed',()=>{
    if(enabled)pause('Borang profil ditutup. Tekan Sambung suara untuk meneruskan panggilan.');
  });
  window.addEventListener('conversation-answer',event=>{
    if(enabled)pending=event.detail;
    advance();
  });
  window.addEventListener('conversation-state',()=>{
    controls();
    queueMicrotask(advance);
  });
  toggle.addEventListener('click',()=>{
    if(enabled){pause();return;}
    if(!onDesk()||!state().call_active)return;
    enabled=true;
    pending=window.clinicConversation.latest();
    if(pending?.profile_mode==='register')pending={...pending,profile_mode:'lookup',resumeAfterRegistration:true};
    window.dispatchEvent(new Event('conversation-state'));
    advance();
  });
  const pauseOffDesk=()=>{
    if(enabled&&!onDesk())pause('Suara dijeda apabila anda meninggalkan kaunter.');
  };
  window.addEventListener('hashchange',pauseOffDesk);
  document.addEventListener('visibilitychange',pauseOffDesk);
  window.addEventListener('pagehide',cancelTurn);
  controls();
})();
