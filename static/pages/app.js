'use strict';
const $=id=>document.getElementById(id);
const records=[];
function textElement(tag,text,cls){const node=document.createElement(tag);node.textContent=text;if(cls)node.className=cls;return node;}
async function request(path,options){const response=await fetch(path,options);const data=await response.json();if(!response.ok)throw Error(data.error||'Permintaan gagal.');return data;}
const answerMethods={baseline:'Jawapan asas daripada peraturan',rag_grounded:'RAG bersumber: model AI memilih jawapan klinik yang disahkan',rag_source_fallback:'RAG: jawapan sumber disahkan digunakan',rag_missing:'RAG: tiada bukti jawapan yang memadai',rag_unavailable:'RAG belum tersedia',safety_fixed:'Jawapan batasan keselamatan tetap',sqlite_form:'Urusan temu janji melalui SQLite'};
function updateMode(){const isRag=$('answerMode').value==='rag';$('modeLabel').textContent=isRag?'RAG bersumber':$('useLlm').checked?'Asas + pengelasan model AI':'Mod asas';}
try{const saved=localStorage.getItem('clinic-answer-mode');if(['rag','baseline'].includes(saved))$('answerMode').value=saved;}catch(_error){}
$('answerMode').addEventListener('change',()=>{updateMode();try{localStorage.setItem('clinic-answer-mode',$('answerMode').value);}catch(_error){}});
$('useLlm').addEventListener('change',updateMode);updateMode();
document.querySelectorAll('#suggestions button').forEach(button=>button.addEventListener('click',()=>{$('question').value=button.textContent;$('question').focus();}));
async function connectModels(){
  $('connect').disabled=true;$('connection').textContent='Menyemak sambungan model AI…';
  try{const data=await request('/api/models');const previous=$('model').value;$('model').replaceChildren();data.models.forEach(name=>{const option=textElement('option',name);option.value=name;$('model').append(option);});
    if(data.models.includes(previous))$('model').value=previous;else if(data.models.length)$('model').value=data.models[0];
    $('useLlm').disabled=!data.models.length;
    if(data.models.length)$('useLlm').checked=true;
    $('connection').textContent=data.models.length?'Model aktif sedia: '+$('model').value:'Tiada model AI ditemukan. Semak tetapan .env.local.';
  }catch(error){$('connection').textContent=error.message;$('useLlm').checked=false;$('useLlm').disabled=true;$('model').replaceChildren(textElement('option','Model belum tersedia'));$('model').options[0].value='';}
  finally{$('connect').disabled=false;updateMode();}
}
$('connect').addEventListener('click',connectModels);
async function refreshKnowledge(){
  try{const data=await request('/api/rag/status');const emb=data.embedding_model?' · '+data.embedding_model:'';$('ragStatus').textContent=data.message+(data.version?' ('+data.chunk_count+' petikan'+emb+')':'');
    if($('knowledgeSources')){$('knowledgeSources').replaceChildren();(data.sources||[]).forEach(source=>$('knowledgeSources').append(textElement('p',source.id+' · '+source.title+' · '+(source.information_status==='unavailable'?'belum tersedia':'maklumat diluluskan'),'muted')));}
  }catch(error){$('ragStatus').textContent=error.message;}
}
$('rebuildKnowledge').addEventListener('click',async()=>{
  $('rebuildKnowledge').disabled=true;$('ask').disabled=true;$('ragStatus').textContent='Membina indeks pengetahuan…';
  try{await request('/api/rag/rebuild',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});await refreshKnowledge();}
  catch(error){$('ragStatus').textContent=error.message;}
  finally{$('rebuildKnowledge').disabled=false;$('ask').disabled=false;}
});
$('form').addEventListener('submit',async event=>{
  event.preventDefault();const question=$('question').value.trim();if(!question)return;
  if(containsIc(question)){
    $('question').value='';
    $('status').textContent='Sila masukkan nombor IC di borang semakan profil.';
    return;
  }
  if(window.clinicVoice?.busy()){$('status').textContent='Selesaikan rakaman dan semakan transkripsi dahulu.';return;}
  const voiceMeta=window.clinicVoice?.metadata(question)||{input_method:'text'};
  window.clinicVoice?.clearReply();
  $('ask').disabled=true;$('status').textContent='Memproses soalan dan menyemak sumber…';$('result').hidden=true;
  try{
    const start=performance.now();const result=await request('/api/question',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question,use_llm:$('useLlm').checked,model:$('model').value,answer_mode:$('answerMode').value})});
    Object.assign(result,voiceMeta);
    result.total_seconds=((performance.now()-start)/1000).toFixed(3);result.timestamp=new Date().toISOString();result.test_id='DEV-'+String(records.length+1).padStart(3,'0');records.push(result);
    window.dispatchEvent(new CustomEvent('clinic-answer',{detail:result}));
    $('answerText').textContent=result.answer;$('answerMethod').textContent=answerMethods[result.answer_method]||result.answer_method;
    const routeNames={rules:'Peraturan bahasa',local_llm:'Pengelasan model AI',fallback:'Kategori sandaran'};
    $('route').textContent=routeNames[result.route]||result.route;
    $('proposalIntent').textContent=result.proposal_intent?(result.proposal_intent+' ('+(routeNames[result.proposal_intent_route]||result.proposal_intent_route||'')+')'):'—';
    $('source').textContent=result.source.length?result.source.join('; '):'Tiada sumber digunakan untuk jawapan ini.';
    $('knowledgeVersion').textContent=result.knowledge_version||'Tidak menggunakan indeks pengetahuan';
    $('duration').textContent=result.seconds+' saat (pelayan), '+result.total_seconds+' saat (keseluruhan permintaan)';$('note').textContent=result.note;
    $('retrievedEvidence').replaceChildren();
    if(result.retrieved&&result.retrieved.length){$('retrievedEvidence').append(textElement('h3','Petikan yang ditemui'));
      result.retrieved.forEach(e=>{const card=textElement('article','', 'evidence-card');card.append(textElement('strong',e.source_id+' · '+e.title),textElement('p',e.text),textElement('p',e.source_file+' · '+e.source_revision+' · skor keserupaan '+e.similarity+' · '+((result.selected_source_ids||[]).includes(e.source_id)?'digunakan dalam jawapan':'ditemui sahaja'),'meta'));$('retrievedEvidence').append(card);});
    }
    $('result').hidden=false;$('status').textContent='';
    if($('history')){if(records.length===1)$('history').replaceChildren();const item=document.createElement('details');item.append(textElement('summary',result.test_id+' · '+result.question),textElement('p',result.answer),textElement('p',(result.proposal_intent||result.intents.join(', '))+' · '+result.answer_method+' · '+result.total_seconds+' saat','meta'));$('history').prepend(item);}
    if($('count'))$('count').textContent=records.length;
    if($('export'))$('export').disabled=false;
  }catch(error){$('status').textContent=error.message;}finally{$('ask').disabled=false;}
});
if($('export'))$('export').addEventListener('click',async()=>{
  $('export').disabled=true;
  try{const data=await request('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({records})});const link=document.createElement('a');link.href=data.url;link.download=data.filename;link.textContent='Muat turun CSV';$('exportStatus').replaceChildren(document.createTextNode('Disimpan dalam folder exports: '+data.filename+'. '),link);link.click();}
  catch(error){$('exportStatus').textContent='Eksport gagal: '+error.message;}
  finally{$('export').disabled=false;}
});
request('/api/info').then(({data,version})=>{
  if(version!=='0.8.0'){$('ask').disabled=true;$('status').textContent='Pelayan versi lama sedang digunakan. Eksport keputusan, tutup pelayan lama dan buka semula START_RECEPTIONIST.cmd.';}
  const svc=data.services.join(', ');
  const rows=[['Perkhidmatan',svc?svc[0].toUpperCase()+svc.slice(1):'']];
  if(data.scenario_id==='visklinik'||data.scenario_id==='dermklinik'){
    rows.push(['Konsultasi',data.consultation_price+' baharu · '+data.followup_price+' susulan'],
      ['Pakar',data.specialists.map(x=>specialistLabel(x.name)).join('; ')],
      ['Panel disenaraikan',(data.insurance_panels||[]).join(', ')]);
  }
  const format=t=>{const [h,m]=t.split(':').map(Number);return `${h%12||12}.${String(m).padStart(2,'0')} ${h<12?'pagi':h<14?'tengah hari':h<19?'petang':'malam'}`;};
  for(const [day,hours] of Object.entries(data.hours))rows.push([day[0].toUpperCase()+day.slice(1),hours?format(hours.open)+' – '+format(hours.close):'Tutup']);
  rows.forEach(([label,value])=>$('facts').append(textElement('dt',label),textElement('dd',value)));
  $('additionalFacts').textContent='Semak kekosongan terkini dalam bahagian Temu janji.';
}).catch(()=>$('facts').textContent='Data klinik tidak dapat dimuatkan.');
refreshKnowledge();connectModels();

function specialistLabel(value){return value.replace(/ \(rekaan\)$/i,'');}
function patientLabel(value){return value.replace(/^Pesakit Demo /i,'Pesakit ');}

const pages=['receptionist','questions','appointments','registration'];
function showPage(focus=false){
  const hash=location.hash.slice(1);
  const page=pages.includes(hash)?hash:hash==='conversation'||!hash?'receptionist':null;
  if(!page)return;
  pages.forEach(id=>$(id).hidden=id!==page);
  document.querySelectorAll('[data-page]').forEach(link=>{
    if(link.dataset.page===page)link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  });
  if(focus){
    const heading=$(page).querySelector('h1');
    heading.tabIndex=-1;
    heading.focus({preventScroll:true});
    window.scrollTo({top:0});
  }
}
window.addEventListener('hashchange',()=>showPage(true));
document.querySelectorAll('[data-appointment]').forEach(link=>{
  link.addEventListener('click',()=>appointmentTab(link.dataset.appointment==='manage'));
});
showPage();
