'use strict';
const $ = id => document.getElementById(id);
let cfg = null;
let tabs = [];
let selectedTabId = null;
let captureTabId = null;
let session = null;
let captureActive = false;
let localState = {};
let captureHealth = {};
let refreshing = false;

function isTwitchUrl(value) {
  try {
    const u = new URL(value);
    return u.protocol === 'https:' && (u.hostname === 'twitch.tv' || u.hostname.endsWith('.twitch.tv'));
  } catch (_) { return false; }
}
async function config() {
  if (cfg) return cfg;
  const r = await fetch(chrome.runtime.getURL('runtime-config.json'));
  if (!r.ok) throw new Error('Не найден runtime-config.json. Закрой и заново запусти управляемый Chromium из Clipper.');
  cfg = await r.json();
  if (!cfg.serverUrl || !cfg.token) throw new Error('Конфигурация расширения неполная. Перезапусти управляемый Chromium.');
  $('openApp').href = cfg.serverUrl;
  $('openApp').addEventListener('click', e => {
    e.preventDefault();
    chrome.tabs.create({url: cfg.serverUrl});
  });
  return cfg;
}
async function appFetch(path, options = {}) {
  const c = await config();
  const headers = {...(options.headers || {}), 'X-Clipper-Token': c.token};
  if (options.body) {
    headers['Content-Type'] = 'application/json';
    options = {...options, body: JSON.stringify(options.body)};
  }
  const r = await fetch(c.serverUrl + path, {...options, headers});
  const data = await r.json();
  if (!r.ok || !data.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}
function setMessage(text, kind = '') {
  const el = $('captureMeta');
  el.textContent = text || '';
  el.className = 'message' + (kind ? ' ' + kind : '');
}
function fillTabs() {
  const select = $('targetTab');
  const previous = selectedTabId;
  select.replaceChildren();
  if (!tabs.length) {
    const option = document.createElement('option');
    option.value = '';
    option.textContent = 'Twitch-вкладки не найдены';
    select.append(option);
    selectedTabId = null;
    $('tabCount').textContent = '0 вкладок';
    $('targetMeta').textContent = 'Открой Twitch в этом Chromium и нажми «Обновить».';
    return;
  }
  tabs.forEach(tab => {
    const option = document.createElement('option');
    option.value = String(tab.id);
    option.textContent = (tab.title || 'Twitch') + ' · ' + (new URL(tab.url).pathname || '/');
    select.append(option);
  });
  const capturedTabExists = captureActive && tabs.some(t => Number(t.id) === Number(captureTabId));
  const desired = capturedTabExists
    ? String(captureTabId)
    : (tabs.some(t => String(t.id) === String(previous)) ? String(previous) : String(tabs[0].id));
  select.value = desired;
  selectedTabId = select.value ? Number(select.value) : null;
  const countWord = tabs.length === 1 ? 'вкладка' : (tabs.length < 5 ? 'вкладки' : 'вкладок');
  $('tabCount').textContent = `${tabs.length} ${countWord}`;
  const chosen = tabs.find(t => t.id === selectedTabId);
  $('targetMeta').textContent = chosen ? `Выбран источник: ${chosen.title || chosen.url}` : 'Выбери Twitch-вкладку.';
}
function updateControls(local) {
  const hasSession = !!session && session.status === 'capturing';
  $('sessionDot').classList.toggle('on', hasSession);
  $('sessionTitle').textContent = hasSession ? 'Сессия Live Scout активна' : 'Сессия Live Scout не запущена';
  $('sessionMeta').textContent = hasSession
    ? `Профиль: ${session.profile || 'universal'} · ${session.channel ? '@' + session.channel : 'канал не задан'}`
    : 'Вернись в основное окно Clipper и нажми «Открыть управляемый Chromium и начать».';
  const selectedIsCaptured = captureActive && Number(selectedTabId) === Number(captureTabId);
  $('start').disabled = !hasSession || captureActive || selectedTabId == null || !tabs.some(t => t.id === selectedTabId);
  $('selectChat').disabled = !selectedIsCaptured;
  $('clearChat').disabled = !captureActive || !local.chatRegionSet;
  $('enableAudio').disabled = !captureActive || local.audioAvailable === true;
  $('stop').disabled = !captureActive;
  if (captureActive) {
    const health = captureHealth.telemetry_health || 'waiting';
    const age = Number.isFinite(Number(captureHealth.telemetry_age_seconds))
      ? `${Number(captureHealth.telemetry_age_seconds).toFixed(0)}с назад` : 'первый пакет ожидается';
    const healthText = health === 'healthy' ? `сигналы поступают · ${age}`
      : health === 'delayed' ? `задержка сигналов · ${age}`
      : health === 'lost' ? `НЕТ СИГНАЛА · ${age}` : 'ожидаю первый сигнал';
    const audio = local.audioAvailable ? 'аудио включено' : 'аудио недоступно';
    const chat = local.chatRegionSet ? 'область чата выбрана' : 'чат не выбран';
    const fp = Number(captureHealth.fingerprints?.usable_count || 0);
    $('captureMeta').textContent = `Захват: ${local.captureTabTitle || 'Twitch'} · ${healthText} · ${audio} · ${chat} · отпечатков: ${fp}. Можно работать в других вкладках.`;
    $('captureMeta').className = 'message ' + (health === 'healthy' ? 'success' : (health === 'lost' ? 'error' : ''));
  } else if (!hasSession) {
    setMessage('Сначала запусти сессию Live Scout в основном приложении.');
  } else if (!tabs.length) {
    setMessage('Открой Twitch в этом Chromium, затем обнови список вкладок.');
  } else {
    setMessage('Выбери нужную Twitch-вкладку и нажми «Начать захват».');
  }
}
async function refresh() {
  if (refreshing) return;
  refreshing = true;
  $('refresh').disabled = true;
  try {
    const [foundTabs, state, local] = await Promise.all([
      chrome.tabs.query({url: ['https://twitch.tv/*', 'https://*.twitch.tv/*']}),
      appFetch('/api/live-scout/extension-state'),
      chrome.storage.local.get(['captureTabId', 'captureTabTitle', 'chatRegionSet', 'audioAvailable', 'audioWarning'])
    ]);
    tabs = (foundTabs || []).filter(t => t.id != null && isTwitchUrl(t.url || ''));
    localState = local;
    session = state.session || null;
    captureHealth = state.capture_health || {};
    captureHealth.fingerprints = state.fingerprints || {};
    captureActive = !!state.capture_active;
    captureTabId = local.captureTabId ?? null;
    fillTabs();
    updateControls(local);
  } catch (e) {
    $('sessionDot').classList.remove('on');
    $('sessionTitle').textContent = 'Нет связи с Clipper';
    $('sessionMeta').textContent = e.message;
    $('start').disabled = true;
    $('selectChat').disabled = true;
    $('clearChat').disabled = true;
    $('enableAudio').disabled = true;
    $('stop').disabled = true;
    setMessage(e.message, 'error');
  } finally {
    refreshing = false;
    $('refresh').disabled = false;
  }
}
$('targetTab').addEventListener('change', () => {
  selectedTabId = $('targetTab').value ? Number($('targetTab').value) : null;
  const chosen = tabs.find(t => t.id === selectedTabId);
  $('targetMeta').textContent = chosen ? `Выбран источник: ${chosen.title || chosen.url}` : 'Выбери Twitch-вкладку.';
  updateControls(localState);
});
$('refresh').addEventListener('click', refresh);
$('start').addEventListener('click', async () => {
  try {
    const tab = tabs.find(t => t.id === selectedTabId);
    if (!tab || !isTwitchUrl(tab.url || '')) throw new Error('Выбери открытую Twitch-вкладку.');
    $('start').disabled = true;
    setMessage('Подключаю выбранную вкладку…');
    const result = await chrome.runtime.sendMessage({type: 'START_CAPTURE', tabId: tab.id, tabTitle: tab.title || 'Twitch'});
    if (!result?.ok) throw new Error(result?.error || 'Не удалось запустить захват.');
    setMessage('Захват запущен. Теперь можно переключаться на другие вкладки.', 'success');
    await refresh();
  } catch (e) {
    setMessage(e.message, 'error');
    await refresh();
  }
});
$('selectChat').addEventListener('click', async () => {
  try {
    if (!captureActive || captureTabId == null) throw new Error('Сначала запусти захват.');
    await chrome.scripting.executeScript({target: {tabId: Number(captureTabId)}, files: ['content.js']});
    await chrome.tabs.update(Number(captureTabId), {active: true});
    setMessage('Область выбора открыта на Twitch. Выдели прямоугольник чата; затем вернись в эту панель.');
  } catch (e) { setMessage('Не удалось выделить чат: ' + e.message, 'error'); }
});
$('clearChat').addEventListener('click', async () => {
  try {
    const r = await chrome.runtime.sendMessage({type: 'CLEAR_ROI'});
    if (!r?.ok) throw new Error(r?.error || 'Не удалось сбросить область.');
    setMessage('Область чата сброшена.', 'success');
    await refresh();
  } catch (e) { setMessage(e.message, 'error'); }
});
$('enableAudio').addEventListener('click', async () => {
  try {
    const r = await chrome.runtime.sendMessage({type: 'RESUME_AUDIO'});
    if (!r?.ok) throw new Error(r?.error || r?.audioWarning || 'Не удалось включить звук.');
    setMessage(r.audioAvailable ? 'Звук трансляции включён.' : (r.audioWarning || 'Звук пока недоступен.'), r.audioAvailable ? 'success' : 'error');
    await refresh();
  } catch (e) { setMessage(e.message, 'error'); }
});
$('stop').addEventListener('click', async () => {
  try {
    const r = await chrome.runtime.sendMessage({type: 'STOP_CAPTURE'});
    if (!r?.ok) throw new Error(r?.error || 'Не удалось остановить захват.');
    setMessage('Захват остановлен.', 'success');
    await refresh();
  } catch (e) { setMessage(e.message, 'error'); }
});
chrome.storage.onChanged.addListener(() => refresh());
chrome.tabs.onUpdated.addListener((_id, change) => { if (change.url || change.status === 'complete') refresh(); });
chrome.tabs.onRemoved.addListener(() => refresh());
refresh();
setInterval(() => { if (!document.hidden) refresh(); }, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
