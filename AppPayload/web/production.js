'use strict';
// The production desk is a thin client of the real queued media engine.
let productionCollapsed=new Set();try{productionCollapsed=new Set(JSON.parse(localStorage.getItem('clipper.production.collapsed')||'[]'));}catch(e){}
let productionDeleting=new Set();
let productionCameraDraft=null,productionCameraSaved=null,productionCameraTarget='',productionCameraJob='',productionCameraBusy=false;
const productionSaveSelected=new Set();let productionSaving=false;
let productionUI={source:'url', output:'long', filter:'all', busy:false, error:'', signature:'', sourcesSignature:''};
function productionPressed(selector, value, attr){
 for (const b of $$(selector)) b.setAttribute('aria-pressed',String(b.dataset[attr]===String(value)));
}
function selectProductionSource(id){
 productionUI.source='library';
 renderProduction(true);
 $('#productionLibrary').value=id;
 $('#productionUrl').value='';
 productionUI.error='';
 updateProductionForm();
}
function parseProductionTime(input){
 const text=input.trim();
 if(!text)return null;
 if(!/^\d{1,6}(?::[0-5]\d){0,2}(?:[.,]\d{1,3})?$/.test(text))
  throw Error('Таймкод: введи ЧЧ:ММ:СС, ММ:СС или секунды.');
 const seconds=text.replace(',','.').split(':').reduce((n,val)=>n*60+Number(val),0);
 if(!Number.isFinite(seconds)||seconds>604800)throw Error('Таймкод превышает допустимый диапазон.');
 return seconds;
}
function updateProductionForm(){
 const p=productionUI,s=sourceMap($('#productionLibrary').value);let a=$('#productionAnalysis').value;
 const genre=$('#productionGenre').value;
 const res=$('#productionResolution').value;
 const folder=p.source==='folder';
 if(folder){p.output='long';$('#productionLongMode').value='conversation';}
 const conversation=p.output==='long'&&$('#productionLongMode').value==='conversation';
 const digest=p.output==='long'&&$('#productionLongMode').value==='digest';
 for(const opt of $('#productionAnalysis').options)opt.disabled=digest&&['fast','balanced','sparse'].includes(opt.value);
 if(digest&&['fast','balanced','sparse'].includes(a)){$('#productionAnalysis').value='auto';a='auto';}
 for(const b of $$('[data-production-output]'))b.disabled=folder&&b.dataset.productionOutput!=='long';
 productionPressed('[data-production-source]',p.source,'productionSource');
 productionPressed('[data-production-output]',p.output,'productionOutput');
 productionPressed('[data-production-minutes]',$('#productionMinutes').value,'productionMinutes');
 $('#productionUrlPanel').hidden=p.source!=='url';
 $('#productionLibraryPanel').hidden=p.source!=='library';
 $('#productionFolderPanel').hidden=!folder;
 $('#productionFolder').disabled=!folder;$('#productionFolder').required=folder;
 $('#productionRange').hidden=folder;
 for(const id of ['productionRangeStart','productionRangeEnd'])$('#'+id).disabled=folder;
 $('#productionLongModePanel').hidden=p.output!=='long';
 $('#productionLongMode').disabled=folder||p.output!=='long';
 $('#productionRetentionPanel').hidden=!conversation;$('#productionRetain').disabled=!conversation;
 $('#productionConversationFocusPanel').hidden=!conversation;$('#productionConversationFocus').disabled=!conversation;

 $('#productionLongPanel').hidden=p.output==='shorts'||conversation;
 $('#productionShortPanel').hidden=p.output==='long';
 $('#productionCaptionCensorRow').hidden=p.output==='long'||!$('#productionSubtitles').checked;
 $('#productionCaptionDesignRow').hidden=$('#productionCaptionCensorRow').hidden;$('#productionCaptionDesignLabel').textContent=CaptionStudio.summary(productionUI.captionDesign);
 $('#productionWebcamPanel').hidden=p.output==='long';
 $('#productionLongFramingRow').hidden=p.output==='shorts';
 $('#productionLongFraming').disabled=p.output==='shorts';
 $('#productionCombineRow').hidden=p.output==='long';
 $('#productionSubtitlesRow').hidden=p.output==='long';
 $('#productionEffectsGrid').classList.toggle('long-only',p.output==='long');
 $('#productionGrayStrength').disabled=!$('#productionGray').checked;

 $('#productionUrl').required=p.source==='url';$('#productionUrl').disabled=p.source!=='url';
 $('#productionLibrary').required=p.source==='library';$('#productionLibrary').disabled=p.source!=='library';
 $('#productionMinutes').disabled=p.output==='shorts'||conversation;
 for(const id of ['productionCount','productionShortMin','productionShortMax','productionFraming','productionCombine','productionSubtitles','productionWebcam','productionWebcamSize']) $('#'+id).disabled=p.output==='long';
 const long=digest?`1 выжимка · до ${$('#productionMinutes').value||'—'} мин · весь диапазон`:conversation?`1 выпуск · сохранить до ${$('#productionRetain').value}% · разговор`:p.output==='shorts'?'':`1 видео · ${$('#productionMinutes').value||'—'} мин · 16:9`;
 const short=p.output==='long'?'':`${$('#productionCount').value||'—'} Shorts · ${$('#productionShortMin').value}–${$('#productionShortMax').value} сек · 9:16`+($('#productionShortPacing').checked?' · плотный монтаж':'');
 $('#productionSummary').textContent=[long,short].filter(Boolean).join(' + ')+' · '+res+'p'+(p.output!=='long'&&$('#productionSplitScreen').checked?' · Split Screen':'')+(p.output!=='long'&&$('#productionSubtitles').checked?' · субтитры':'')+($('#productionCensor').checked?' · без мата':'')+($('#productionMirror').checked?' · зеркало':'')+($('#productionGray').checked?' · серый '+$('#productionGrayStrength').value+'%':'');
 $('#productionSourceMeta').textContent=s?`${s.kind==='vod'?'Twitch VOD':'Локальный файл'} · ${s.duration?dur(s.duration):'длительность уточнится при запуске'}${s.local_path?' · на диске':''}`:'Выбери сохранённый VOD или открой видео с диска.';
 $('#productionBriefPanel').hidden=a!=='semantic';
 $('#productionBrief').disabled=a!=='semantic';
 const rangeStart=$('#productionRangeStart').value.trim(),rangeEnd=$('#productionRangeEnd').value.trim();
 $('#productionRangeSummary').textContent=rangeStart||rangeEnd?'Отрезок анализа · '+(rangeStart||'начало')+' – '+(rangeEnd||'конец'):'Отрезок анализа · вся запись';
 const url=$('#productionUrl').value.trim();
 $('#productionUrlHint').textContent=!url?'Ссылка на запись Twitch. Весь VOD не нужно скачивать вручную.':/^https:\/\/(www\.|m\.)?twitch\.tv\/videos\/\d+(?:[?#].*)?$/i.test(url)?'Запись Twitch распознана. Название и длительность загрузятся при запуске.':'Нужна ссылка на архив записи: twitch.tv/videos/…';
 $('#productionAnalysisHint').textContent={
 auto:p.source==='url'||s?.kind==='vod'&&!s?.local_path?(p.output==='shorts'?($('#productionGenre').value==='talk'?'Потоковый анализ звука; Whisper только для выбранных Shorts.':'Ускоренный отбор по превью Twitch, с резервным переходом на звук. Whisper для выбранных Shorts при субтитрах.'):'Потоковый поиск по звуку и, если доступны веса, речи Whisper.'):(p.output==='shorts'&&$('#productionGenre').value!=='talk'?'Быстрый поиск по ключевым кадрам и аудио; Whisper для выбранных субтитров.':'Локальный анализ за один проход аудио и Whisper, если доступна модель; иначе быстрые сигналы.'),
 sparse:'Twitch: готовые кадры для перемотки, если они доступны. Локальный файл: только ключевые кадры. Без анализа речи всего исходника; короткие события могут быть пропущены.',
 balanced:'Сравнивает изменения звука и кадра с окружающим фоном. Не требует AI-моделей.',
 fast:'Быстрее на длинных VOD: поиск по аудио. Тихие визуальные события могут быть пропущены.',
 speech:'Использует Whisper, чтобы учитывать речь, вместе с аудио и (для игр) кадрами.',
 semantic:'Qwen оценивает завязку, результат, понятность и тему; исключает рекламу и проверяет связь частей. Требуется текст (Whisper или готовые субтитры).'
 }[a];
 if(digest)$('#productionAnalysisHint').textContent='Выжимка: Whisper ищет связные главы по всей записи. Сохраняются цельные реплики, ответы и подтверждённая звуком и кадрами активность. Пустые паузы не добавляются ради длительности. Qwen (по выбору) проверяет главы с соседним контекстом.';
 if(conversation)$('#productionAnalysisHint').textContent='Whisper находит речь по всей записи. Монтаж различает обсуждения, монологи, реакции, коллы, рекламу и технические реплики. AI-режиссёр уточняет категории и связи через Qwen; при отказе используется речевая оценка.';
 const localText=p.source==='library'&&!!s?.has_subtitles;
 const needsWhisper=(digest||conversation||['speech','semantic'].includes(a))&&!appState.dependencies?.faster_whisper&&!(a==='semantic'&&localText);
 const needsPacingWhisper=p.output!=='long'&&$('#productionShortPacing').checked&&(!appState.dependencies?.faster_whisper||!appState.components?.whisper_models?.includes($('#productionWhisper').value));
 $('#productionPacingDependency').hidden=!needsPacingWhisper;
 const names=appState.components?.qwen_models;
 const needsQwen=a==='semantic'&&(!Array.isArray(names)||!names.some(n=>n===$('#productionQwen').value||n===$('#productionQwen').value+':latest'));
 $('#productionInstall').hidden=!($('#productionCensor').checked&&!appState.dependencies?.faster_whisper)&&!needsWhisper&&!needsPacingWhisper&&!needsQwen&&!(p.output!=='long'&&$('#productionSubtitles').checked&&!appState.dependencies?.faster_whisper&&!localText);
 $('#productionStart').disabled=p.busy;$('#productionPlayLink').disabled=p.busy;
 const splitControl=$('#productionSplitScreen'),splitOn=p.output!=='long'&&splitControl.checked;
 splitControl.disabled=p.output==='long'||p.busy;
 const cameraSelect=$('#productionWebcam');
 if(splitOn&&cameraSelect.value==='off')cameraSelect.value='auto';
 cameraSelect.querySelector('option[value="off"]').disabled=splitOn;
 $('#productionSplitScreenHint').hidden=!splitOn;
 const camOn=p.output!=='long'&&cameraSelect.value!=='off';
 const custom=productionCameraCrop();
 $('#productionVisionInstall').hidden=!camOn||!!appState.dependencies?.opencv||!!custom;
 $('#productionWebcamActions').hidden=!camOn;
 $('#productionWebcamReset').hidden=!custom;
 $('#productionWebcamSize').disabled=!camOn||splitOn;
 $('#productionWebcamSizeField').classList.toggle('production-setting-inactive',splitOn);
 $('#productionWebcamTrim').disabled=!camOn||splitOn;
 $('#productionWebcamTrimRow').classList.toggle('production-setting-inactive',splitOn);
 $('#productionWebcamTrimHelp').textContent=splitOn?'Недоступно в Split Screen: устойчивые пустые полосы внутри исходной области проверяются автоматически.':'Проверяются реальные кадры выбранного клипа. Рамка никогда не расширяется. Отключи для строго ручного выделения без подрезки.';
 $('#productionWebcamPreview').textContent=splitOn?'Уточнить исходную область вебки':'Проверить и поправить рамку';

 $('#productionExtra').hidden=p.output==='long';
 $('#productionWebcamTrimRow').hidden=!camOn;
 $('#productionShortPacing').disabled=p.output==='long';
 $('#productionWebcamSizeHelp').textContent=splitOn?'Split Screen: 100% ширины, ⅓ высоты.':camOn?'Ширина до '+Math.round(Number($('#productionWebcamSize').value||78)*Number(res)/100)+' из '+res+' px. Пропорции сохраняются; высота до 28% кадра.':'';
 $('#productionWebcamHint').textContent=camOn?(custom?'Точная рамка закреплена для текущего исходника.':'Авто или поиск в выбранной зоне. При ненайденной рамке видео останется без переноса.'):'';
 $('#productionWebcamPreview').disabled=!appState.dependencies?.opencv||p.busy||productionCameraBusy||!(p.source==='url'?url:s);

 $('#productionStart').textContent=p.busy?'Добавляем в очередь…':{long:'Собрать нарезку →',shorts:'Создать Shorts →',both:'Создать оба формата →'}[p.output];
 $('#productionStatus').classList.toggle('production-error',!!p.error);
 $('#productionStatus').textContent=p.error||'Анализ и экспорт выполняются автоматически.';
}
function productionJobOpts(j){
 try{return JSON.parse(j.options||'{}');}catch{return {};}
}
function productionJobTitle(j){
 const o=productionJobOpts(j);
 if(o.long_mode==='digest')return 'Выжимка стрима · до '+(o.target_minutes||20)+' мин';
 if(o.long_mode==='conversation')return o.source_ids?.length>1?'Разговорный выпуск · '+o.source_ids.length+' записей · '+(o.retain_percent||70)+'%':'Разговорный монтаж · '+(o.retain_percent||70)+'%';
 if(j.kind==='remote_auto'&&o.discovery_only)return 'Поиск моментов';
 const mode=o.production_output||(o.include_long===false?'shorts':o.short_count?'both':'long');
 return mode==='shorts'?`Shorts · до ${o.short_count||5} шт.`:mode==='both'?`Нарезка · ${o.target_minutes||20} мин + Shorts`:`Нарезка · цель ${o.target_minutes||20} мин`;
}
function productionRenderResults(force){
 const all=appState.jobs.filter(j=>['remote_auto','local_auto','batch','compilation'].includes(j.kind)&&!productionJobOpts(j).discovery_only);
 const active=all.filter(j=>['running','queued'].includes(j.status));
 $('#productionAllCount').textContent=all.length;
 $('#productionActiveCount').textContent=active.length;
 $('#productionDoneCount').textContent=all.filter(j=>j.status==='completed').length;
 productionPressed('[data-production-filter]',productionUI.filter,'productionFilter');
 const jobs=(productionUI.filter==='active'?active:productionUI.filter==='completed'?all.filter(j=>j.status==='completed'):all);
 const sig=JSON.stringify([productionUI.filter,jobs,appState.exports,appState.sources.map(s=>[s.id,s.name]),Array.from(productionSaveSelected),appState.saved_export_ids||[],productionSaving]);
 if(!force&&productionUI.signature===sig)return;
 productionUI.signature=sig;
 // Keep expanded export lists on polling so the user doesn't lose their place.
 const expanded=new Set($$('#productionResults details[open]').map(d=>d.dataset.job));
 const host=$('#productionResults');
 if(!jobs.length){
  host.innerHTML=`<div class="production-empty"><span class="production-empty-icon">▷</span><b>${productionUI.filter==='all'?'Здесь будут готовые видео':productionUI.filter==='active'?'Нет активных задач':'Пока нет готовых видео'}</b><p>${productionUI.filter==='all'?'Вставь ссылку, выбери формат и запусти нарезку. Ход обработки и готовые MP4 появятся в этом списке.':'Можно запустить новую нарезку или посмотреть все задачи.'}</p></div>`;
  return;
 }
 host.innerHTML=jobs.slice(0,30).map(j=>{
  const source=sourceMap(j.source_id),isActive=['queued','running'].includes(j.status),progress=Math.min(100,Math.max(0,Number(j.progress)||0));
  const list=(appState.exports||[]).filter(e=>e.job_id===j.id);
  const unique=[...new Map(list.map(e=>[e.path,e])).values()];
  const existingResult=/\.(mp4|mkv|mov|webm|m4v)$/i.test(j.output_path||'');
  const stats=j.production_result||{};
  const times=stats.phase_seconds||{};const reused=stats.analysis_cache;
  const phaseLabel=[['analysis','Анализ'],['analysis_and_selection','Анализ и отбор'],['render','Монтаж'],['censor','Цензура'],['fast_stream_scan','Анализ потока'],['legacy_chunk_scan','Анализ частей'],['ranking_and_llm','Отбор / AI'],['digest_selection','Выжимка / AI'],['selection_and_export','Отбор и экспорт'],['hq_download_and_render','Загрузка и монтаж'],['prefetch_wait_s','Ожидание предзагрузки'],['verification','Проверка']].filter(([key])=>Number.isFinite(times[key])).map(([key,label])=>label+': '+dur(times[key])).join(' · ');
  // A new run's verified manifest is authoritative, even if library history
  // still contains older exported files from previous attempts.
  const production=!!productionJobOpts(j).production;
  const files=stats.schema===2&&Array.isArray(stats.files)?stats.files:
    production&&j.status!=='completed'?[]:
    unique.length?unique:(existingResult&&j.status==='completed'?[{job_id:j.id,title:'Видео',kind:'long',path:j.output_path}]:[]);
  const long=files.filter(e=>e.kind==='long'), shorts=files.filter(e=>e.kind==='short');
  const status=({completed:'Готово',running:'В работе',queued:'Ожидает',failed:'Ошибка',interrupted:'Прервано',cancelled:'Отменено'})[j.status]||j.status;
  const target=productionJobOpts(j),collapsed=productionCollapsed.has(j.id);
  const selection=j.production_selection;
  const stage=j.status==='queued'?-1:j.status==='completed'?3:selection?2:progress>=70?1:0;
  const steps=['Анализ','Отбор','Экспорт','Готово'].map((name,i)=>`<span class="${i===stage?'current':i<stage?'done':''}">${i<stage?'✓ ':''}${name}</span>`).join('');
  const meta=stats.long_duration?(`Длинное видео: ${dur(stats.long_duration)}`+ (shorts.length?` · ${shorts.length} Shorts`:'')):[long.length?`${long.length} длинное`:'',shorts.length?`${shorts.length} Shorts`:''].filter(Boolean).join(' · ');
  const shortage=(j.status==='completed'&&((target.include_long!==false&&(!long.length||stats.long_duration&&stats.long_duration+5<(target.target_minutes||20)*60*.9))||(target.short_count>shorts.length)))?'Найдено меньше подходящих эпизодов, чем запрошено.':'';
  const items=files.map(e=>{
   const ref=e.id?'e:'+e.id:'j:'+j.id;
   const path=e.id?'/api/exports/'+e.id+'/video':'/api/jobs/'+j.id+'/video';
   const fileStats=stats.files?.find(f=>f.id===e.id);const sec=fileStats?.duration;const pacing=fileStats?.short_pacing;const paceNote=pacing?.status==='applied'?' · −'+dur(pacing.removed_seconds)+' пауз':pacing?' · без уплотнения':'';
   const perf=fileStats?.performance;
   const perfDetail=perf?'Исходник: '+dur(perf.source_s)+' · звук: '+dur(perf.audio_extract_s)+' · Whisper: '+dur(perf.asr_s)+' · монтаж и проверка: '+dur(perf.render_s)+' · эффекты: '+dur(perf.decorate_s):'';
   const filename=(e.path||'').split(/[\\/]/).pop();
   return `<div class="production-file">${e.kind==='short'&&e.id?`<input type="checkbox" class="production-save-short" data-save-short="${escapeHtml(e.id)}" aria-label="Выбрать Shorts для сохранения" title="Выбрать для постоянной медиатеки" ${productionSaveSelected.has(e.id)?'checked':''} ${(appState.saved_export_ids||[]).includes(e.id)||productionSaving?'disabled':''}>`:''}<span class="production-file-format ${e.kind==='short'?'vertical':''}"></span><div class="production-file-info"><b title="${escapeHtml(e.path)}">${escapeHtml(e.kind==='short'?(e.title||filename):e.kind==='long'?'Длинная нарезка':e.title)}</b><small title="${escapeHtml(perfDetail)}">${e.kind==='short'?'9:16':'MP4'}${(appState.saved_export_ids||[]).includes(e.id)?' · Сохранён':''}${sec?' · '+dur(sec):''}${fileStats?.width?' · '+fileStats.width+'×'+fileStats.height:''}${fileStats?.subtitles?' · SRT':''}${paceNote}${perf?' · обработка '+dur(perf.wall_s):''}</small></div><button type="button" class="production-play" data-play-url="${escapeHtml(path)}" title="Смотреть MP4" aria-label="Смотреть MP4">▶</button><button type="button" class="small-button" data-review="${escapeHtml(ref)}" title="Открыть готовый файл в редакторе">Монтаж</button></div>`;
  }).join('');
  return `<article class="production-job" data-production-job="${j.id}"><button type="button" class="production-job-head production-collapse" data-production-collapse="${j.id}" aria-controls="production-body-${j.id}" aria-expanded="${!collapsed}" title="${collapsed?'Развернуть работу':'Свернуть работу'}"><span class="production-job-icon">${target.include_long===false?'▯':'▭'}</span><span class="production-job-heading"><b>${escapeHtml(productionJobTitle(j))}</b><small title="${escapeHtml(source?.name)}">${escapeHtml(source?.name||'Исходник удалён')}</small></span><span class="production-collapse-arrow" aria-hidden="true">${collapsed?'▸':'▾'}</span><span class="production-badge ${escapeHtml(j.status)}">${escapeHtml(status)}</span></button><div class="production-job-body" id="production-body-${j.id}" ${collapsed?'hidden':''}>
  ${j.status==='completed'&&/Qwen/.test(j.message||'')?`<p class="input-hint">${escapeHtml(j.message)}</p>`:''}
  ${isActive?`<div class="production-stages">${steps}</div><div class="production-progress"><span style="width:${progress}%"></span></div><div class="production-progress-row"><small>${escapeHtml(j.message||'В очереди')}</small><b>${progress}%</b></div>`:''}
  ${selection?`<div class="production-selection"><span>${selection.candidate_count} эпизодов найдено</span><span>${selection.long_seconds?dur(selection.long_seconds)+' в нарезку':''}${selection.long_seconds&&selection.short_count?' · ':''}${selection.short_count?selection.short_count+' Shorts':''}</span></div>`:''}
  ${stats.webcam_missing_parts>0?'<p class="production-note">Вебка: не подтверждены границы в '+Number(stats.webcam_missing_parts)+' из '+Number(stats.webcam_total_parts)+' частей. Уточни рамку в предпросмотре.</p>':''}
  ${Number.isFinite(times.total)?`<p class="production-note" title="${escapeHtml(phaseLabel)}">Время работы: ${dur(times.total)}${phaseLabel?' · '+escapeHtml(phaseLabel):''}</p>`:''}
  ${reused?.hits?`<p class="production-note">Кеш анализа: ${Number(reused.hits)} повторно использованных результатов · Qwen: ${Number(reused.stages?.qwen_judgement||0)} · таймкоды слов: ${Number(reused.stages?.selected_word_timing||0)}</p>`:''}
  ${stats.encoders?.length?`<p class="production-note" title="${escapeHtml(stats.encoder_fallback||'')}">Кодирование: ${escapeHtml(stats.encoders.map(x=>({h264_nvenc:'NVIDIA NVENC',h264_amf:'AMD AMF',h264_qsv:'Intel Quick Sync',libx264:'CPU'})[x]||x).join(' + '))}</p>`:''}
  ${j.error?`<div class="production-job-error">${escapeHtml(j.error)}</div>`:''}
  ${files.length?`<details class="production-files" data-job="${j.id}" ${expanded.has(j.id)||files.length<=3||j.id===jobs[0].id?'open':''}><summary>${escapeHtml(meta||files.length+' MP4')}</summary>${items}</details>`:''}
  ${shortage?`<p class="production-note">${escapeHtml(shortage)}</p>`:''}
  <div class="production-job-actions">${shorts.some(e=>e.id)?`<button type="button" class="small-button" data-save-short-job="${j.id}" ${productionSaving||!shorts.some(e=>productionSaveSelected.has(e.id))?'disabled':''}>Сохранить выбранные (${shorts.filter(e=>productionSaveSelected.has(e.id)).length})</button>`:''}${selection?`<button type="button" class="small-button" data-production-plan="${j.id}">План</button>`:''}${j.status==='completed'&&files.length?`<button type="button" class="small-button" data-production-folder="${j.id}">Файлы</button>`:''}${isActive?`<button type="button" class="small-button" data-cancel="${j.id}">Отменить</button>`:['failed','cancelled','interrupted'].includes(j.status)?`<button type="button" class="small-button primary" data-retry="${j.id}">Повторить</button>`:''}${!isActive&&j.source_id?`<button type="button" class="text-button" data-open-results="${j.source_id}">Моменты</button><button type="button" class="text-button" data-production-reuse="${j.id}">Новая версия</button>`:''}${!isActive?`<button type="button" class="text-button production-delete" data-production-delete="${j.id}" ${productionDeleting.has(j.id)?'disabled':''} title="Удалить работу и созданные ею файлы">Удалить</button>`:''}<time>${escapeHtml((j.created_at||'').slice(0,16))}</time></div></div></article>`;
 }).join('');
}
function renderProduction(force=false){
 const options=appState.sources.filter(s=>s.kind==='vod'||s.local_path&&s.status==='ready'&&!['editor_audio','editor_image'].includes(s.kind));
 const sig=JSON.stringify(options.map(s=>[s.id,s.name,s.duration]));
 const select=$('#productionLibrary'),id=select.value;
 if(force||sig!==productionUI.sourcesSignature){
   productionUI.sourcesSignature=sig;
   select.innerHTML='<option value="">Выбрать видео…</option>'+options.map(s=>`<option value="${s.id}">${escapeHtml(s.name)}${s.duration?' · '+dur(s.duration):''}</option>`).join('');
   if(options.some(s=>s.id===id))select.value=id;
 }
 updateProductionForm();
 if(stateUI.page==='create')productionRenderResults(force);

}
for(const b of $$('[data-production-source]')) b.addEventListener('click',()=>{productionUI.source=b.dataset.productionSource;productionUI.error='';updateProductionForm();});
for(const b of $$('[data-production-output]')) b.addEventListener('click',()=>{productionUI.output=b.dataset.productionOutput;productionUI.error='';updateProductionForm();});
for(const b of $$('[data-production-minutes]')) b.addEventListener('click',()=>{$('#productionMinutes').value=b.dataset.productionMinutes;updateProductionForm();});
for(const b of $$('[data-production-filter]')) b.addEventListener('click',()=>{productionUI.filter=b.dataset.productionFilter;productionRenderResults(true);});
$('#productionForm').addEventListener('input',()=>{productionUI.error='';updateProductionForm();});
$('#productionOpen').addEventListener('click',openVideoCommand);
$('#productionFolderPick').addEventListener('click',async()=>{
 if(window.clipperNative?.openFolder){try{await window.clipperNative.openFolder();}catch(e){toast(String(e),true);}}
 else $('#productionFolder').focus();
});
$('#productionForm').addEventListener('submit',async event=>{
 event.preventDefault();
 if(productionUI.busy)return;
 const value=id=>$('#'+id).value,num=id=>Number(value(id));
 const source=productionUI.source==='folder'?{folder_path:value('productionFolder').trim()}:productionUI.source==='url'?{url:value('productionUrl').trim()}:{source_id:value('productionLibrary')};
 productionUI.error='';
 productionUI.busy=true;
 updateProductionForm();
 try{
  if(productionUI.output!=='long'&&num('productionShortMin')>num('productionShortMax'))throw Error('Минимальная длина Shorts больше максимальной.');
  const start=productionUI.source==='folder'?null:parseProductionTime(value('productionRangeStart')),end=productionUI.source==='folder'?null:parseProductionTime(value('productionRangeEnd'));
  if(end!==null&&end-(start??0)<3)throw Error('Отрезок анализа должен длиться не менее 3 секунд.');
  const payload={...source,range_start_seconds:start,range_end_seconds:end,output:productionUI.output,long_mode:productionUI.output==='long'?value('productionLongMode'):'highlights',retain_percent:num('productionRetain'),conversation_focus:value('productionConversationFocus'),target_minutes:num('productionMinutes'),short_count:num('productionCount'),
   short_min_seconds:num('productionShortMin'),short_max_seconds:num('productionShortMax'),short_framing:value('productionFraming'),long_framing:value('productionLongFraming'),mirror:$('#productionMirror').checked,gray_tint:$('#productionGray').checked?num('productionGrayStrength'):0,gray_strength:num('productionGrayStrength')||2,
   genre:value('productionGenre'),analysis:value('productionAnalysis'),whisper_model:value('productionWhisper'),ollama_model:value('productionQwen'),
   quality:value('productionQuality'),encoder:value('productionEncoder'),short_subtitles:productionUI.output!=='long'&&$('#productionSubtitles').checked,short_pacing:productionUI.output!=='long'&&$('#productionShortPacing').checked,caption_censor:$('#productionCaptionCensor').checked,caption_design:CaptionStudio.normalize(productionUI.captionDesign),censor_profanity:$('#productionCensor').checked,min_score:num('productionScore'),resolution:num('productionResolution'),editorial_brief:value('productionAnalysis')==='semantic'?value('productionBrief'):'',refresh_analysis:$('#productionRefresh').checked,combine_shorts:$('#productionCombine').checked,webcam_mode:productionUI.output==='long'?'off':value('productionWebcam'),webcam_size:num('productionWebcamSize'),webcam_layout_revision:4,webcam_split_screen:productionUI.output!=='long'&&$('#productionSplitScreen').checked,webcam_trim_borders:$('#productionWebcamTrim').checked,webcam_crop:productionUI.output!=='long'?productionCameraCrop():null};
  const r=await api('/api/production/start',payload);
  const {url,source_id,folder_path,range_start_seconds,range_end_seconds,webcam_crop,...prefs}=payload;api('/api/production/preferences',{preferences:prefs}).catch(()=>{});
  productionUI.filter='all';
  await refresh();
  toast('Нарезка поставлена в очередь. Не нужно открывать монтаж.');
  productionRenderResults(true);
 }catch(e){productionUI.error=e.message;toast(e.message,true);}
 finally{productionUI.busy=false;updateProductionForm();}
});
document.addEventListener('click',e=>{
 const reuse=e.target.closest('[data-production-reuse]');
 if(reuse){
  const j=appState.jobs.find(j=>j.id===reuse.dataset.productionReuse);
  if(!j||!sourceMap(j.source_id))return;
  const o=productionJobOpts(j);
  selectProductionSource(j.source_id);
  productionUI.output=o.production_output||'long';
  $('#productionLongMode').value=o.long_mode||'highlights';$('#productionRetain').value=o.retain_percent||70;$('#productionConversationFocus').value=o.conversation_focus||'talk';
  if(o.source_ids?.length>1&&sourceMap(j.source_id)?.local_path){productionUI.source='folder';$('#productionFolder').value=sourceMap(j.source_id).local_path.replace(/[\\/][^\\/]+$/,'');}
  if(o.target_minutes)$('#productionMinutes').value=o.target_minutes;
  if(o.short_count)$('#productionCount').value=o.short_count;
  if(o.short_min_seconds)$('#productionShortMin').value=o.short_min_seconds;
  if(o.short_max_seconds)$('#productionShortMax').value=o.short_max_seconds;
  if(o.genre)$('#productionGenre').value=o.genre;
  if(o.backend)$('#productionAnalysis').value=o.requested_analysis|| (o.review_ollama?'semantic':['speech','multimodal'].includes(o.backend)?'speech':o.backend==='audio'?'fast':'balanced');
  if(o.whisper_model)$('#productionWhisper').value=o.whisper_model;
  if(o.ollama_model)$('#productionQwen').value=o.ollama_model;
  if(o.quality)$('#productionQuality').value=o.quality;
  $('#productionEncoder').value=o.encoder||'auto';$('#productionSubtitles').checked=!!o.short_subtitles;$('#productionCaptionCensor').checked=o.caption_censor!==false;productionUI.captionDesign=CaptionStudio.normalize(o.caption_design);$('#productionCensor').checked=!!o.censor_profanity;
  if(o.short_framing)$('#productionFraming').value=o.short_framing;
  $('#productionLongFraming').value=o.long_framing||o.framing||'contain';$('#productionMirror').checked=!!o.mirror;$('#productionGray').checked=Number(o.gray_tint)>0;$('#productionGrayStrength').value=String(o.gray_tint||o.gray_strength||2);
  if(o.min_score!=null)$('#productionScore').value=o.min_score;
  $('#productionResolution').value=String(o.resolution||720);$('#productionCombine').checked=o.combine_shorts!==false;$('#productionWebcam').value=o.webcam_mode||'off';$('#productionWebcamSize').value=(!o.webcam_layout_revision&&(!o.webcam_size||o.webcam_size===.28)?78:Math.round((o.webcam_size||.78)*100));$('#productionBrief').value=o.editorial_brief||'';$('#productionRefresh').checked=false;
  $('#productionWebcamTrim').checked=o.webcam_trim_borders!==false;$('#productionSplitScreen').checked=o.webcam_split_screen===true;$('#productionShortPacing').checked=o.short_pacing===true;
  if(o.webcam_crop&&productionCameraKey())productionCameraSaved={key:productionCameraKey(),crop:o.webcam_crop};
  $('#productionRangeStart').value=o.range_start_seconds??'';$('#productionRangeEnd').value=o.range_end_seconds??'';
  $('#productionRange').open=o.range_start_seconds!=null||o.range_end_seconds!=null;
  updateProductionForm();switchPage('create');
 }
 const shortcut=e.target.closest('[data-inspector-shortcut]');
 if(shortcut)switchInspectorTab($('[data-inspector-tab="'+shortcut.dataset.inspectorShortcut+'"]'));
});
renderProduction(true);

async function showProductionPlan(id){
 const j=appState.jobs.find(x=>x.id===id),dialog=$('#productionPlanDialog');
 if(!j)return;
 try{
  const r=await api('/api/production/jobs/'+id+'/selection',null,'GET'),v=r.selection;
  const source=sourceMap(v.source_id);
  $('#productionPlanContext').textContent=(source?.name||'Источник')+' · '+dur(v.source_duration)+' · '+v.candidate_count+' кандидатов'+(v.plan_metrics?.retained_percent!=null?' · сохранено '+v.plan_metrics.retained_percent+'%':'');
  const fmt=(title,rows)=>rows.length?`<section><h3>${title} <span>${rows.length}</span></h3>${rows.map((c,i)=>`<div class="production-plan-row"><span class="production-plan-number">${i+1}</span><div><b>${escapeHtml(c.title||'Эпизод')}</b><small>${escapeHtml(c.reason||'') || 'Оценка сигналов'} · ${Math.round(c.score||0)}</small></div><span class="production-plan-times"> ${c.parts?.length?c.parts.length+' частей · '+dur(c.seconds):timecode(c.start)+' – '+timecode(c.end)}</span></div>${c.parts?.length?'<div class="production-plan-parts">'+c.parts.map(p=>'<span>'+escapeHtml(timecode(p.start))+' – '+escapeHtml(timecode(p.end))+'</span>').join('')+'</div>':''}`).join('')}</section>`:'';
  const m=v.plan_metrics||{},labels={dialogue:'Диалог',monologue:'Монолог',game_call:'Игровые коллы',reaction:'Реакции',mixed:'Разговор и игра',technical:'Технические паузы',advert:'Реклама',filler:'Пустая речь',unknown:'Неопределённое'};
  const qs=m.short_selection;const filterSummary=qs?'<section><h3>Отбор Shorts</h3><p class="input-hint">Кандидатов: '+Number(qs.candidates)+' · выше порога '+Number(qs.threshold)+': '+Number(qs.above_threshold)+' · без исключённых: '+Number(qs.eligible)+' · до проверки склеек: '+Number(qs.initial)+' · отклонено склеек: '+Number(qs.rejected_groups)+' · заменено: '+Number(qs.replaced)+'</p></section>':'';
  const breakdown=m.category_seconds?'<section><h3>Состав разговорного монтажа</h3><p class="input-hint">Qwen: '+Number(m.classified_model_count||0)+' блоков · речевые признаки: '+Number(m.heuristic_count||0)+' блоков. Время сохранённое / обнаруженное.</p>'+Object.entries(m.category_seconds).map(([k,sec])=>'<div class="production-plan-row"><div><b>'+escapeHtml(labels[k]||k)+'</b></div><span>'+dur(m.selected_category_seconds?.[k]||0)+' / '+dur(sec)+'</span></div>').join('')+'</section>':'';
  const digestSummary=m.coverage_windows!=null?`<section><h3>Охват всей записи</h3><p class="input-hint">Главы с подходящими эпизодами: ${Number(m.represented_windows||0)}/${Number(m.eligible_windows||0)} · всего временных окон: ${Number(m.coverage_windows||0)}.</p><p class="input-hint">Речь: ${dur(m.speech_selected_seconds)} · игровые сигналы без речи: ${dur(m.action_selected_seconds)} · Qwen: ${Number(m.reviewed_chapters||0)} глав · кадров: ${Number(m.visual_samples||0)}</p><p class="input-hint">Пропущено на входе распознавания по VAD: ${dur(m.asr?.asr_skipped_seconds)} · пакетных блоков: ${Number(m.asr?.batch_blocks||0)}. Учитываются только измеренные данные.</p></section>`:'';
  $('#productionPlanBody').innerHTML=filterSummary+breakdown+digestSummary+fmt('Длинная нарезка · '+dur(v.long_seconds),v.long)+fmt(productionJobOpts(j).short_pacing?'Shorts · до уплотнения':'Shorts',v.shorts)+(v.warnings?.length?`<div class="production-plan-note">${v.warnings.map(x=>'<p>'+escapeHtml(x)+'</p>').join('')}</div>`:'');
  dialog.showModal();
 }catch(e){toast(e.message,true);}
}
$('#productionPlanClose').addEventListener('click',()=>$('#productionPlanDialog').close());
document.addEventListener('click',e=>{
 const plan=e.target.closest('[data-production-plan]');if(plan)showProductionPlan(plan.dataset.productionPlan);
 const folder=e.target.closest('[data-production-folder]');if(folder)doAction('/api/open-dir',{kind:'job',job_id:folder.dataset.productionFolder});
});

api('/api/production/preferences',null,'GET').then(r=>{
 const o=r.preferences||{};
 if(['long','shorts','both'].includes(o.output))productionUI.output=o.output;
 const fields={long_mode:'productionLongMode',retain_percent:'productionRetain',conversation_focus:'productionConversationFocus',target_minutes:'productionMinutes',short_count:'productionCount',short_min_seconds:'productionShortMin',short_max_seconds:'productionShortMax',short_framing:'productionFraming',long_framing:'productionLongFraming',genre:'productionGenre',analysis:'productionAnalysis',whisper_model:'productionWhisper',ollama_model:'productionQwen',quality:'productionQuality',encoder:'productionEncoder',min_score:'productionScore',resolution:'productionResolution',editorial_brief:'productionBrief',webcam_mode:'productionWebcam',webcam_size:'productionWebcamSize'};
 for(const [k,id] of Object.entries(fields))if(o[k]!==undefined){const el=$('#'+id),v=String(o[k]);if(el.tagName!=='SELECT'||[...el.options].some(x=>x.value===v))el.value=v;}
 if(!o.webcam_layout_revision&&(!o.webcam_size||Number(o.webcam_size)===28))$('#productionWebcamSize').value=78;
 $('#productionWebcamTrim').checked=o.webcam_trim_borders!==false;$('#productionSplitScreen').checked=o.webcam_split_screen===true;$('#productionShortPacing').checked=o.short_pacing===true;
 $('#productionMirror').checked=!!o.mirror;$('#productionGray').checked=Number(o.gray_tint)>0;$('#productionGrayStrength').value=String(o.gray_tint||o.gray_strength||2);
 $('#productionCombine').checked=o.combine_shorts!==false;$('#productionSubtitles').checked=!!o.short_subtitles;$('#productionCaptionCensor').checked=o.caption_censor!==false;productionUI.captionDesign=CaptionStudio.normalize(o.caption_design);$('#productionCensor').checked=!!o.censor_profanity;$('#productionRefresh').checked=false;
 const available=appState.components?.qwen_models||[];const ready=available.filter(x=>/^qwen[a-z0-9_.:-]*$/i.test(x));for(const name of ready){const field=$('#productionQwen');if(![...field.options].some(o=>o.value===name)){const o=document.createElement('option');o.value=name;o.textContent=name+' · установлена';field.append(o);}}if(ready.length&&!ready.includes($('#productionQwen').value))$('#productionQwen').value=ready[0];
 const whispers=appState.components?.whisper_models||[];if(whispers.length&&!whispers.includes($('#productionWhisper').value))$('#productionWhisper').value=whispers.find(x=>['tiny','base','small','medium'].includes(x))||'base';
 updateProductionForm();
}).catch(()=>{});

function productionCameraKey(){
 if(productionUI.source==='url'){const m=$('#productionUrl').value.trim().match(/twitch\.tv\/videos\/(\d+)/i);return m?'vod:'+m[1]:'';}
 const s=sourceMap($('#productionLibrary').value);
 if(s?.kind==='vod'&&!s.local_path){const m=String(s.original||'').match(/twitch\.tv\/videos\/(\d+)/i);if(m)return 'vod:'+m[1];}
 return productionUI.source==='library'&&s?'source:'+s.id:'';
}
function productionCameraCrop(){
 const key=productionCameraKey();
 return key&&productionCameraSaved?.key===key&&$('#productionWebcam').value!=='off'?productionCameraSaved.crop:null;
}
function productionCameraDrawCrop(c){
 const img=$('#productionCameraImage'),canvas=$('#productionCameraCropPreview'),panel=$('#productionCameraCropCheck');
 if(!c||!img.complete||!img.naturalWidth||!img.naturalHeight||$('#productionCameraImageWrap').hidden){panel.hidden=true;return;}
 const iw=img.naturalWidth,ih=img.naturalHeight;
 const sw=c.w*iw,sh=c.h*ih,factor=Math.min(320/sw,164/sh,1);
 canvas.width=Math.max(1,Math.round(sw*factor));canvas.height=Math.max(1,Math.round(sh*factor));
 canvas.getContext('2d').drawImage(img,iw*c.x,ih*c.y,sw,sh,0,0,canvas.width,canvas.height);
 $('#productionCameraCropInfo').textContent='Пропорции '+(sw/sh).toFixed(2)+':1 · '+(c.w*100).toFixed(1)+'% × '+(c.h*100).toFixed(1)+'% исходного кадра.';
 panel.hidden=false;
}
function productionCameraUpdate(c,fields=true){
 productionCameraDraft=c;
 const rect=$('#productionCameraRect'),img=$('#productionCameraImage'),wrap=$('#productionCameraImageWrap');
 const valid=c&&[c.x,c.y,c.w,c.h].every(Number.isFinite)&&c.x>=0&&c.y>=0&&c.w>=.02&&c.h>=.02&&c.x+c.w<=1.000001&&c.y+c.h<=1.000001;
 rect.hidden=!valid;
 $('#productionCameraApply').disabled=!valid||productionCameraBusy||wrap.hidden||!img.complete||!img.naturalWidth;
 if(valid){
   const frame=img.getBoundingClientRect(),box=wrap.getBoundingClientRect();
   Object.assign(rect.style,{left:(frame.left-box.left+c.x*frame.width)+'px',top:(frame.top-box.top+c.y*frame.height)+'px',width:c.w*frame.width+'px',height:c.h*frame.height+'px'});
   if(fields)for(const [k,id] of Object.entries({x:'X',y:'Y',w:'W',h:'H'}))$('#productionCamera'+id).value=(c[k]*100).toFixed(2);
 }
 productionCameraDrawCrop(valid?c:null);
}
$('#productionCameraImage').addEventListener('load',()=>productionCameraUpdate(productionCameraDraft,false));
window.addEventListener('resize',()=>{if($('#productionCameraDialog').open)productionCameraUpdate(productionCameraDraft,false);});
async function productionCameraScan(){
 if(productionCameraBusy)return;
 const dialog=$('#productionCameraDialog'),status=$('#productionCameraStatus'),button=$('#productionCameraScan');
 const key=productionCameraTarget;
 if(!key||key!==productionCameraKey())return;
 productionCameraBusy=true;button.disabled=true;$('#productionCameraApply').disabled=true;
 $('#productionCameraImageWrap').hidden=true;$('#productionCameraCoords').hidden=true;for(const id of ['X','Y','W','H'])$('#productionCamera'+id).value='';productionCameraUpdate(null);
 try{
   const source=productionUI.source==='url'?{url:$('#productionUrl').value.trim()}:{source_id:$('#productionLibrary').value};
   const response=await api('/api/production/webcam-preview',{...source,start_seconds:parseProductionTime($('#productionCameraTime').value)||0,webcam_hint:$('#productionWebcam').value==='off'?'auto':$('#productionWebcam').value});
   productionCameraJob=response.id;if(!dialog.open||productionCameraTarget!==key){api('/api/jobs/cancel',{job_id:response.id}).catch(()=>{});return;}status.textContent='Предпросмотр поставлен в очередь.';
   while(dialog.open&&productionCameraTarget===key&&productionCameraJob===response.id){
     const jobs=await api('/api/jobs/status',null,'GET');
     const j=(jobs.jobs||[]).find(x=>x.id===response.id);
     if(!j)throw Error('Задача предпросмотра не найдена.');
     status.textContent=(j.message||'Поиск вебки')+' · '+(j.progress||0)+'%';
     if(j.status==='completed'){
       const r=(await api('/api/jobs/'+response.id+'/smart-reframe',null,'GET')).result;
       if(!dialog.open||productionCameraTarget!==key)break;
       if(!r.preview_image)throw Error('Не удалось получить кадр для предпросмотра.');
       $('#productionCameraImage').src='data:image/jpeg;base64,'+r.preview_image;
       $('#productionCameraImageWrap').hidden=false;$('#productionCameraCoords').hidden=false;
       const c=r.suggested_webcam_crop;
       productionCameraBusy=false;
       const pinned=productionCameraCrop();
       productionCameraUpdate(pinned||(c?{x:c.x,y:c.y,w:c.w,h:c.h}:null));
       status.textContent=pinned?'Закреплённая область сохранена. Проверь содержимое выделения на новом кадре.':c?(c.confidence==='ambiguous'?'Есть несколько похожих лиц. Проверь и выдели правильную вебку.':'Найдена рамка. Проверь, что в ней только вебка.'):'Не удалось подтвердить границы. Выдели вебку на кадре мышью.';
       break;
     }
     if(!['queued','running'].includes(j.status))throw Error(j.error||j.message||'Не удалось получить кадр.');
     await new Promise(resolve=>setTimeout(resolve,1100));
   }
 }catch(e){status.textContent=e.message;}
 finally{productionCameraBusy=false;productionCameraJob='';button.disabled=false;productionCameraUpdate(productionCameraDraft);updateProductionForm();}
}
$('#productionWebcamPreview').addEventListener('click',()=>{
 const key=productionCameraKey();if(!key)return toast('Выбери исходник.',true);
 productionCameraTarget=key;$('#productionCameraTime').value=$('#productionRangeStart').value||'00:00:00';
 $('#productionCameraDialog').showModal();productionCameraScan();
});
$('#productionCameraClose').addEventListener('click',()=>$('#productionCameraDialog').close());
$('#productionCameraDialog').addEventListener('close',()=>{productionCameraTarget='';if(productionCameraJob)api('/api/jobs/cancel',{job_id:productionCameraJob}).catch(()=>{});});
$('#productionCameraScan').addEventListener('click',productionCameraScan);
$('#productionCameraApply').addEventListener('click',()=>{
 if(!productionCameraDraft||productionCameraTarget!==productionCameraKey())return;
 productionCameraSaved={key:productionCameraTarget,crop:{...productionCameraDraft}};
 $('#productionCameraDialog').close();updateProductionForm();toast('Точная область вебки закреплена.');
});
$('#productionWebcam').addEventListener('change',()=>{productionCameraSaved=null;updateProductionForm();});
$('#productionWebcamReset').addEventListener('click',()=>{productionCameraSaved=null;updateProductionForm();});
for(const id of ['X','Y','W','H'])$('#productionCamera'+id).addEventListener('input',()=>{
 productionCameraUpdate(Object.fromEntries(['x','y','w','h'].map(k=>[k,Number($('#productionCamera'+k.toUpperCase()).value)/100])),false);
});
(()=>{
 const el=$('#productionCameraImageWrap');let origin=null;
 const point=e=>{const r=$('#productionCameraImage').getBoundingClientRect();return {x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))};};
 el.addEventListener('pointerdown',e=>{if(e.button!==0||!$('#productionCameraImage').complete||!$('#productionCameraImage').naturalWidth)return;origin=point(e);el.setPointerCapture(e.pointerId);e.preventDefault();});
 el.addEventListener('pointermove',e=>{if(!origin)return;const p=point(e);productionCameraUpdate({x:Math.min(p.x,origin.x),y:Math.min(p.y,origin.y),w:Math.abs(p.x-origin.x),h:Math.abs(p.y-origin.y)});});
 el.addEventListener('pointerup',()=>{origin=null;});
 el.addEventListener('pointercancel',()=>{origin=null;});
})();

