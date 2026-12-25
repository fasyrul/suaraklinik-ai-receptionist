'use strict';
// Online microphone capture only. Stable transcripts enter the existing review UI.
// The account API key stays on the Python server; browser receives a single-use token.
window.clinicScribe = (() => {
  let active = null;
  function pcm(values) {
    const buffer = new ArrayBuffer(values.length * 2), view = new DataView(buffer);
    values.forEach((x,i) => view.setInt16(i*2, Math.max(-32768, Math.min(32767, Math.round(x*32768))), true));
    return new Uint8Array(buffer);
  }
  function base64(bytes) { let s=''; for(const b of bytes)s+=String.fromCharCode(b);return btoa(s); }
  function wav(chunks, rate) {
    const size=chunks.reduce((n,c)=>n+c.length,0), header=new ArrayBuffer(44), v=new DataView(header);
    const str=(offset,s)=>[...s].forEach((c,i)=>v.setUint8(offset+i,c.charCodeAt(0)));
    str(0,'RIFF');v.setUint32(4,36+size,true);str(8,'WAVE');str(12,'fmt ');v.setUint32(16,16,true);
    v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,rate,true);v.setUint32(28,rate*2,true);
    v.setUint16(32,2,true);v.setUint16(34,16,true);str(36,'data');v.setUint32(40,size,true);
    return new Blob([header,...chunks],{type:'audio/wav'});
  }
  async function start({onPartial,onDone,onError,onStopping,onAudioFrame,signal}) {
    signal?.throwIfAborted();
    if(active)throw Error('Rakaman lain sedang berjalan.');
    let ws,ctx,stream,source,processor,mute,timer,deadline,done=false,stopping=false;
    let rejectOpening;
    let chunks=[],parts=[],count=0,session='',begin=performance.now(),stopAt=0;
    const cleanup=()=>{
      clearTimeout(timer);clearTimeout(deadline);
      signal?.removeEventListener('abort',cancel);
      if(processor){processor.onaudioprocess=null;processor.disconnect();}
      source?.disconnect();mute?.disconnect();stream?.getTracks().forEach(t=>t.stop());
      if(ctx && ctx.state!=='closed')ctx.close().catch(()=>{});
      if(ws){ws.onclose=null;ws.close();} active=null;
    };
    const fail=message=>{if(done)return;done=true;cleanup();onError(message);};
    const finish=()=>{
      if(done)return;
      const transcript=parts.join(' ').trim();
      if(!transcript || transcript.length>1500){fail('Tiada transkripsi lengkap. Cuba semula atau gunakan Whisper.');return;}
      done=true;const rate=ctx.sampleRate, blob=wav(chunks,rate);cleanup();
      onDone(blob,{transcript,stt_id:'STT-'+crypto.randomUUID(),stt_provider:'elevenlabs',
        stt_model:'scribe_v2_realtime',stt_revision:'provider-managed',stt_language:'ms',stt_compute_type:'cloud',
        stt_policy:'scribe-realtime-ms-manual-v1',stt_transport:'live_websocket',stt_session_id:session,
        audio_seconds:Number((count/rate).toFixed(3)),stt_seconds:Number(((performance.now()-begin)/1000).toFixed(3)),
        stt_finalize_seconds:Number(((performance.now()-stopAt)/1000).toFixed(3)),stt_timing_basis:'capture-start-to-final-transcript'});
    };
    const stop=()=>{
      if(done||stopping)return;stopping=true;stopAt=performance.now();clearTimeout(timer);
      if(processor)processor.onaudioprocess=null;
      stream?.getTracks().forEach(t=>t.stop());onStopping();
      if(!ws||ws.readyState!==1){fail('Sambungan Scribe terputus.');return;}
      // Ensure sufficient trailing silence and minimum two seconds of model input.
      const padding=new Uint8Array(Math.max(ctx.sampleRate/2,2*ctx.sampleRate-count)*2);
      ws.send(JSON.stringify({message_type:'input_audio_chunk',audio_base_64:base64(padding),sample_rate:ctx.sampleRate,commit:true}));
      deadline=setTimeout(()=>fail('Scribe tidak melengkapkan transkripsi. Cuba semula atau pilih Whisper.'),20000);
    };
    const cancel=()=>{
      if(done)return;
      done=true;cleanup();
      rejectOpening?.(new DOMException('Rakaman dihentikan.','AbortError'));
    };
    active={stop,cancel};
    signal?.addEventListener('abort',cancel,{once:true});
    try {
      ctx=new AudioContext({sampleRate:16000});await ctx.resume();
      if(done)return;
      if(![8000,16000,22050,24000,44100,48000].includes(ctx.sampleRate))throw Error('Kadar audio tidak disokong.');
      stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
      if(done){stream.getTracks().forEach(t=>t.stop());return;}
      const response=await fetch('/api/voice/scribe-token',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',signal});
      const result=await response.json();if(!response.ok)throw Error(result.error||'Scribe tidak tersedia.');
      if(done)return;
      const query=new URLSearchParams({model_id:'scribe_v2_realtime',token:result.token,audio_format:'pcm_'+ctx.sampleRate,language_code:'ms',commit_strategy:'manual'});
      ws=new WebSocket('wss://api.elevenlabs.io/v1/speech-to-text/realtime?'+query);
      await new Promise((resolve,reject)=>{
        rejectOpening=reject;
        deadline=setTimeout(()=>reject(Error('Sambungan Scribe tamat masa.')),15000);
        ws.onerror=()=>reject(Error('Tidak dapat menyambung kepada Scribe.'));
        ws.onclose=()=>reject(Error('Scribe menutup sambungan.'));
        ws.onmessage=event=>{
          let data;try{data=JSON.parse(event.data);}catch(_){reject(Error('Respons Scribe tidak sah.'));return;}
          if(data.message_type==='session_started'){session=data.session_id||'';clearTimeout(deadline);resolve();}
          else if(!['warning','partial_transcript'].includes(data.message_type))reject(Error('Scribe menolak sesi. Semak kredit dan kebenaran API.'));
        };
      });
      rejectOpening=null;
      if(done)return;
      ws.onerror=()=>fail('Sambungan Scribe gagal. Pilih Whisper atau cuba semula.');
      ws.onclose=()=>fail('Sambungan Scribe terputus sebelum transkripsi lengkap.');
      ws.onmessage=event=>{
        let data;try{data=JSON.parse(event.data);}catch(_){fail('Respons Scribe tidak sah.');return;}
        if(data.message_type==='partial_transcript')onPartial(data.text||'');
        else if(data.message_type==='committed_transcript'){
          if(data.text)parts.push(data.text);
          if(stopping)finish();
        } else if(!['warning','session_started','committed_transcript_with_timestamps'].includes(data.message_type))
          fail('Scribe tidak dapat melengkapkan audio. Semak kredit, rangkaian dan kebenaran API.');
      };
      source=ctx.createMediaStreamSource(stream);processor=ctx.createScriptProcessor(4096,1,1);mute=ctx.createGain();mute.gain.value=0;
      processor.onaudioprocess=event=>{
        if(done||stopping)return;
        if(ws.readyState!==1||ws.bufferedAmount>1024*1024){fail('Rangkaian terlalu perlahan. Rakaman dihentikan.');return;}
        const samples=event.inputBuffer.getChannelData(0);
        const bytes=pcm(samples);chunks.push(bytes);count+=bytes.length/2;
        ws.send(JSON.stringify({message_type:'input_audio_chunk',audio_base_64:base64(bytes),sample_rate:ctx.sampleRate}));
        if(onAudioFrame?.(samples,ctx.sampleRate))stop();
      };
      source.connect(processor);processor.connect(mute);mute.connect(ctx.destination);
      begin=performance.now();timer=setTimeout(stop,55000);
      return active;
    }catch(error){if(!done){done=true;cleanup();throw error;}}
  }
  window.addEventListener('pagehide',()=>active?.cancel());
  return {start,pcm,wav};
})();
