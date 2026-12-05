/* A shared caption designer, independent from recognition and timeline data. */
(()=> {
 const defaults={font_id:'legacy',style:'clean',position:'bottom',size:100,color:'#ffffff',accent:'#ffdb35',outline_color:'#000000',outline:6.5,shadow:0,highlight:false,animation:'none'};
 const $=id=>document.getElementById(id);
 let fonts=[{id:'legacy',name:'Arial',family:'Arial',bold:false}],presets=[],loaded=new Map(),draft=null,apply=null,serial=0,raf=0,started=0;
 function normalize(raw){
  const d={...defaults,...(raw||{})};
  for(const [key,valid] of Object.entries({style:['clean','bold','boxed'],position:['bottom','center','top'],animation:['none','fade','pop']}))if(!valid.includes(d[key]))d[key]=defaults[key];
  for(const [key,min,max] of [['size',50,150],['outline',0,15],['shadow',0,10]])d[key]=Number.isFinite(Number(d[key]))?Math.min(max,Math.max(min,Number(d[key]))):defaults[key];
  for(const key of ['color','accent','outline_color'])if(!/^#[a-f0-9]{6}$/i.test(d[key]))d[key]=defaults[key];
  d.highlight=d.highlight===true;
  if(!/^(legacy|open-sans-heavy|noto-sans|noto-serif|custom-[a-f0-9]{24})$/.test(d.font_id))d.font_id='legacy';
  return Object.fromEntries(Object.keys(defaults).map(k=>[k,d[k]]));
 }
 const summary=d=>{d=normalize(d);return (fonts.find(f=>f.id===d.font_id)?.name||d.font_id)+' · '+d.size+'%'+(d.highlight?' · по словам':'');};
 async function fetchData(path,body,raw=false){
  const r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':raw?'application/octet-stream':'application/json'},body:raw?body:JSON.stringify(body)});
  const j=await r.json();if(!r.ok||!j.ok)throw Error(j.error||'Не удалось выполнить запрос.');return j;
 }
 function family(id){
  if(id==='legacy')return 'Arial';
  if(!loaded.has(id)){
   const face=new FontFace('clipper-'+id,'url(/api/caption-studio/fonts/'+id+')');
   loaded.set(id,face.load().then(f=>{document.fonts.add(f);return f;}).catch(()=>{loaded.delete(id);return null;}));
  }
  return 'clipper-'+id;
 }
 function paint(el,cue,raw,time,frame,displayText){
  const d=normalize(raw);if(!cue){el.replaceChildren();return;}
  const text=displayText??cue.text,words=Array.isArray(cue.words)?cue.words:[],parts=text.match(/\S+|\s+/g)||[];
  const tokens=parts.filter(s=>/\S/.test(s)),valid=d.highlight&&words.length&&words.length===tokens.length;
  const active=valid?words.findIndex(w=>time>=w.start&&time<w.end):-1;
  const signature=JSON.stringify([text,active,d.color,d.accent]);
  if(el.dataset.studioPaint!==signature){
   el.dataset.studioPaint=signature;el.replaceChildren();let i=0;
   for(const p of parts){if(!/\S/.test(p)){el.append(document.createTextNode(p));continue;}const span=document.createElement('span');span.textContent=p;span.style.color=i++===active?d.accent:d.color;el.append(span);}
  }
  const f=Math.max(8,Math.min(frame.clientWidth,frame.clientHeight)*.052*d.size/100);
  el.style.fontSize=f+'px';el.style.fontFamily='"'+family(d.font_id)+'",Arial,sans-serif';
  el.style.fontWeight=d.style==='bold'?'700':'400';el.style.color=d.color;el.style.webkitTextStroke=(f*d.outline/100)+'px '+d.outline_color;
  el.style.paintOrder='stroke fill';el.style.textShadow=d.shadow?'0 '+f*d.shadow/100+'px '+f*d.shadow/100+'px #000':'none';
  el.style.background=d.style==='boxed'?'rgba(0,0,0,.57)':'transparent';el.style.top=d.position==='top'?'7%':d.position==='center'?'50%':'auto';el.style.bottom=d.position==='bottom'?'12%':'auto';
  const elapsed=Math.max(0,time-cue.start),progress=Math.min(1,elapsed/.18);
  const size=d.animation==='pop'?.85+.15*progress:1;
  el.style.opacity=d.animation==='fade'?String(progress):'1';el.style.transform=(d.position==='center'?'translateY(-50%) ':'')+'scale('+size+')';
 }
 function shiftCue(c,start,end,delta){
  const result={...c,start,end};delete result.words;
  if(c.words&&Math.abs(end-start-(c.end-c.start))<.005)result.words=c.words.map(w=>({...w,start:w.start+delta,end:w.end+delta}));
  return result;
 }
 const fieldNames=['font_id','style','size','position','color','accent','outline_color','outline','shadow','highlight','animation'];
 function sync(){
  for(const k of fieldNames){const el=$('cs_'+k);if(k==='highlight')el.checked=draft[k];else el.value=draft[k];}
  $('cs_sizeValue').textContent=draft.size+'%';$('cs_outlineValue').textContent=draft.outline+'%';$('cs_shadowValue').textContent=draft.shadow+'%';
 }
 function updateCatalog(data){
  fonts=data.fonts||fonts;presets=data.presets||presets;
  const font=$('cs_font_id'),preset=$('cs_preset');
  font.replaceChildren(...fonts.map(f=>new Option(f.name,f.id)));
  preset.replaceChildren(new Option('Выбрать стиль…',''),...presets.map(p=>new Option(p.name,p.id)));
 }
 function preview(now){
  if(!$('captionStudioDialog').open)return;
  const t=((now-started)/1000)%3.6;const cue={start:0,end:3,text:'Вот это\nсильный момент!',words:[{start:0,end:.65},{start:.65,end:1.35},{start:1.35,end:2.15},{start:2.15,end:3}]};
  const el=$('cs_caption');el.hidden=t>=3; if(!el.hidden)paint(el,cue,draft,t,$('cs_frame'));raf=requestAnimationFrame(preview);
 }
 async function open(value,cb){
  const dialog=$('captionStudioDialog'),id=++serial;draft=normalize(value);apply=cb;
  $('cs_status').textContent='Загрузка шрифтов…';dialog.showModal();started=performance.now();cancelAnimationFrame(raf);raf=requestAnimationFrame(preview);
  try{const data=await fetchData('/api/caption-studio');if(id!==serial||!dialog.open)return;updateCatalog(data);if(!fonts.some(f=>f.id===draft.font_id)){$('cs_status').textContent='Шрифт отсутствует, выбери другой.';draft.font_id='legacy';}else $('cs_status').textContent='';sync();}
  catch(e){if(id===serial)$('cs_status').textContent=e.message;}
 }
 document.addEventListener('DOMContentLoaded',()=>{
  const dialog=$('captionStudioDialog');
  for(const k of fieldNames)$('cs_'+k).addEventListener('input',e=>{draft=normalize({...draft,[k]:k==='highlight'?e.target.checked:e.target.value});sync();});
  $('cs_preset').addEventListener('change',e=>{const p=presets.find(p=>p.id===e.target.value);if(p){draft=normalize(p.design);sync();started=performance.now();}});
  $('cs_import').addEventListener('change',async e=>{const file=e.target.files[0];if(!file)return;try{if(file.size>8*1024*1024)throw Error('Размер шрифта не более 8 МБ.');const data=await fetchData('/api/caption-studio/fonts',file,true);updateCatalog(data);draft.font_id=data.id;sync();$('cs_status').textContent='Шрифт установлен.';}catch(err){$('cs_status').textContent=err.message;}finally{e.target.value='';}});
  $('cs_save').addEventListener('click',async()=>{try{const r=await fetchData('/api/caption-studio/presets',{name:$('cs_name').value,design:draft});updateCatalog(await fetchData('/api/caption-studio'));sync();$('cs_preset').value=r.preset.id;$('cs_status').textContent='Пресет сохранён.';}catch(e){$('cs_status').textContent=e.message;}});
  $('cs_apply').addEventListener('click',()=>{const cb=apply,d=normalize(draft);dialog.close();if(cb)cb(d);});
  $('cs_cancel').addEventListener('click',()=>dialog.close());dialog.addEventListener('close',()=>{if(!dialog.open)cancelAnimationFrame(raf);});
  fetchData('/api/caption-studio').then(updateCatalog).catch(()=>{});
 });
 window.CaptionStudio={normalize,summary,open,paint,shiftCue};
})();
