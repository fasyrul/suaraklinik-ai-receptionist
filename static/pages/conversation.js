'use strict';
(() => {
  let callActive=false, hasEnded=false;
  let session=null,revision=0,busy=false,retry=null,voiceBusy=false,lastReply=null;
  const history=[];
  const byId=id=>document.getElementById(id);
  function line(role,text,metadata={},exportText=text){
    const p=document.createElement('p');p.className='chat-line '+role;
    const strong=document.createElement('strong');strong.textContent=role==='user'?'Anda':'VisKlinik';
    p.append(strong,document.createTextNode(text));byId('conversationMessages').append(p);
    byId('conversationMessages').scrollTop=byId('conversationMessages').scrollHeight;
    const entry={role,text:exportText,timestamp:new Date().toISOString(),...metadata};history.push(entry);
    if(byId('exportConversation'))byId('exportConversation').disabled=false;
    if(byId('exportConversationJson'))byId('exportConversationJson').disabled=false;
    return entry;
  }
  function controls(){
    byId('conversationSend').disabled=!callActive||busy||!!retry||voiceBusy;byId('conversationInput').disabled=!callActive||busy||!!retry||voiceBusy;
    byId('conversationStartText').disabled=callActive||busy||!!retry||voiceBusy;
    byId('conversationReset').disabled=byId('conversationStartText').disabled;byId('conversationRetry').hidden=!retry;
    if(byId('restartVoice'))byId('restartVoice').disabled=byId('conversationStartText').disabled;
    if(byId('restartText'))byId('restartText').disabled=byId('conversationStartText').disabled;
    if(byId('sessionRestartBar'))byId('sessionRestartBar').hidden=callActive||!hasEnded;
    byId('conversationChoices').querySelectorAll('button').forEach(b=>b.disabled=busy||!!retry||voiceBusy);
    byId('endCall').hidden=!callActive;
    byId('sessionState').textContent=callActive?'Sesi sedang berlangsung':busy?'Menghubungkan sesi…':hasEnded?'Sesi telah tamat':'Sesi belum bermula';
    byId('endCall').disabled=!callActive||busy||!!retry||voiceBusy;
    window.dispatchEvent(new Event('conversation-state'));
  }
  async function send(text,body=null,display=null,spoken=null){
    if(busy||voiceBusy)return;
    if(containsIc(text)){
      byId('conversationInput').value='';
      window.conversationVoice?.sent();
      byId('conversationStatus').textContent='Jangan masukkan IC penuh. Apabila diminta, beri empat digit terakhir IC latihan sahaja.';
      return;
    }
    const payload=body||{message:text,session_id:session,revision,model:byId('model').value,request_id:crypto.randomUUID()};
    if(spoken)payload.input_mode='hands_free';
    window.dispatchEvent(new Event('clinic-call-input'));
    if(!body&&text&&text!=='hubungi visklinik'&&text!=='hubungi dermklinik'){
      const privateTurn=lastReply?.profile_required&&!display&&(lastReply.profile_mode==='lookup'||/\b\d{4}\b/.test(text));
      const metadata=display?{input_method:'button'}:(spoken||window.conversationVoice?.metadata(text)||{input_method:'text'});
      if(privateTurn)line('user','Jawapan semakan profil',{input_method:metadata.input_method});
      else line('user',display||text,metadata);
    }
    window.conversationVoice?.sent();window.dispatchEvent(new Event('clinic-stop-speech'));
    busy=true;byId('conversationStatus').textContent='Menyemak langkah dan ketersediaan…';controls();
    let controlsAfterTurn=null;
    try{
      const response=await fetch('/api/receptionist',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
      const data=await response.json();
      if(!response.ok){retry=null;throw Object.assign(Error(data.error||'Permintaan gagal.'),{known:response.status<500});}
      const wasActive=callActive;
      callActive=!!data.call_active;session=data.session_id;revision=data.revision;retry=null;
      const entry=line('assistant',data.message,{step:data.step,call_active:callActive,faq:data.faq||null,tts_status:'not_requested'},data.profile_matched?'Profil latihan ditemui. Pilihan jenis temu janji dipaparkan.':data.message);
      lastReply={...data,entry};byId('conversationChoices').replaceChildren();
      const numbered=data.step!=='confirm';
      data.choices.forEach((choice,index)=>{
        const button=document.createElement('button');button.type='button';button.textContent=numbered?(index+1)+'. '+choice.label:choice.label;
        button.addEventListener('click',()=>send(choice.value,null,choice.label));byId('conversationChoices').append(button);
      });
      if(data.profile_required&&!data.profile_mode){
        for(const [label,value] of [['Pernah berdaftar','pernah'],['Belum berdaftar','belum']]){
          const button=textElement('button',label);
          button.type='button';
          button.addEventListener('click',()=>send(value,null,label));
          byId('conversationChoices').append(button);
        }
      }
      if(data.profile_mode==='register'){
        const link=textElement('a','Buka halaman Daftar pesakit','registration-link');
        link.href='#registration';
        byId('conversationChoices').append(link);
      }
      byId('conversationInput').placeholder=data.profile_mode==='lookup'?'Empat digit terakhir IC latihan':'Taip mesej anda…';
      const welcome=byId('welcomeConversation');
      if(!callActive&&wasActive)hasEnded=true;
      welcome.hidden=callActive||hasEnded;
      byId('cvSpeak').hidden=false;
      byId('conversationStatus').textContent=data.completed?'Temu janji dikemas kini. Anda boleh menyemaknya semula menggunakan 4 digit terakhir IC latihan anda.':'';
      byId('conversationInput').value='';
      window.dispatchEvent(new CustomEvent('conversation-answer',{detail:lastReply}));
      if(wasActive!==callActive){
        controlsAfterTurn=()=>byId(callActive?'conversationInput':(hasEnded&&byId('restartVoice')?'restartVoice':'conversationReset')).focus({preventScroll:true});
      }
      if(data.completed){
        try{await refreshAppointmentList();await loadBookingSlots();}
        catch(_error){byId('conversationStatus').textContent+=' Muat semula rekod jika senarai slot belum dikemas kini.';}
      }
    }catch(error){
      if(!error.known)retry=payload;
      byId('conversationStatus').textContent=error.message+(retry?' Respons belum dapat dipastikan. Tekan Cuba lagi untuk menyemak permintaan yang sama.':' Mulakan sesi baharu jika sesi telah tamat.');
    }finally{busy=false;controls();controlsAfterTurn?.();}
  }
  byId('conversationForm').addEventListener('submit',event=>{event.preventDefault();const text=byId('conversationInput').value.trim();if(text)send(text);});
  byId('conversationRetry').addEventListener('click',()=>{if(retry)send('',retry);});
  function startCall(handsFree){
    // Start a fresh screen. Keep earlier turns in the separate development export.
    hasEnded=false;
    const welcome=byId('welcomeConversation');
    welcome.querySelector('h3').textContent='Ada apa yang boleh kami bantu?';
    welcome.querySelector('p').textContent='Mulakan sesi untuk bertanya tentang klinik atau membuat, menukar dan membatalkan temu janji.';
    byId('conversationMessages').replaceChildren(welcome);
    byId('cvSpeak').hidden=true;
    window.dispatchEvent(new CustomEvent('clinic-call-start',{detail:{handsFree}}));
    session=null;revision=0;retry=null;lastReply=null;send('hubungi visklinik');
  }
  byId('conversationReset').addEventListener('click',()=>startCall(true));
  byId('conversationStartText').addEventListener('click',()=>startCall(false));
  if(byId('restartVoice'))byId('restartVoice').addEventListener('click',()=>startCall(true));
  if(byId('restartText'))byId('restartText').addEventListener('click',()=>startCall(false));
  if(byId('exportConversation'))byId('exportConversation').addEventListener('click',()=>{
    const text='VISKLINIK — REKOD KAUNTER DIGITAL\nVersi 0.8.0\n'+history.map(x=>x.timestamp+'\n'+(x.role==='user'?'Anda':'Pembantu')+': '+x.text+(x.raw_transcript!==undefined?'\nTranskripsi asal: '+x.raw_transcript+'\nTeks disemak: '+x.reviewed_transcript+'\nDasar STT: '+x.stt_policy+'\nTranskripsi diubah: '+x.transcript_edited:'')+(x.tts_status?'\nStatus bacaan: '+x.tts_status:'')).join('\n\n');
    const url=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));
    const a=document.createElement('a');a.href=url;a.download='FYP_Guided_Conversation_'+new Date().toISOString().replace(/[:.]/g,'-')+'.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
  });
  if(byId('exportConversationJson'))byId('exportConversationJson').addEventListener('click',()=>{
    const url=URL.createObjectURL(new Blob([JSON.stringify({app_version:'0.8.0',schema:'guided-voice-1.0',history},null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='FYP_Guided_Voice_'+new Date().toISOString().replace(/[:.]/g,'-')+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
  });
  window.clinicConversation={
    state:()=>({session_id:session,revision,busy,retry:!!retry,call_active:callActive}),latest:()=>lastReply,
    sendSpoken:(text,metadata)=>send(text,null,null,metadata),
    setVoiceBusy:value=>{if(voiceBusy!==value){voiceBusy=value;controls();}}
  };
  byId('endCall').addEventListener('click',()=>send('tamat panggilan',null,'Tamat sesi'));
  controls();
})();
