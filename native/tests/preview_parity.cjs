// Compare pure Native scheduling against the actual Python renderer.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),cp=require('child_process');
const ctx={};vm.createContext(ctx);vm.runInContext(fs.readFileSync('native/ui/PreviewMath.js','utf8'),ctx);
const make=(id,start,len,transition='cut',auto=false,source='a',sourceIn=0)=>({id,source_id:source,timeline_start:start,source_in:sourceIn,source_out:sourceIn+len,transition,transition_auto:auto,transition_seconds:.4});
const scenarios=[
 {fps:30,tracks:[{id:'v',type:'video',clips:[make('a',0,4),make('b',4,3,'dissolve'),make('c',7,3,'dip_black')]}],config:{enabled:true,preset:'dissolve',seconds:.35}},
 {fps:25,tracks:[{id:'v',type:'video',clips:[make('a',0,4),make('b',4,3,'cut',true,'a',4),make('c',7,3,'cut',true,'b')]}],config:{enabled:true,preset:'wipeleft',seconds:.35}},
 {fps:60,tracks:[{id:'v',type:'video',clips:[make('a',0,4),make('b',3.9,3,'slideleft')]},{id:'v2',type:'video',muted:true,clips:[make('c',0,4,'fade')]}],config:{enabled:false,preset:'fade',seconds:.25}},
];
const python=process.env.PYTHON||'python';
const script=String.raw`
import sys,json
sys.path.insert(0,'AppPayload')
from clipper.project_transitions import transition_plan,automatic_transitions
out=[]
for case in json.load(sys.stdin):
    fps=(case['fps'],1); tracks=case['tracks']
    for tr in tracks:
        for c in tr['clips']:
            c['duration']=round((c['source_out']-c['source_in'])*fps[0])/fps[0]
            c['source_fps_num']=30;c['source_fps_den']=1
    automatic_transitions(tracks,fps,case['config'])
    solo=any(t['type']=='video' and t.get('solo') and not t.get('muted') for t in tracks)
    entries=[(i,t,c) for i,t in enumerate(tracks) if t['type']=='video' and not t.get('muted') and (not solo or t.get('solo')) for c in t['clips'] if not c.get('muted')]
    a,b,c=transition_plan(entries,fps)
    out.append(dict(incoming=a,hold=b,outgoing=c))
print(json.dumps(out))
`;
const expected=JSON.parse(cp.execFileSync(python,['-c',script],{input:JSON.stringify(scenarios),encoding:'utf8'}));
function stable(o){if(typeof o==='number')return Math.round(o*1e8)/1e8;if(Array.isArray(o))return o.map(stable);if(o&&typeof o==='object')return Object.fromEntries(Object.keys(o).sort().map(k=>[k,stable(o[k])]));return o}
scenarios.forEach((s,i)=>assert.deepStrictEqual(stable(JSON.parse(JSON.stringify(ctx.transitionPlan(s.tracks,s.fps,s.config,()=>({fps_num:30,fps_den:1}))))),stable(expected[i])));
assert.strictEqual(ctx.maskAt({x:0,y:0,w:1,h:1,keyframes:[{t:0,x:0,y:0,w:1,h:1},{t:2,x:1,y:0,w:1,h:1}]},1).x,.5);
assert.deepStrictEqual(JSON.parse(JSON.stringify(ctx.trackPeaks({a:{track:'v',left:.3,right:.2},b:{track:'v',left:.5,right:.9}}))),{v:[.8,1]});
console.log('Native transition parity and peak/mask checks passed');

const tiles=ctx.visibleTiles(2000000,1500000,1501200,0,100000,84,24);
assert(tiles.length>0&&tiles.length<=24&&tiles[0].x<=1500000&&tiles.at(-1).x+tiles.at(-1).w>=1501200);
assert(tiles.every(t=>t.t>=0&&t.t<=100000&&t.w>0));
assert.deepStrictEqual(JSON.parse(JSON.stringify(ctx.visibleTiles(100,120,150,0,10,84,24))),[]);
console.log('Viewport thumbnail bounds passed');
