'use strict';
// Wait for speech, then finish the turn after a short quiet interval.
function speechBoundary() {
  let elapsed=0, voiced=0, quiet=0;
  return (samples, milliseconds)=>{
    elapsed+=milliseconds;
    let energy=0;
    for(const sample of samples)energy+=sample*sample;
    if(Math.sqrt(energy/samples.length)>=0.015){
      voiced+=milliseconds;
      quiet=0;
    }else{
      quiet+=milliseconds;
    }
    if(voiced>=180 && (quiet>=1050 || elapsed>=35000))return 'speech';
    if(voiced<180 && elapsed>=12000)return 'silence';
    return null;
  };
}

function listenWithWhisper(signal){
  return new Promise((resolve,reject)=>{
    let stream, context, recorder, timer, settled=false;
    const chunks=[];
    const boundary=speechBoundary();
    const aborted=()=>finish(null,new DOMException('Rakaman dihentikan.','AbortError'));
    function cleanup(){
      clearInterval(timer);
      stream?.getTracks().forEach(track=>track.stop());
      context?.close().catch(()=>{});
      signal.removeEventListener('abort',aborted);
    }
    function finish(blob,error=null){
      if(settled)return;
      settled=true;
      if(recorder?.state==='recording')recorder.stop();
      cleanup();
      if(error)reject(error);
      else resolve(blob);
    }
    async function start(){
      try{
        signal.throwIfAborted();
        stream=await navigator.mediaDevices.getUserMedia({
          audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true},video:false
        });
        if(settled){stream.getTracks().forEach(track=>track.stop());return;}
        context=new AudioContext();
        const analyser=context.createAnalyser();
        context.createMediaStreamSource(stream).connect(analyser);
        const samples=new Float32Array(analyser.fftSize);
        const mime=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'].find(x=>MediaRecorder.isTypeSupported(x));
        recorder=new MediaRecorder(stream,mime?{mimeType:mime}:undefined);
        recorder.addEventListener('dataavailable',event=>{if(event.data.size)chunks.push(event.data);});
        recorder.addEventListener('error',()=>finish(null,Error('Rakaman mikrofon gagal.')));
        recorder.addEventListener('stop',()=>finish(new Blob(chunks,{type:recorder.mimeType||'audio/webm'})));
        recorder.start(400);
        context.resume().catch(error=>finish(null,error));
        timer=setInterval(()=>{
          if(recorder.state!=='recording')return;
          analyser.getFloatTimeDomainData(samples);
          const end=boundary(samples,50);
          if(end==='speech')recorder.stop();
          if(end==='silence')finish(null);
        },50);
      }catch(error){finish(null,error);}
    }
    signal.addEventListener('abort',aborted,{once:true});
    start();
  });
}

function listenWithScribe(signal){
  return new Promise((resolve,reject)=>{
    if(signal.aborted){reject(signal.reason);return;}
    const capture=new AbortController();
    const boundary=speechBoundary();
    const aborted=()=>finish(null,signal.reason);
    function finish(data,error=null){
      signal.removeEventListener('abort',aborted);
      capture.abort();
      if(error)reject(error);
      else resolve(data);
    }
    signal.addEventListener('abort',aborted,{once:true});
    window.clinicScribe.start({
      signal:capture.signal,
      onPartial:()=>{},
      onStopping:()=>{},
      onAudioFrame:(samples,rate)=>{
        const end=boundary(samples,samples.length*1000/rate);
        if(end==='silence')finish(null);
        return end==='speech';
      },
      onDone:(_blob,data)=>finish(data),
      onError:message=>finish(null,Error(message))
    }).catch(error=>finish(null,error));
  });
}

async function listenForCallReply(provider,signal){
  if(!navigator.mediaDevices?.getUserMedia||!window.AudioContext){
    throw Error('Pelayar ini tidak menyokong mikrofon.');
  }
  if(provider==='scribe')return listenWithScribe(signal);
  if(!window.MediaRecorder)throw Error('Rakaman suara tidak disokong.');
  const blob=await listenWithWhisper(signal);
  if(!blob)return null;
  return request('/api/voice/transcribe',{
    method:'POST',headers:{'Content-Type':blob.type},body:blob,signal
  });
}
