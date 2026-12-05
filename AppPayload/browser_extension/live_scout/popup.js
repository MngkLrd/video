'use strict';
const $ = id => document.getElementById(id);
let cfg = null, activeTab = null, state = null, captureTabId = null, localState = {};
function isTwitchUrl(value) {
  try { const u = new URL(value); return u.protocol === 'https:' && (u.hostname === 'twitch.tv' || u.hostname.endsWith('.twitch.tv')); }
  catch (_) { return false; }
}
async function config() {
  if (cfg) return cfg;
  const r = await fetch(chrome.runtime.getURL('runtime-config.json'));
  if (!r.ok) throw new Error('Не найдена конфигурация расширения. Перезапусти Chromium из Clipper.');
  cfg = await r.json();
  return cfg;
}
async function appFetch(path, options = {}) {
  const c = await config();
  const headers = {...(options.headers || {}), 'X-Clipper-Token': c.token};
  if (options.body) { headers['Content-Type'] = 'application/json'; options = {...options, body: JSON.stringify(options.body)}; }
  const r = await fetch(c.serverUrl + path, {...options, headers});
  const data = await r.json();
  if (!r.ok || !data.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}
function message(text, kind = '') {
  $('message').textContent = text || '';
  $('message').className = kind;
}
async function refresh() {
  try {
    const [tabs, serverState, local] = await Promise.all([
      chrome.tabs.query({active: true, lastFocusedWindow: true}),
      appFetch('/api/live-scout/extension-state'),
      chrome.storage.local.get(['captureTabId', 'captureTabTitle', 'chatRegionSet', 'audioAvailable', 'audioWarning'])
    ]);
    activeTab = tabs[0] || null;
    state = serverState;
    localState = local;
    captureTabId = local.captureTabId ?? null;
    const session = state.session;
    const capturing = !!state.capture_active;
    $('sessionDot').classList.toggle('on', !!session);
    $('sessionTitle').textContent = session ? 'Сессия Live Scout готова' : 'Нет активной сессии';
    $('sessionMeta').textContent = session
      ? `Профиль: ${session.profile} · ${session.channel ? '@' + session.channel : 'канал не задан'}`
      : 'Сначала запусти Live Scout в основном приложении.';
    $('captureDot').classList.toggle('on', capturing);
    $('captureState').textContent = capturing ? 'Вкладка захватывается' : 'Захват не активен';
    $('captureMeta').textContent = capturing
      ? (local.audioAvailable === false ? (local.audioWarning || 'Аудио недоступно; видеосигнал работает.') : 'Звук и видео захватываются. Можно переключаться на другие вкладки.')
      : 'Остальные вкладки можно использовать независимо.';
    $('start').disabled = !session || capturing || !activeTab || !isTwitchUrl(activeTab.url || '');
    $('enableAudio').disabled = !capturing || local.audioAvailable === true;
    $('selectChat').disabled = !capturing || !activeTab || activeTab.id !== captureTabId;
    $('clearChat').disabled = !capturing || !local.chatRegionSet;
    $('stop').disabled = !capturing;
    if (!session) message('Сначала нажми «Открыть управляемый Chromium и начать» в основном окне Clipper.');
    else if (!activeTab || !isTwitchUrl(activeTab.url || '')) message('Открой Twitch в этом управляемом Chromium. Для выбора любой Twitch-вкладки используй полную панель управления.');
    else if (capturing && activeTab.id !== captureTabId) message('Захват уже работает в другой вкладке. Для управления открой полную панель.');
    else message('');
  } catch (e) {
    $('sessionDot').classList.remove('on');
    $('sessionTitle').textContent = 'Нет связи с Clipper';
    $('sessionMeta').textContent = 'Проверь, что основное приложение запущено.';
    $('start').disabled = true;
    $('enableAudio').disabled = true;
    $('selectChat').disabled = true;
    $('clearChat').disabled = true;
    $('stop').disabled = true;
    message(e.message, 'error');
  }
}
$('openPanel').addEventListener('click', () => {
  chrome.tabs.create({url: chrome.runtime.getURL('control.html')});
});
$('start').addEventListener('click', async () => {
  try {
    if (!activeTab?.id || !isTwitchUrl(activeTab.url || '')) throw new Error('Выбери Twitch-вкладку.');
    $('start').disabled = true; message('Подключаю захват вкладки…');
    const result = await chrome.runtime.sendMessage({type: 'START_CAPTURE', tabId: activeTab.id, tabTitle: activeTab.title || 'Twitch'});
    if (!result?.ok) throw new Error(result?.error || 'Не удалось запустить захват.');
    message('Захват запущен. Можно переключаться на другие вкладки.', 'success');
    await refresh();
  } catch (e) { message(e.message, 'error'); await refresh(); }
});
$('selectChat').addEventListener('click', async () => {
  try {
    if (!activeTab?.id || activeTab.id !== captureTabId) throw new Error('Вернись на захватываемую Twitch-вкладку.');
    await chrome.scripting.executeScript({target: {tabId: captureTabId}, files: ['content.js']});
    message('На Twitch выдели прямоугольник с сообщениями чата.');
  } catch (e) { message('Не удалось включить выделение: ' + e.message, 'error'); }
});
$('enableAudio').addEventListener('click', async () => {
  try {
    const r = await chrome.runtime.sendMessage({type: 'RESUME_AUDIO'});
    if (!r?.ok) throw new Error(r?.error || 'Не удалось включить звук.');
    message(r.audioAvailable ? 'Звук трансляции включён.' : (r.audioWarning || 'Звук пока недоступен.'), r.audioAvailable ? 'success' : 'error');
    await refresh();
  } catch (e) { message(e.message, 'error'); }
});
$('clearChat').addEventListener('click', async () => {
  try {
    const r = await chrome.runtime.sendMessage({type: 'CLEAR_ROI'});
    if (!r?.ok) throw new Error(r?.error || 'Не удалось сбросить область.');
    message('Область чата сброшена.', 'success'); await refresh();
  } catch (e) { message(e.message, 'error'); }
});
$('stop').addEventListener('click', async () => {
  try {
    const r = await chrome.runtime.sendMessage({type: 'STOP_CAPTURE'});
    if (!r?.ok) throw new Error(r?.error || 'Не удалось остановить захват.');
    message('Захват остановлен.', 'success'); await refresh();
  } catch (e) { message(e.message, 'error'); }
});
chrome.storage.onChanged.addListener(() => refresh());
refresh();
