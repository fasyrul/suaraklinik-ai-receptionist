'use strict';
(() => {
  let sttReady=false;
  const el = id => document.getElementById(id);
  let recorder, stream, timer, recordingStart, chunks=[], audioUrl, replyUrl;
  let processing=false, recording=false, reviewPending=false, transcript=null, confirmed=null;
  let currentAnswer=null, replyGeneration=0, speechController=null, ready=false, questionBusy=false;
  let ttsVersion='',ttsVoiceName='ms-MY-YasminNeural',lastOwnBusy=false;
  const say = message => {el('voiceStatus').textContent=message;};
  function controls(){
    ready=sttReady;
    el('recordVoice').disabled=!ready||processing||recording||questionBusy||!!window.conversationVoice?.busy();
    el('stopVoice').disabled=!recording;
    el('confirmTranscript').disabled=processing||!transcript;
    const own=processing||recording||reviewPending;
    if(lastOwnBusy!==own){lastOwnBusy=own;window.dispatchEvent(new Event('clinic-faq-voice-state'));}
  }
  function stopTracks(){stream?.getTracks().forEach(track=>track.stop());stream=null;clearInterval(timer);}
  function clearReply(){
    replyGeneration++;speechController?.abort();speechController=null;
    el('replyAudio').pause();el('replyAudio').removeAttribute('src');el('replyAudio').hidden=true;
    if(replyUrl)URL.revokeObjectURL(replyUrl);replyUrl=null;
    currentAnswer=null;el('speakAnswer').disabled=true;el('ttsStatus').textContent='';
  }
  function resetInput(){
    confirmed=null;transcript=null;reviewPending=false;
    el('transcriptReview').hidden=true;el('transcriptText').value='';el('rawTranscript').textContent='';
    el('recordedAudio').pause();el('recordedAudio').removeAttribute('src');el('recordedAudio').hidden=true;
    if(audioUrl)URL.revokeObjectURL(audioUrl);audioUrl=null;
  }
  async function transcribe(blob, inputMethod, supplied=null){
    if(!blob.size||blob.size>12*1024*1024){say('Rakaman kosong atau melebihi 12 MB. Cuba rakam semula.');return;}
    processing=true;controls();say('Sedang menukar suara kepada teks…');
    audioUrl=URL.createObjectURL(blob);el('recordedAudio').src=audioUrl;el('recordedAudio').hidden=false;
    try{
      const start=performance.now();
      const data=supplied||await request('/api/voice/transcribe',{method:'POST',headers:{'Content-Type':blob.type||'application/octet-stream'},body:blob});
      if(containsIc(data.transcript)){
        resetInput();
        say('Sila masukkan nombor IC di borang semakan profil.');
        return;
      }
      transcript={...data,stt_provider:data.stt_provider||'cloud',input_method:inputMethod,stt_request_seconds:supplied?String(data.stt_seconds):((performance.now()-start)/1000).toFixed(3)};
      reviewPending=true;el('transcriptText').value=data.transcript;el('rawTranscript').textContent=data.transcript;
      el('transcriptReview').hidden=false;
      el('transcriptTiming').textContent=`Audio ${data.audio_seconds} saat · ${data.stt_model} ${data.stt_seconds} saat. Semak teks sebelum dihantar.`;
      say('Transkripsi sedia untuk disemak. Belum dihantar untuk mendapatkan jawapan.');el('transcriptText').focus();
    }catch(error){say(error.message);}
    finally{processing=false;controls();}
  }
  el('recordVoice').addEventListener('click',async()=>{
    if(window.conversationVoice?.busy())return;
    if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){say('Rakaman tidak disokong dalam pelayar ini. Buka laman ini dalam Edge atau Chrome.');return;}
    resetInput();window.dispatchEvent(new Event('clinic-stop-speech'));clearReply();processing=true;controls();say('Benarkan penggunaan mikrofon apabila pelayar meminta izin.');
    try{
      stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
      const mime=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'].find(type=>MediaRecorder.isTypeSupported(type));
      recorder=new MediaRecorder(stream,mime?{mimeType:mime}:undefined);chunks=[];
      let failed=false;
      recorder.addEventListener('dataavailable',event=>{if(event.data.size)chunks.push(event.data);});
      recorder.addEventListener('error',()=>{failed=true;recording=false;stopTracks();say('Rakaman gagal. Cuba lagi.');controls();});
      recorder.addEventListener('stop',async()=>{
        recording=false;stopTracks();controls();
        if(!failed)await transcribe(new Blob(chunks,{type:recorder.mimeType||'audio/webm'}),'microphone');
      });
      recorder.start(500);recording=true;recordingStart=performance.now();
      timer=setInterval(()=>{const seconds=(performance.now()-recordingStart)/1000;say(`Merakam… ${Math.floor(seconds)} saat. Tekan Hentikan apabila selesai.`);if(seconds>=55&&recorder.state==='recording')recorder.stop();},250);
      say('Merakam… Sebut satu soalan pendek, kemudian tekan Hentikan.');
    }catch(error){stopTracks();say(error.name==='NotAllowedError'?'Mikrofon tidak dibenarkan. Benarkan mikrofon pada laman ini.':error.name==='NotFoundError'?'Mikrofon tidak ditemui. Sambungkan mikrofon anda.':'Mikrofon tidak dapat dimulakan. Tutup aplikasi lain yang menggunakannya dan cuba lagi.');}
    finally{processing=false;controls();}
  });
  el('stopVoice').addEventListener('click',()=>{if(recorder?.state==='recording')recorder.stop();});
  el('confirmTranscript').addEventListener('click',()=>{
    const reviewed=el('transcriptText').value.trim();if(!reviewed){say('Transkripsi kosong. Betulkan teks atau rakam semula.');return;}
    confirmed={...transcript,raw_transcript:transcript.transcript,reviewed_transcript:reviewed,
      transcript_edited:reviewed!==transcript.transcript,transcript_reviewed:true};
    delete confirmed.transcript;reviewPending=false;el('question').value=reviewed;
    say('Teks telah disemak. Tekan Hantar soalan untuk mendapatkan jawapan.');controls();el('question').focus();
  });
  el('discardTranscript').addEventListener('click',()=>{resetInput();say('Transkripsi diketepikan. Anda boleh menaip atau merakam soalan lain.');controls();});
  el('transcriptText').addEventListener('input',()=>{if(transcript){reviewPending=true;confirmed=null;controls();}});
  el('question').addEventListener('input',()=>{if(confirmed){confirmed.reviewed_transcript=el('question').value.trim();confirmed.transcript_edited=confirmed.reviewed_transcript!==confirmed.raw_transcript;}});
  document.querySelectorAll('#suggestions button').forEach(button=>button.addEventListener('click',()=>{confirmed=null;}));
  el('form').addEventListener('submit',()=>{setTimeout(()=>{questionBusy=el('ask').disabled;controls();},0);});
  new MutationObserver(()=>{questionBusy=el('ask').disabled;controls();}).observe(el('ask'),{attributes:true,attributeFilter:['disabled']});
  window.clinicVoice={
    busy:()=>processing||recording||reviewPending,
    metadata:question=>confirmed&&question===confirmed.reviewed_transcript?{...confirmed,tts_status:'not_requested'}:{input_method:'text',tts_status:'not_requested'},
    clearReply
  };
  window.addEventListener('clinic-answer',event=>{clearReply();currentAnswer=event.detail;el('speakAnswer').disabled=false;});
  window.addEventListener('conversation-voice-state',controls);
  window.addEventListener('clinic-stop-speech',()=>{const answer=currentAnswer;clearReply();el('recordedAudio').pause();currentAnswer=answer;el('speakAnswer').disabled=!answer;});
  el('speakAnswer').addEventListener('click',async()=>{
    if(!currentAnswer)return;window.dispatchEvent(new Event('clinic-stop-speech'));const record=currentAnswer;const generation=++replyGeneration;
    el('speakAnswer').disabled=true;record.tts_status='requested';record.tts_voice=ttsVoiceName;
    record.tts_package_version=ttsVersion;record.tts_error_code='';record.tts_provider_status='';record.tts_error_message='';
    el('ttsStatus').textContent='Menyediakan bacaan suara dalam talian…';const start=performance.now();
    speechController=new AbortController();
    try{
      const response=await fetch('/api/voice/speak',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:record.answer}),signal:speechController.signal});
      if(!response.ok){const data=await response.json();throw Object.assign(Error(data.error||'Bacaan suara gagal.'),{code:data.error_code,providerStatus:data.provider_status});}
      const blob=await response.blob();record.tts_seconds=((performance.now()-start)/1000).toFixed(3);
      if(generation!==replyGeneration){record.tts_status='cancelled';return;}
      if(replyUrl)URL.revokeObjectURL(replyUrl);replyUrl=URL.createObjectURL(blob);el('replyAudio').src=replyUrl;el('replyAudio').hidden=false;
      record.tts_status='audio_ready';el('ttsStatus').textContent='Audio sedia. Gunakan kawalan main atau jeda.';
      try{await el('replyAudio').play();record.tts_status='playback_started';}catch(_error){el('ttsStatus').textContent='Audio sedia. Tekan main untuk mendengar.';}
    }catch(error){record.tts_status=error.name==='AbortError'?'cancelled':'failed';record.tts_error_code=error.code||'tts_request_failed';record.tts_provider_status=error.providerStatus||'';record.tts_error_message=error.message;if(generation===replyGeneration)el('ttsStatus').textContent=error.message;}
    finally{record.tts_seconds=((performance.now()-start)/1000).toFixed(3);if(generation===replyGeneration)el('speakAnswer').disabled=false;}
  });
  window.addEventListener('pagehide',()=>{stopTracks();speechController?.abort();});
  request('/api/voice/status').then(data=>{sttReady=data.ready;ready=sttReady;ttsVersion=data.tts_package_version||'';ttsVoiceName=data.tts_voice||ttsVoiceName;if(el('faqSttInfo'))el('faqSttInfo').textContent='Pengecaman suara aktif: '+(data.model||'Tidak tersedia')+(data.ready?' (sedia)':' (belum tersedia)');if(el('faqTtsInfo'))el('faqTtsInfo').textContent='Bacaan suara aktif: '+ttsVoiceName;say(data.message);controls();}).catch(()=>{if(el('faqSttInfo'))el('faqSttInfo').textContent='Pengecaman suara belum tersedia.';say('Pengecaman suara belum tersedia. Anda boleh menaip soalan.');controls();});
})();
