'use strict';
(() => {
  let sttReady=false;
  const el=id=>document.getElementById(id);
  let ready=false,recording=false,processing=false,reviewPending=false,disposed=false,ownBusy=false;
  let recorder,stream,timer,chunks=[],started=0,raw=null,confirmed=null,context=null,audioUrl=null;
  let latest=null,speechUrl=null,speechController=null,speechGeneration=0,speaking=false,ttsVersion='',ttsVoiceName='gemini/gemini-3.8-flash-lite-tts';
  const say=text=>{el('cvStatus').textContent=text;};
  const state=()=>window.clinicConversation.state();
  const busy=()=>recording||processing||reviewPending;
  function controls(){
    ready=sttReady;
    const server=state();const other=window.clinicVoice?.busy()||false;
    const automatic=!!window.clinicCall?.enabled();
    el('cvRecord').disabled=automatic||!server.call_active||!ready||busy()||server.busy||server.retry||other;
    el('cvStop').disabled=!recording;el('cvStop').hidden=!recording;el('cvRecord').hidden=recording;
    el('cvUse').disabled=processing||!raw;el('cvDiscard').disabled=processing;
    el('cvSpeak').disabled=automatic||!latest||speaking||busy()||server.busy||server.retry;
    el('cvAutoSpeak').disabled=automatic||server.busy||server.retry||busy();
    window.clinicConversation.setVoiceBusy(busy());
    if(ownBusy!==busy()){ownBusy=busy();window.dispatchEvent(new Event('conversation-voice-state'));}
  }
  function stopTracks(){stream?.getTracks().forEach(x=>x.stop());stream=null;clearInterval(timer);}
  function stopSpeech(){
    speechGeneration++;speechController?.abort();speechController=null;speaking=false;
    el('cvReply').pause();el('cvReply').removeAttribute('src');el('cvReply').hidden=true;
    el('cvAudio').pause();
    if(speechUrl)URL.revokeObjectURL(speechUrl);speechUrl=null;controls();
  }
  function resetInput(){
    confirmed=null;raw=null;reviewPending=false;context=null;
    el('cvReview').hidden=true;el('cvTranscript').value='';el('cvRaw').textContent='';
    el('cvAudio').pause();el('cvAudio').removeAttribute('src');el('cvAudio').hidden=true;
    if(audioUrl)URL.revokeObjectURL(audioUrl);audioUrl=null;controls();
  }
  function sameContext(){const current=state();return context&&context.session_id===current.session_id&&context.revision===current.revision;}
  async function transcribe(blob,method, supplied=null){
    if(!blob.size||blob.size>12*1024*1024){say('Rakaman kosong atau melebihi 12 MB.');return;}
    processing=true;context={...state()};controls();say('Sedang menukar rakaman suara kepada teks…');
    audioUrl=URL.createObjectURL(blob);el('cvAudio').src=audioUrl;el('cvAudio').hidden=false;
    try{
      const start=performance.now();
      const data=supplied||await request('/api/voice/transcribe',{method:'POST',headers:{'Content-Type':blob.type||'application/octet-stream'},body:blob});
      if(!sameContext())throw Error('Langkah perbualan telah berubah. Sila rakam semula untuk langkah semasa.');
      if(containsIc(data.transcript)){
        resetInput();
        say('Jangan sebut IC penuh. Beri empat digit terakhir IC latihan apabila diminta.');
        return;
      }
      raw={...data,stt_provider:data.stt_provider||'cloud',input_method:method,stt_request_seconds:supplied?String(data.stt_seconds):((performance.now()-start)/1000).toFixed(3)};
      el('cvTranscript').value=data.transcript;el('cvRaw').textContent=data.transcript;
      el('cvReview').hidden=false;reviewPending=true;
      el('cvTiming').textContent=`Audio ${data.audio_seconds} saat · ${data.stt_model} ${data.stt_seconds} saat`;
      say('Semak dan betulkan teks. Belum dihantar kepada perbualan.');el('cvTranscript').focus();
    }catch(error){say(error.message);}finally{processing=false;controls();}
  }
  el('cvRecord').addEventListener('click',async()=>{
    if(busy()||state().busy||state().retry||window.clinicVoice?.busy())return;
    if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){say('Rakaman tidak disokong dalam pelayar ini. Gunakan Edge atau Chrome.');return;}
    resetInput();window.dispatchEvent(new Event('clinic-stop-speech'));processing=true;controls();
    say('Benarkan mikrofon jika diminta. Sebut satu jawapan pendek.');
    try{
      stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
      if(disposed){stopTracks();return;}
      const mime=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'].find(x=>MediaRecorder.isTypeSupported(x));
      const active=new MediaRecorder(stream,mime?{mimeType:mime}:undefined);recorder=active;chunks=[];let failed=false;
      active.addEventListener('dataavailable',event=>{if(event.data.size)chunks.push(event.data);});
      active.addEventListener('error',()=>{failed=true;recording=false;stopTracks();say('Rakaman gagal. Cuba semula.');controls();});
      active.addEventListener('stop',async()=>{
        recording=false;stopTracks();
        if(!failed&&!disposed)await transcribe(new Blob(chunks,{type:active.mimeType||'audio/webm'}),'microphone');
        controls();
      });
      active.start(500);recording=true;started=performance.now();
      timer=setInterval(()=>{const seconds=Math.floor((performance.now()-started)/1000);say('Merakam… '+seconds+' saat. Tekan Hentikan apabila selesai.');if(seconds>=55&&active.state==='recording')active.stop();},250);
      say('Merakam… Sebut satu jawapan, kemudian tekan Hentikan.');
    }catch(error){stopTracks();say(error.name==='NotAllowedError'?'Mikrofon tidak dibenarkan. Benarkan mikrofon pada laman ini.':'Mikrofon tidak dapat dimulakan. Semak peranti anda.');}
    finally{processing=false;controls();}
  });
  el('cvStop').addEventListener('click',()=>{if(recorder?.state==='recording')recorder.stop();});
  el('cvUse').addEventListener('click',()=>{
    const reviewed=el('cvTranscript').value.trim();
    if(!reviewed||reviewed.length>500){say('Gunakan teks yang lengkap antara 1 hingga 500 aksara.');return;}
    if(!sameContext()){resetInput();say('Langkah telah berubah. Sila rakam semula.');return;}
    confirmed={...raw,raw_transcript:raw.transcript,reviewed_transcript:reviewed,transcript_edited:reviewed!==raw.transcript,
      transcript_reviewed:true,stt_reference_text:'',conversation_revision:context.revision};
    delete confirmed.transcript;reviewPending=false;controls();el('conversationInput').value=reviewed;
    say('Teks sedia. Tekan Hantar apabila betul.');el('conversationInput').focus();
  });
  el('cvDiscard').addEventListener('click',()=>{resetInput();say('Transkripsi diketepikan. Urusan temu janji belum diubah.');});
  el('cvTranscript').addEventListener('input',()=>{if(raw){confirmed=null;reviewPending=true;controls();}});
  el('conversationInput').addEventListener('input',()=>{if(confirmed){confirmed.reviewed_transcript=el('conversationInput').value.trim();confirmed.transcript_edited=confirmed.reviewed_transcript!==confirmed.raw_transcript;}});
  function speechText(prompt, handsFree){
    if(handsFree && prompt.spoken_confirmation){
      const details=prompt.message
        .replace(/;\s*taip [“"]?sahkan[”"]?[^.]*\./gi,'.')
        .replace(/\s*Taip [“"]?sahkan[”"]?[^.]*\./gi,'')
        .trim();
      if(details.toLowerCase().includes(prompt.spoken_confirmation.toLowerCase()))return details.slice(0,3000);
      return (details+' Untuk meneruskan, sebut '+prompt.spoken_confirmation+'.').slice(0,3000);
    }
    if(prompt.step==='confirm'||prompt.step==='idle'||prompt.step==='done')return prompt.message.slice(0,3000);
    const choices=prompt.choices.slice(0,5).map((x,i)=>'Pilihan '+(i+1)+': '+x.label+'.').join(' ');
    return (prompt.message+' '+choices+(prompt.choices.length>5?' Pilihan lain dipaparkan pada skrin.':'' )).slice(0,3000);
  }
  function playToEnd(audio,signal,entry){
    return new Promise((resolve,reject)=>{
      const timeout=setTimeout(()=>fail(Error('Bacaan suara tamat masa.')),75000);
      function cleanup(){
        clearTimeout(timeout);
        audio.removeEventListener('ended',ended);
        audio.removeEventListener('error',broken);
        signal.removeEventListener('abort',aborted);
      }
      function ended(){cleanup();resolve();}
      function fail(error){cleanup();reject(error);}
      function broken(){fail(Error('Audio balasan tidak dapat dimainkan.'));}
      function aborted(){fail(signal.reason);}
      audio.addEventListener('ended',ended,{once:true});
      audio.addEventListener('error',broken,{once:true});
      signal.addEventListener('abort',aborted,{once:true});
      audio.play().then(()=>{entry.tts_status='playback_started';},fail);
    });
  }
  async function speak(handsFree=false){
    if(!latest||busy()||speaking)return;
    const prompt=latest,entry=prompt.entry;
    window.dispatchEvent(new Event('clinic-stop-speech'));const generation=++speechGeneration;
    speechController=new AbortController();const signal=speechController.signal;speaking=true;controls();const start=performance.now();
    const spoken=speechText(prompt,handsFree);
    Object.assign(entry,{tts_status:'requested',tts_voice:ttsVoiceName,tts_package_version:ttsVersion,tts_text:prompt.profile_matched?'Semakan profil latihan':spoken,tts_error_code:'',tts_provider_status:''});
    el('cvTtsStatus').textContent='Menyediakan bacaan suara dalam talian…';
    try{
      const response=await fetch('/api/voice/speak',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:spoken}),signal});
      if(!response.ok){const data=await response.json();throw Object.assign(Error(data.error||'Bacaan gagal.'),{code:data.error_code,providerStatus:data.provider_status});}
      const blob=await response.blob();if(generation!==speechGeneration){entry.tts_status='cancelled';return;}
      speechUrl=URL.createObjectURL(blob);
      el('cvReply').src=speechUrl;
      el('cvReply').controls=!handsFree;
      el('cvReply').hidden=handsFree;
      entry.tts_status='audio_ready';
      el('cvTtsStatus').textContent=handsFree?'':'Audio sedia. Tekan main jika perlu.';
      if(handsFree)await playToEnd(el('cvReply'),signal,entry);
      else{try{await el('cvReply').play();entry.tts_status='playback_started';}catch(_error){}}
    }catch(error){entry.tts_status=error.name==='AbortError'?'cancelled':'failed';entry.tts_error_code=error.code||'tts_request_failed';entry.tts_provider_status=error.providerStatus||'';if(generation===speechGeneration)el('cvTtsStatus').textContent=error.message+(error.code?'':' Balasan teks masih boleh digunakan.');if(handsFree)throw error;}
    finally{entry.tts_seconds=((performance.now()-start)/1000).toFixed(3);if(generation===speechGeneration){speaking=false;controls();}}
  }
  window.conversationVoice={busy,playReply:()=>speak(true),callProvider:()=>sttReady?'whisper':null,metadata:text=>confirmed&&sameContext()&&text===confirmed.reviewed_transcript?{...confirmed}:{input_method:'text'},sent:()=>{
    if(raw)say('Jawapan dihantar. Rakam jawapan seterusnya selepas menerima balasan.');
    confirmed=null;raw=null;context=null;reviewPending=false;el('cvReview').hidden=true;controls();
  }};
  window.addEventListener('conversation-answer',event=>{stopSpeech();latest=event.detail;controls();if(el('cvAutoSpeak').checked&&!window.clinicCall?.enabled())speak();});
  window.addEventListener('conversation-state',controls);
  window.addEventListener('clinic-faq-voice-state',controls);
  window.addEventListener('clinic-stop-speech',stopSpeech);
  el('cvSpeak').addEventListener('click',()=>speak());
  el('cvAutoSpeak').addEventListener('change',()=>{if(el('cvAutoSpeak').checked)speak();else stopSpeech();});
  window.addEventListener('pagehide',()=>{disposed=true;if(recorder?.state==='recording')recorder.stop();stopTracks();stopSpeech();});
  latest=window.clinicConversation.latest();
  request('/api/voice/status').then(data=>{sttReady=data.ready;ready=sttReady;ttsVersion=data.tts_package_version||'';ttsVoiceName=data.tts_voice||ttsVoiceName;if(el('cvSttInfo'))el('cvSttInfo').textContent='Pengecaman suara aktif: '+(data.model||'Tidak tersedia')+(data.ready?' (sedia)':' (belum tersedia)');if(el('cvTtsInfo'))el('cvTtsInfo').textContent='Bacaan suara aktif: '+(data.tts_voice||'Tidak tersedia');say('');controls();}).catch(()=>{if(el('cvSttInfo'))el('cvSttInfo').textContent='Pengecaman suara belum tersedia.';say('Komponen suara belum tersedia. Gunakan teks sementara.');});
  controls();
})();
