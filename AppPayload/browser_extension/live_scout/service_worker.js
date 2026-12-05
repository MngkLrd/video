'use strict';
let offscreenReady=false;
async function ensureOffscreen(){
  const exists=await chrome.offscreen.hasDocument();
  if(exists){offscreenReady=true;return;}
  await chrome.offscreen.createDocument({url:'offscreen.html',reasons:['USER_MEDIA'],justification:'Capture the user-selected Twitch tab locally for Live Scout audio and event analysis.'});
  offscreenReady=true;
}
async function stopOffscreen(){
  if(await chrome.offscreen.hasDocument()){
    await chrome.runtime.sendMessage({target:'offscreen',type:'STOP_CAPTURE'}).catch(()=>{});
    await chrome.offscreen.closeDocument().catch(()=>{});
  }
  offscreenReady=false;
  await chrome.storage.local.set({captureActive:false,chatRegionSet:false});
  await chrome.action.setBadgeText({text:''});
}
chrome.runtime.onMessage.addListener((message,sender,sendResponse)=>{
  (async()=>{
    if(message?.type==='START_CAPTURE'){
      await ensureOffscreen();
      const streamId=await chrome.tabCapture.getMediaStreamId({targetTabId:message.tabId});
      const response=await chrome.runtime.sendMessage({target:'offscreen',type:'START_CAPTURE',streamId,tabId:message.tabId,tabTitle:message.tabTitle});
      if(!response?.ok)throw new Error(response?.error||'Offscreen capture failed');
      await chrome.storage.local.set({captureActive:true,captureTabId:message.tabId,captureTabTitle:message.tabTitle||'Twitch'});
      await chrome.action.setBadgeText({text:'ON'});
      await chrome.action.setBadgeBackgroundColor({color:'#21865b'});
      return {ok:true};
    }
    if(message?.type==='STOP_CAPTURE'){await stopOffscreen();return {ok:true};}
    if(message?.type==='ROI_SELECTED'){
      await chrome.runtime.sendMessage({target:'offscreen',type:'SET_ROI',roi:message.roi});
      await chrome.storage.local.set({chatRegionSet:!!message.roi});
      return {ok:true};
    }
    if(message?.type==='CLEAR_ROI'){
      await chrome.runtime.sendMessage({target:'offscreen',type:'SET_ROI',roi:null});
      await chrome.storage.local.set({chatRegionSet:false});
      return {ok:true};
    }
    if(message?.type==='RESUME_AUDIO'){
      const response=await chrome.runtime.sendMessage({target:'offscreen',type:'RESUME_AUDIO'});
      await chrome.storage.local.set({audioAvailable:!!response?.audioAvailable,audioWarning:response?.audioWarning||''});
      return response||{ok:false,error:'Offscreen audio unavailable'};
    }
    if(message?.type==='CAPTURE_ENDED'){
      await stopOffscreen();
      return {ok:true};
    }
    return {ok:false,error:'Unknown message'};
  })().then(sendResponse).catch(e=>sendResponse({ok:false,error:e.message}));
  return true;
});

// Keep the capture bound to the selected Twitch tab. Switching tabs is safe;
// navigating the captured tab away from Twitch or closing it stops capture.
chrome.tabs.onUpdated.addListener(async (tabId, changeInfo) => {
  // Stop on any full navigation of the captured tab. This avoids requesting the
  // broad 'tabs' permission just to inspect arbitrary browsing history/URLs.
  if (!changeInfo.url && changeInfo.status !== 'loading') return;
  const state = await chrome.storage.local.get(['captureActive', 'captureTabId']);
  if (!state.captureActive || state.captureTabId !== tabId) return;
  await stopOffscreen();
});
chrome.tabs.onRemoved.addListener(async (tabId) => {
  const state = await chrome.storage.local.get(['captureActive', 'captureTabId']);
  if (state.captureActive && state.captureTabId === tabId) await stopOffscreen();
});
