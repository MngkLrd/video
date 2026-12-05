'use strict';
let media=null, video=null, audioContext=null, analyser=null, source=null;
let timer=null, sampleTimer=null, fingerprintTimer=null, startedAt=0, lastChatAt=0, roi=null, prevFrame=null, sessionId='', cfg=null, tabTitle='Twitch';
let fingerprintAnalyser=null, fingerprintSink=null, fingerprintSamples=[];
let samples=[], history=[], busy=false, stopped=false;
const clamp=(n,a,b)=>Math.max(a,Math.min(b,Number.isFinite(n)?n:a));
async function loadConfig(){if(cfg)return cfg;const r=await fetch(chrome.runtime.getURL('runtime-config.json'));cfg=await r.json();return cfg;}
async function api(path,body=null,signal=null){
  const c=await loadConfig();
  const options={method:body?'POST':'GET',headers:{'X-Clipper-Token':c.token}};
  if(body){options.headers['Content-Type']='application/json';options.body=JSON.stringify(body);}
  if(signal)options.signal=signal;
  const r=await fetch(c.serverUrl+path,options);const data=await r.json();if(!r.ok||!data.ok)throw new Error(data.error||`HTTP ${r.status}`);return data;
}
function analyseAudio(){
  if(!analyser)return {rms:0,peak:0,zcr:0,voice:0};
  const n=analyser.fftSize, time=new Float32Array(n);analyser.getFloatTimeDomainData(time);
  let sum=0,peak=0,cross=0;
  for(let i=0;i<n;i++){const x=time[i];sum+=x*x;peak=Math.max(peak,Math.abs(x));if(i&&((time[i]>=0)!==(time[i-1]>=0)))cross++;}
  const freq=new Float32Array(analyser.frequencyBinCount);analyser.getFloatFrequencyData(freq);
  let speech=0,total=0;const hzPerBin=audioContext.sampleRate/n;
  for(let i=1;i<freq.length;i++){const db=freq[i];if(!Number.isFinite(db)||db<=-110)continue;const power=Math.pow(10,db/10),hz=i*hzPerBin;if(hz>=80&&hz<=8000)total+=power;if(hz>=120&&hz<=4000)speech+=power;}
  return {rms:Math.sqrt(sum/n),peak,zcr:cross/Math.max(1,n-1),voice:total?speech/total:0};
}
function audioFingerprint(){
  if(!fingerprintAnalyser||!audioContext)return null;
  const n=fingerprintAnalyser.fftSize;
  const freq=new Float32Array(fingerprintAnalyser.frequencyBinCount);
  fingerprintAnalyser.getFloatFrequencyData(freq);
  const hzPerBin=audioContext.sampleRate/n;
  const edges=Array.from({length:17},(_,i)=>90*Math.pow(7600/90,i/16));
  const bands=[];
  for(let b=0;b<16;b++){
    const first=Math.max(1,Math.ceil(edges[b]/hzPerBin));
    const last=Math.min(freq.length-1,Math.floor(edges[b+1]/hzPerBin));
    let power=0,count=0;
    for(let i=first;i<=last;i++){
      const db=freq[i];
      if(!Number.isFinite(db)||db<=-120)continue;
      power+=Math.pow(10,db/10);count++;
    }
    bands.push(10*Math.log10(power/Math.max(1,count)+1e-18));
  }
  const mean=bands.reduce((a,b)=>a+b,0)/bands.length;
  const centered=bands.map(x=>x-mean);
  const norm=Math.sqrt(centered.reduce((sum,x)=>sum+x*x,0));
  if(!Number.isFinite(norm)||norm<1e-7)return null;
  const time=new Float32Array(n);fingerprintAnalyser.getFloatTimeDomainData(time);
  let energy=0;
  for(let i=0;i<n;i++)energy+=time[i]*time[i];
  const quality=Math.sqrt(energy/n);
  return {
    elapsed_seconds:Math.max(0,(performance.now()-startedAt)/1000-0.5),
    vector:centered.map(x=>x/norm),
    quality
  };
}
function visualChange(){
  if(!video||video.readyState<2||!video.videoWidth)return 0;
  const canvas=document.createElement('canvas');canvas.width=160;canvas.height=90;
  const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(video,0,0,160,90);
  const data=ctx.getImageData(0,0,160,90).data;let change=0,count=0;
  if(prevFrame){for(let i=0;i<data.length;i+=16){change+=Math.abs(data[i]-prevFrame[i])+Math.abs(data[i+1]-prevFrame[i+1])+Math.abs(data[i+2]-prevFrame[i+2]);count+=3;}}
  prevFrame=new Uint8ClampedArray(data);return count?Math.min(1,change/(count*255)):0;
}
function chatFrame(){
  if(!roi||!video||video.readyState<2||!video.videoWidth)return '';
  const x=clamp(roi.x,0,1)*video.videoWidth,y=clamp(roi.y,0,1)*video.videoHeight;
  const w=clamp(roi.w,0,1)*video.videoWidth,h=clamp(roi.h,0,1)*video.videoHeight;
  if(w<20||h<20)return '';
  const canvas=document.createElement('canvas');canvas.width=Math.min(720,Math.round(w));canvas.height=Math.min(900,Math.round(h));
  canvas.getContext('2d').drawImage(video,x,y,w,h,0,0,canvas.width,canvas.height);
  return canvas.toDataURL('image/jpeg',0.58);
}
function aggregateAudio(){
  const batch=samples.splice(0,samples.length);
  if(!batch.length)return analyseAudio();
  return {
    rms:Math.sqrt(batch.reduce((sum,x)=>sum+x.rms*x.rms,0)/batch.length),
    peak:Math.max(...batch.map(x=>x.peak)),
    zcr:batch.reduce((sum,x)=>sum+x.zcr,0)/batch.length,
    voice:batch.reduce((sum,x)=>sum+x.voice,0)/batch.length
  };
}
async function sendMetrics(){
  if(busy||stopped||!sessionId)return;busy=true;
  try{
    const a=aggregateAudio(),elapsed=(performance.now()-startedAt)/1000;
    const noise=history.slice(-60).map(x=>x.rms).filter(x=>x>0.001).sort((x,y)=>x-y);
    const baseline=noise.length?noise[Math.floor(noise.length/2)]:0.004;
    const voiceFactor=clamp((a.voice-0.20)/0.48,0,1);
    const zcrFactor=a.zcr<0.015?clamp(a.zcr/0.015,0,1):a.zcr>0.24?clamp(1-(a.zcr-0.24)/0.16,0,1):1;
    const levelRatio=a.rms/Math.max(0.0025,baseline*0.85);
    const levelFactor=clamp((levelRatio-0.75)/1.8,0,1);
    const speechConfidence=clamp(voiceFactor*0.48+zcrFactor*0.27+levelFactor*0.25,0,1);
    const speechLike=speechConfidence>=0.58;
    history.push({rms:a.rms});if(history.length>90)history.shift();
    const payload={session_id:sessionId,elapsed_seconds:elapsed,audio_rms:a.rms,audio_peak:a.peak,voice_band_ratio:a.voice,speech_like:speechLike,speech_confidence:speechConfidence,visual_change:visualChange()};
    if(roi&&elapsed-lastChatAt>=2){payload.chat_frame=chatFrame();lastChatAt=elapsed;}
    await api('/api/live-scout/metrics',payload);
    const fingerprintBatch=fingerprintSamples.slice(0,4);
    if(fingerprintBatch.length){
      await api('/api/live-scout/fingerprints',{session_id:sessionId,fingerprints:fingerprintBatch});
      fingerprintSamples.splice(0,fingerprintBatch.length);
    }
  }catch(e){
    console.warn('Live Scout telemetry failed:',e);
    if(/сессия не активна|уже остановлена|not active/i.test(String(e.message||'')))await stopCapture(false);
  }
  finally{busy=false;}
}
async function begin(message){
  await loadConfig();
  const state=await api('/api/live-scout/extension-state');
  if(!state.session)throw new Error('Сначала запусти сессию Live Scout в основном приложении.');
  sessionId=state.session.id;tabTitle=message.tabTitle||'Twitch';
  const audio={mandatory:{chromeMediaSource:'tab',chromeMediaSourceId:message.streamId}};
  const videoConstraints={mandatory:{chromeMediaSource:'tab',chromeMediaSourceId:message.streamId,maxWidth:1280,maxHeight:720,maxFrameRate:10}};
  media=await navigator.mediaDevices.getUserMedia({audio,video:videoConstraints});
  video=document.getElementById('capture');video.srcObject=new MediaStream(media.getVideoTracks());await video.play();
  const audioTracks=media.getAudioTracks();
  let audioAvailable=false,audioWarning='';
  if(audioTracks.length){
    audioContext=new AudioContext({latencyHint:'interactive'});
    source=audioContext.createMediaStreamSource(new MediaStream(audioTracks));
    analyser=audioContext.createAnalyser();analyser.fftSize=2048;
    fingerprintAnalyser=audioContext.createAnalyser();
    fingerprintAnalyser.fftSize=16384;fingerprintAnalyser.smoothingTimeConstant=0;
    fingerprintSink=audioContext.createGain();fingerprintSink.gain.value=0;
    source.connect(analyser);source.connect(fingerprintAnalyser);
    analyser.connect(audioContext.destination);fingerprintAnalyser.connect(fingerprintSink);
    fingerprintSink.connect(audioContext.destination);
    await audioContext.resume().catch(()=>{});
    audioAvailable=audioContext.state==='running';
    if(!audioAvailable)audioWarning='Браузер не разрешил воспроизведение захваченного звука. Нажми «Включить звук трансляции» в расширении.';
  }else audioWarning='У выбранной вкладки нет доступной аудиодорожки.';
  await api('/api/live-scout/capture-start',{session_id:sessionId,tab_title:tabTitle});
  startedAt=performance.now();stopped=false;history=[];prevFrame=null;lastChatAt=0;roi=null;fingerprintSamples=[];
  sampleTimer=setInterval(()=>{if(!stopped){samples.push(analyseAudio());if(samples.length>20)samples.shift();}},100);
  fingerprintTimer=setInterval(()=>{
    if(stopped||!sessionId||fingerprintSamples.length>=12)return;
    const point=audioFingerprint();if(point)fingerprintSamples.push(point);
  },500);
  timer=setInterval(sendMetrics,1000);
  media.getTracks().forEach(track=>track.addEventListener('ended',()=>stopCapture(true),{once:true}));
  await chrome.storage.local.set({captureActive:true,captureTabTitle:tabTitle,audioAvailable,audioWarning,chatRegionSet:false});
  return {ok:true,audioAvailable,width:video.videoWidth,height:video.videoHeight};
}
async function stopCapture(notifyServer=true){
  const stoppingSession=sessionId,finalBatch=fingerprintSamples.slice(0,12);
  stopped=true;if(timer){clearInterval(timer);timer=null;}if(sampleTimer){clearInterval(sampleTimer);sampleTimer=null;}
  if(fingerprintTimer){clearInterval(fingerprintTimer);fingerprintTimer=null;}
  samples=[];fingerprintSamples=[];
  if(media){media.getTracks().forEach(t=>{try{t.stop();}catch(_){}});media=null;}
  if(video){video.pause();video.srcObject=null;}
  if(audioContext){await audioContext.close().catch(()=>{});audioContext=null;}
  source=null;analyser=null;fingerprintAnalyser=null;fingerprintSink=null;roi=null;prevFrame=null;
  if(notifyServer&&stoppingSession&&finalBatch.length){
    const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),1500);
    try{await api('/api/live-scout/fingerprints',{session_id:stoppingSession,fingerprints:finalBatch},controller.signal);}
    catch(e){console.warn('Final fingerprint flush failed:',e);}
    finally{clearTimeout(timeout);}
  }
  if(notifyServer&&stoppingSession){try{await api('/api/live-scout/stop',{session_id:stoppingSession});}catch(_){}}
  await chrome.storage.local.set({captureActive:false,captureTabId:null,captureTabTitle:'',audioAvailable:false,chatRegionSet:false});
  sessionId='';
}
chrome.runtime.onMessage.addListener((message,sender,sendResponse)=>{
  if(message?.target!=='offscreen')return;
  if(message.type==='START_CAPTURE')begin(message).then(sendResponse).catch(e=>{stopCapture(false);sendResponse({ok:false,error:e.message});});
  else if(message.type==='SET_ROI'){roi=message.roi;sendResponse({ok:true});}
  else if(message.type==='RESUME_AUDIO'){
    (async()=>{
      if(!audioContext)return {ok:false,audioAvailable:false,audioWarning:'У вкладки нет доступной аудиодорожки.'};
      await audioContext.resume().catch(()=>{});
      const available=audioContext.state==='running';
      return {ok:true,audioAvailable:available,audioWarning:available?'':'Браузер всё ещё блокирует аудиовывод.'};
    })().then(sendResponse);
  }
  else if(message.type==='STOP_CAPTURE')stopCapture(true).then(()=>sendResponse({ok:true}));
  return true;
});
