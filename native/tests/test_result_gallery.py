"""Production gallery trim keeps the source, subtitles and censor master intact."""
import subprocess
import unittest
from pathlib import Path


UI = Path(__file__).resolve().parents[1] / "ui"


def script_test(code):
    subprocess.run(["node", "-e", """
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const edits = {};
vm.createContext(edits);
vm.runInContext(fs.readFileSync("EditRange.js", "utf8"), edits);
const copy = o => JSON.parse(JSON.stringify(o));
""" + code], cwd=UI, check=True, capture_output=False)


class ResultGalleryTests(unittest.TestCase):
    def test_partial_words_and_mutes_are_clipped_and_rebased(self):
        script_test("""
const source = {duration:10, fps_num:30, fps_den:1};
const data = {
    caption_design:{position:"top"}, caption_censor:true,
    cues:[
        {start:0,end:1,text:"earlier"},
        {start:1,end:5,text:"one two three four",
            words:[{start:1,end:2,word:"one"}, {start:2,end:3,word:"two"},
                   {start:3,end:4,word:"three"}, {start:4,end:5,word:"four"}]},
        {start:5,end:7,text:"later"}],
    censor_ranges:[{start:.2,end:.9}, {start:1.75,end:2.75,kind:"mute"},
                   {start:3.25,end:5.1,kind:"bleep"}, {start:7,end:9}]
};
const original = copy(data);
const range = copy(edits.resultWindow(data,{start:2.501,end:3.498},source));
assert.equal(range.start,2.5);
assert.equal(range.end,3.5);
assert.deepEqual(range.edit.cues,[{start:0,end:1,text:"two three",words:[
    {start:0,end:.5,word:"two"}, {start:.5,end:1,word:"three"}
]}]);
assert.deepEqual(range.edit.censor_ranges,[
    {start:0,end:.25,kind:"mute"}, {start:.75,end:1,kind:"bleep"}
]);
assert.deepEqual(range.edit.caption_design, data.caption_design);
assert.equal(range.edit.caption_censor,true);
assert.deepEqual(data,original);
""")

    def test_reject_invalid_bounds_and_use_master_frame_rate(self):
        script_test("""
const src={duration:10,fps_num:25,fps_den:1};
for(const pair of [[0,0],[.1,.11],[5,4],[-1,3],[11,12],[NaN,4],[0,NaN]]) {
    assert.equal(edits.resultWindow({}, {start:pair[0],end:pair[1]},src),null);
}
const trimmed=edits.resultWindow(null,{start:2.041,end:10.1},src);
assert.equal(trimmed.start,2.04);
assert.equal(trimmed.end,10);
assert.equal(trimmed.edit,null);
const across=edits.resultWindow({censor_ranges:[{start:0,end:10}]},{start:3,end:8},src);
assert.deepEqual(copy(across.edit.censor_ranges),[{start:0,end:5}]);
""")

    def test_grid_anchor_and_progress_refresh(self):
        script_test("""
const qml = fs.readFileSync("ResultGallery.qml", "utf8");
const env = {
    grid:{width:400, height:400, contentHeight:2000, originY:0, model:[],
          columns:2, cellHeight:300, cancelFlick(){}, forceLayout(){}},
    savedY:0, lastColumns:2, lastStride:300, oldFilter:-1, filterIndex:0,
    signature:"", refreshing:false, requested:false, jobs:[{id:"work"}],
    studio:{jobFiles:(job,list)=>list, galleryMode:true, page:0},
    backend:{exports:Array.from({length:10},(_,i)=>({id:String(i),path:i+".mp4",job_id:"work"}))}
};
vm.createContext(env);
vm.runInContext(qml.slice(qml.indexOf("function refresh()"),qml.indexOf("onJobsChanged:")),env);
env.refresh();
assert.equal(env.grid.model.length,0);
env.requested=true;
env.refresh();
env.savedY=642;
env.backend.exports.unshift({id:"next1",path:"11.mp4",job_id:"work"},{id:"next2",path:"12.mp4",job_id:"work"});
env.refresh();
assert.equal(env.grid.contentY,942);
const prev=env.grid.model;
env.jobs[0].progress=60;
env.refresh();
assert.equal(env.grid.model,prev);
env.filterIndex=1;
env.refresh();
assert.equal(env.grid.contentY,0);
""")

    def test_partial_manifest_accepts_qt_sequence_and_rejects_stale_rows(self):
        script_test("""
const main = fs.readFileSync("Main.qml", "utf8");
const env = {jobOptions:j=>j.options};
const start=main.indexOf("function jobFiles(");
vm.createContext(env);
vm.runInContext(main.slice(start,main.indexOf("\\n    }",start)+6), env);
const files={length:1,filter:Array.prototype.filter,0:{id:"ok",selection_kind:"reaction",selection_reason:"Смех"}};
const job={id:"j",status:"running",options:{production:true}};
const rows=[{id:"stale",job_id:"j"},{id:"ok",job_id:"j",path:"video.mp4"}];
assert.deepEqual(copy(env.jobFiles(job,rows)),[]);
job.production_result={schema:2,partial:true,files};
const visible=copy(env.jobFiles(job,rows));
assert.deepEqual(visible,[{...rows[1],...files[0]}]);
assert.match(main,/visible:win.galleryMode && resultGallery.count>0/);
""")

    def test_import_slices_once_before_creating_linked_audio(self):
        timeline = (UI / "Timeline.qml").read_text(encoding="utf-8")
        place = timeline.split("function placeSource(",1)[1].split("function updateClip(",1)[0]
        self.assertLess(place.index("EditRange.resultWindow("), place.index("clone(c)"))
        self.assertLess(place.index("if(!trimmed)"), place.index("checkpoint()"))
        self.assertIn("edit=trimmed.edit", place)
        self.assertIn("captionAnchor=sidecarAnchor;censorAnchor=sidecarAnchor", place)
        gallery = (UI / "ResultGallery.qml").read_text(encoding="utf-8")
        review = (UI / "ResultReview.qml").read_text(encoding="utf-8")
        self.assertIn("GridView {", gallery)
        self.assertNotIn("MediaPlayer {", gallery)
        self.assertEqual(review.count("MediaPlayer {"),1)
        self.assertIn("muted: !review.listening",review)
        self.assertIn("movie.source=backend.mediaUrl(review.hoverId,true)",review)
        self.assertIn("onAboutToHide: releaseMovie()",review)
