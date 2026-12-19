"""Destructive paths are exercised only inside a fresh, synthetic library."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError

from clipper.history_cleanup import cleanup
from clipper.job_cleanup import delete_job_outputs, new_output_folder, retry_folder
from clipper.storage import Repository


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root = base/'database'
        self.shared = base/'saved'
        env = patch.dict(os.environ, {'CLIPPER_SHARED_LIBRARY':str(self.shared),
                                      'CLIPPER_COMPONENTS_DIR':str(base/'components')})
        env.start()
        self.addCleanup(env.stop)
        self.repo = Repository(self.root)
        self.addCleanup(self.repo.close)
        self.output = self.repo.default_export_dir

    def job(self, n, status='completed'):
        ident = f'{n:012x}'
        self.repo.add_job(dict(id=ident, source_id='source', kind='timeline',
                               status=status, options='{}'))
        return ident

    def write(self, name):
        p = self.output/name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'editor')
        return p

    def export(self, ident, p):
        return self.repo.save_export('source', ident, 'timeline', 'fixture', p)

    def test_only_owned_files_no_source_or_pins(self):
        ident = self.job(1)
        movie = self.write('made.mp4')
        meta = movie.with_suffix('.report.json')
        meta.write_text('{"verified":true,"renderer":"test"}')
        subtitle = self.write("made.srt")
        source = self.write('original.mp4')
        extra = self.write('untracked.mp4')
        outside = self.write(self.root.parent/'outside.mp4')
        pin = self.write(self.shared/'pinned.mp4')
        log = self.write(self.root/'logs'/'ollama_1.log')
        active = self.write(self.root/'native-backend.log')
        self.repo.add_source(dict(id='source',local_path=str(source),kind='file',original=str(source)))
        for p in (movie, source, outside, pin, self.output/'missing.mp4'):
            self.export(ident,p)
        preview = cleanup(self.repo, True)
        self.assertEqual((preview['jobs'],preview['videos'],preview['logs'],preview['missing']),(1,1,1,1))
        self.assertTrue(movie.exists())
        result = cleanup(self.repo, True, preview['fingerprint'])
        self.assertEqual(result['removed'],3)
        self.assertTrue(all(p.exists() for p in (source,extra,subtitle,pin,active,outside)))
        self.assertFalse(any(p.exists() for p in (movie,meta,log)))
        self.assertFalse(self.repo.exports())
        self.assertFalse(self.repo.all('jobs'))
        self.assertIsNotNone(self.repo.get('sources','source'))

    def test_registered_edit_master_keeps_its_subtitles(self):
        ident = self.job(17)
        clip = self.write(f'batch_{ident}/short_01.mp4')
        master = self.write(clip.parent/'.editor'/clip.name)
        subtitles = self.write(master.with_suffix('.srt'))
        self.repo.add_source(dict(id='source', local_path=str(master), kind='file', original=str(master)))
        self.export(ident, clip)
        preview = cleanup(self.repo, True)
        self.assertIn(str(master), preview['skipped'])
        cleanup(self.repo, True, preview['fingerprint'])
        self.assertTrue(master.is_file() and subtitles.is_file())
        self.assertFalse(clip.exists())

    def test_partial_retry_keeps_edits_until_single_job_cleanup(self):
        for i,kind in enumerate(('remote','batch'),55):
            ident=f'{i:012x}'
            job=dict(id=ident,source_id='source',kind='remote_auto' if kind=='remote' else 'local_auto',
                     status='cancelled',options='{}')
            self.repo.add_job(job)
            first=new_output_folder(self.output,kind,ident)
            first_clip=self.write(first/'short_01.mp4')
            old_id=self.export(ident,first_clip)
            edits=[self.write(first/'short_01.srt'),self.write(first/'.editor'/'short_01.captions.json')]
            retry=new_output_folder(self.output,kind,ident)
            self.assertTrue(retry_folder(retry.name,ident))
            self.assertFalse(retry_folder(retry.name+'_other',ident))
            new_clip=self.write(retry/'short_01.mp4')
            self.assertNotEqual(old_id,self.export(ident,new_clip))
            new_clip.with_suffix('.srt').write_text('new captions')
            self.assertTrue(all(f.read_bytes()==b'editor' for f in edits))
            unregistered=self.write(new_output_folder(self.output,kind,ident)/'short_01.mp4')
            unrelated=self.write(retry/'keep.txt')
            delete_job_outputs(self.repo,job)
            self.assertFalse(any(f.exists() for f in [first_clip,new_clip,*edits]))
            self.assertTrue(unregistered.exists() and unrelated.exists())

    def test_retry_history_cleanup_protects_registered_source(self):
        ident=self.job(56)
        first=new_output_folder(self.output,'batch',ident)
        second=new_output_folder(self.output,'batch',ident)
        old=self.write(first/'short_01.mp4')
        self.repo.add_source(dict(id='source',local_path=str(old),kind='file',original=str(old)))
        retry=self.write(second/'short_01.mp4')
        side=self.write(second/'.editor'/'short_01.srt')
        unknown=self.write(second/'notes.txt')
        for path in (old,retry):self.export(ident,path)
        preview=cleanup(self.repo,True)
        cleanup(self.repo,True,preview['fingerprint'])
        self.assertTrue(old.exists() and unknown.exists())
        self.assertFalse(retry.exists() or side.exists())


    def test_history_only_stale_records_and_pagination(self):
        p = self.write('keep.mp4')
        self.export(self.job(3),p)
        self.export('00000000aaaa',self.output/'gone.mp4')
        for n in range(10,280):
            self.job(n)
        plan = cleanup(self.repo,False)
        self.assertEqual(plan['jobs'],271)
        cleanup(self.repo,False,plan['fingerprint'])
        self.assertFalse(self.repo.all('jobs'))
        self.assertEqual(len(self.repo.exports()),1)
        self.assertTrue(p.exists())
        cleanup(self.repo,True,cleanup(self.repo,True)['fingerprint'])
        self.assertFalse(p.exists())

    def test_refuse_new_or_busy_items(self):
        p=self.write('old.mp4')
        self.export(self.job(1),p)
        plan=cleanup(self.repo,True)
        p.write_bytes(b'new contents')
        with self.assertRaises(ValueError):
            cleanup(self.repo,True,plan['fingerprint'])
        self.job(2,'queued')
        with self.assertRaises(ValueError):
            cleanup(self.repo,True)
        self.assertEqual(len(self.repo.all('jobs')),2)
        self.assertTrue(p.exists())

    def test_rollback_on_locked_file(self):
        ident=self.job(8)
        a,b=self.write('a.mp4'),self.write('b.mp4')
        self.export(ident,a)
        self.export(ident,b)
        plan=cleanup(self.repo,True)
        rename=Path.rename
        def lock(second,to):
            if second==b:
                raise PermissionError('occupied')
            return rename(second,to)
        with patch.object(Path,'rename',lock), self.assertRaises(PermissionError):
            cleanup(self.repo,True,plan['fingerprint'])
        self.assertTrue(a.exists() and b.exists())
        self.assertEqual(len(self.repo.exports()),2)
        self.assertEqual(len(self.repo.all('jobs')),1)

    def test_api_preview_confirm_and_status(self):
        from clipper.server import create_app_server
        app, server, address = create_app_server(data_dir=self.root.parent/'http')
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        opener=build_opener(ProxyHandler({}))
        def api(action,**data):
            req=Request(address+'/api/history/'+action,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
            with opener.open(req,timeout=10) as result:
                return json.load(result)
        try:
            job='0000000000ab'
            folder=app.repo.default_export_dir/('batch_'+job)
            folder.mkdir()
            movie=folder/'short_01.mp4'
            movie.write_bytes(b'fake')
            (folder/'production_result.json').write_text('{}')
            app.repo.add_job(dict(id=job,source_id='src',kind='local_auto',status='completed',options='{}'))
            app.repo.save_export('src',job,'short','made',movie)
            summary=api('preview',media=True)
            with self.assertRaises(HTTPError):
                api('clear',media=True,fingerprint=summary['fingerprint'])
            self.assertTrue(movie.exists())
            result=api('clear',media=True,fingerprint=summary['fingerprint'],confirmed=True)
            self.assertEqual(result['removed'],2)
            self.assertFalse(folder.exists())
            with opener.open(address+'/api/jobs/status',timeout=10) as reply:
                state=json.load(reply)
            self.assertFalse(state['jobs'] or state['exports'])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)
            app.close()