$('#productionResults').addEventListener('click',async e=>{
 const toggle=e.target.closest('[data-production-collapse]');
 if(toggle){
   const id=toggle.dataset.productionCollapse,body=document.getElementById('production-body-'+id);
   const collapsed=!productionCollapsed.has(id);
   if(collapsed)productionCollapsed.add(id);else productionCollapsed.delete(id);
   if(body)body.hidden=collapsed;
   toggle.setAttribute('aria-expanded',String(!collapsed));toggle.title=collapsed?'Развернуть работу':'Свернуть работу';
   const arrow=toggle.querySelector('.production-collapse-arrow');if(arrow)arrow.textContent=collapsed?'▸':'▾';
   try{localStorage.setItem('clipper.production.collapsed',JSON.stringify([...productionCollapsed].slice(-250)));}catch(err){}
   return;
 }
 const remove=e.target.closest('[data-production-delete]');if(!remove)return;
 const id=remove.dataset.productionDelete,j=appState.jobs.find(x=>x.id===id);
 if(!j||productionDeleting.has(id))return;
 if(!confirm('Удалить эту работу и все созданные ею видео, субтитры и монтажные копии? Исходная запись и другие работы останутся. Удаление файлов необратимо.'))return;
 productionDeleting.add(id);remove.disabled=true;
 try{
   const result=await api('/api/production/jobs/delete',{job_id:id,confirmed:true});
   productionCollapsed.delete(id);try{localStorage.setItem('clipper.production.collapsed',JSON.stringify([...productionCollapsed].slice(-250)));}catch(err){}
   await refresh();productionRenderResults(true);
   if(result.remaining_files?.length)toast('Работа удалена, но часть файлов занята и осталась на диске: '+result.remaining_files.length,true);
   else toast('Работа удалена. Освобождено '+(Number(result.freed_bytes||0)/1048576).toFixed(1)+' МБ.');
 }catch(err){toast(err.message,true);}
 finally{productionDeleting.delete(id);if(remove.isConnected)remove.disabled=false;}
});

