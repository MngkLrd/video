(() => {
  if (window.__clipperLiveScoutSelector) return;
  window.__clipperLiveScoutSelector = true;
  const overlay=document.createElement('div');
  overlay.id='__clipper_live_scout_overlay';
  Object.assign(overlay.style,{position:'fixed',inset:'0',zIndex:'2147483647',cursor:'crosshair',background:'rgba(5,10,20,.12)',userSelect:'none'});
  const box=document.createElement('div');
  Object.assign(box.style,{position:'absolute',border:'2px solid #9b83ff',background:'rgba(126,91,255,.18)',display:'none',boxSizing:'border-box'});
  const hint=document.createElement('div');
  hint.textContent='Выдели область сообщений чата. Esc — отмена.';
  Object.assign(hint.style,{position:'absolute',top:'14px',left:'50%',transform:'translateX(-50%)',padding:'8px 12px',borderRadius:'8px',background:'#171a26',color:'#fff',font:'13px Segoe UI,Arial',boxShadow:'0 3px 20px #0008'});
  overlay.append(box,hint);document.documentElement.appendChild(overlay);
  let start=null;
  const key=e=>{if(e.key==='Escape'){window.removeEventListener('keydown',key);finish(null);}};
  const finish=async(roi)=>{
    window.removeEventListener('keydown',key);
    overlay.remove();delete window.__clipperLiveScoutSelector;
    chrome.runtime.sendMessage({type:'ROI_SELECTED',roi});
  };
  overlay.addEventListener('pointerdown',e=>{start={x:e.clientX,y:e.clientY};box.style.display='block';box.style.left=start.x+'px';box.style.top=start.y+'px';box.style.width='0';box.style.height='0';overlay.setPointerCapture(e.pointerId);e.preventDefault();});
  overlay.addEventListener('pointermove',e=>{if(!start)return;const x=Math.min(start.x,e.clientX),y=Math.min(start.y,e.clientY),w=Math.abs(e.clientX-start.x),h=Math.abs(e.clientY-start.y);Object.assign(box.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'});});
  overlay.addEventListener('pointerup',e=>{if(!start)return;const x=Math.min(start.x,e.clientX),y=Math.min(start.y,e.clientY),w=Math.abs(e.clientX-start.x),h=Math.abs(e.clientY-start.y);const roi=w>20&&h>20?{x:x/innerWidth,y:y/innerHeight,w:w/innerWidth,h:h/innerHeight}:null;finish(roi);});
  window.addEventListener('keydown',key);
})();