$('#productionCaptionDesign').addEventListener('click',()=>CaptionStudio.open(productionUI.captionDesign,d=>{productionUI.captionDesign=d;updateProductionForm();api('/api/caption-studio/production-design',{design:d}).catch(e=>toast(e.message,true));}));

$('#productionResults').addEventListener('change',e=>{
 const box=e.target.closest('[data-save-short]');if(!box)return;
 if(box.checked)productionSaveSelected.add(box.dataset.saveShort);else productionSaveSelected.delete(box.dataset.saveShort);
 productionRenderResults(true);
});
$('#productionResults').addEventListener('click',async e=>{
 const b=e.target.closest('[data-save-short-job]');if(!b||productionSaving)return;
 const ids=[...b.closest('[data-production-job]').querySelectorAll('[data-save-short]:checked')].map(x=>x.dataset.saveShort);
 if(!ids.length)return;productionSaving=true;productionRenderResults(true);
 try{
  const result=await api('/api/library/save-shorts',{export_ids:ids});
  for(const s of result.saved||[]){productionSaveSelected.delete(s.original.slice(6));appState.sources=[s,...appState.sources.filter(x=>x.id!==s.id)];}
  await refresh();toast('Сохранено Shorts: '+result.saved.length+(result.errors.length?' · Ошибки: '+result.errors.map(x=>x.error).join('; '):''),!!result.errors.length);
 }catch(err){toast(err.message,true);}finally{productionSaving=false;productionRenderResults(true);}
});
