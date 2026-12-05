"""Thread-safe SQLite repository."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from .core import DEFAULT_SETTINGS, atomic_write_json, timestamp, validate_settings

class Repository:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.root / 'clipper.db', check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('PRAGMA journal_mode=WAL')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS sources(
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
            original TEXT NOT NULL, local_path TEXT DEFAULT '', genre TEXT NOT NULL,
            status TEXT NOT NULL, duration REAL DEFAULT 0, width INTEGER DEFAULT 0,
            height INTEGER DEFAULT 0, size INTEGER DEFAULT 0, error TEXT DEFAULT '',
            added_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            fps_num INTEGER DEFAULT 30, fps_den INTEGER DEFAULT 1, audio INTEGER DEFAULT 0)''')
        # Add exact rational source FPS to existing v0.25/v0.26 databases.
        source_columns = {row['name'] for row in self.conn.execute('PRAGMA table_info(sources)').fetchall()}
        if 'fps_num' not in source_columns:
            self.conn.execute('ALTER TABLE sources ADD COLUMN fps_num INTEGER DEFAULT 30')
        if 'fps_den' not in source_columns:
            self.conn.execute('ALTER TABLE sources ADD COLUMN fps_den INTEGER DEFAULT 1')
        if 'audio' not in source_columns:
            self.conn.execute('ALTER TABLE sources ADD COLUMN audio INTEGER DEFAULT 0')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, source_id TEXT NOT NULL, kind TEXT NOT NULL,
            status TEXT NOT NULL, progress INTEGER DEFAULT 0, message TEXT DEFAULT '',
            options TEXT NOT NULL DEFAULT '{}', output_path TEXT DEFAULT '',
            error TEXT DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS highlights(
            id TEXT PRIMARY KEY, source_id TEXT NOT NULL, start REAL NOT NULL,
            end REAL NOT NULL, score REAL NOT NULL, title TEXT NOT NULL,
            reason TEXT NOT NULL, transcript TEXT NOT NULL, mode TEXT NOT NULL,
            signals TEXT NOT NULL, created_at TEXT NOT NULL)''')
        self.conn.execute('CREATE INDEX IF NOT EXISTS highlights_source ON highlights(source_id, score DESC)')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS transcripts(
            source_id TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL,
            text TEXT NOT NULL)''')
        self.conn.execute('CREATE INDEX IF NOT EXISTS transcripts_source ON transcripts(source_id, start)')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS analysis_meta(
            source_id TEXT PRIMARY KEY, mode TEXT NOT NULL, language TEXT,
            model TEXT, run_at TEXT, count INTEGER DEFAULT 0)''')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS edit_plans(
            id TEXT PRIMARY KEY, source_id TEXT NOT NULL, created_at TEXT NOT NULL,
            options TEXT NOT NULL, plan TEXT NOT NULL)''')
        self.conn.execute('CREATE INDEX IF NOT EXISTS edit_plans_source ON edit_plans(source_id, created_at)')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS exports(
           id TEXT PRIMARY KEY, source_id TEXT NOT NULL, job_id TEXT NOT NULL,
           kind TEXT NOT NULL, title TEXT NOT NULL, path TEXT NOT NULL,
           created_at TEXT NOT NULL)''')
        self.conn.execute('CREATE INDEX IF NOT EXISTS exports_source ON exports(source_id,created_at)')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS asr_cache(
            cache_key TEXT PRIMARY KEY, source_id TEXT NOT NULL, range_start REAL NOT NULL,
            range_end REAL NOT NULL, model TEXT NOT NULL, language TEXT NOT NULL,
            detected_language TEXT NOT NULL, segments TEXT NOT NULL, created_at TEXT NOT NULL)''')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS export_presets(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, scope_source_id TEXT NOT NULL DEFAULT '',
            options TEXT NOT NULL, is_default INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''')
        self.conn.execute('CREATE INDEX IF NOT EXISTS export_presets_scope ON export_presets(scope_source_id,is_default,name)')
        self.conn.execute('CREATE INDEX IF NOT EXISTS asr_cache_source ON asr_cache(source_id,created_at)')
        self.conn.execute("""CREATE TABLE IF NOT EXISTS monologues(
            id TEXT NOT NULL, source_id TEXT NOT NULL, start REAL NOT NULL,
            end REAL NOT NULL, density REAL NOT NULL, speech_seconds REAL NOT NULL,
            method TEXT NOT NULL, transcript TEXT NOT NULL,
            confidence TEXT NOT NULL, issues TEXT NOT NULL,
            needs_review INTEGER NOT NULL, created_at TEXT NOT NULL,
            PRIMARY KEY(source_id,id))""")
        self.conn.execute('CREATE INDEX IF NOT EXISTS monologues_source ON monologues(source_id,start)')
        self.conn.execute("""CREATE TABLE IF NOT EXISTS review_decisions(
            source_id TEXT NOT NULL, kind TEXT NOT NULL, item_id TEXT NOT NULL,
            decision TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL, PRIMARY KEY(source_id, kind, item_id))""")

        self.conn.execute("UPDATE jobs SET status='interrupted', message='Прервано при закрытии приложения' WHERE status='running'")
        self.conn.execute("UPDATE sources SET status='needs_download' WHERE status='downloading'")
        self.conn.commit()
        self.settings_path = self.root / 'settings.json'
        self.default_export_dir = (self.root.parent.parent/'Export' if self.root.name=='user_data' and self.root.parent.name=='AppPayload' else self.root/'Export').resolve()
        self.default_export_dir.mkdir(parents=True,exist_ok=True)
        try:
            raw = json.loads(self.settings_path.read_text(encoding='utf-8')) if self.settings_path.exists() else {}
            old_default=Path(DEFAULT_SETTINGS['output_dir']).resolve()
            configured=Path(raw.get('output_dir',str(old_default))).expanduser().resolve()
            if raw.get('output_dir_mode')=='portable' or configured==old_default or not raw.get('output_dir'):
                raw.update(output_dir=str(self.default_export_dir),output_dir_mode='portable')
            else:raw['output_dir_mode']='custom'
            self.settings = validate_settings(raw)
        except (ValueError, OSError, TypeError, json.JSONDecodeError):
            self.settings = {**DEFAULT_SETTINGS,'output_dir':str(self.default_export_dir),'output_dir_mode':'portable'}
        atomic_write_json(self.settings_path, self.settings)

    def execute(self, statement: str, params: tuple = ()) -> None:
        with self.lock:
            self.conn.execute(statement, params)
            self.conn.commit()

    def all(self, table: str, limit: int = 250) -> list[dict]:
        if table not in {'sources','jobs'}:raise ValueError('invalid table')
        with self.lock:
            if table=='jobs':
                active=[dict(r) for r in self.conn.execute(
                    "SELECT * FROM jobs WHERE status IN ('queued','running','interrupted') ORDER BY created_at DESC,rowid DESC")]
                history=[dict(r) for r in self.conn.execute(
                    "SELECT * FROM jobs WHERE status NOT IN ('queued','running','interrupted') ORDER BY created_at DESC,rowid DESC LIMIT ?",(limit,))]
                return sorted(active+history,key=lambda r:r['created_at'],reverse=True)
            return [dict(r) for r in self.conn.execute("SELECT * FROM sources WHERE kind='saved_short' OR id IN (SELECT id FROM sources ORDER BY added_at DESC,rowid DESC LIMIT ?) ORDER BY added_at DESC,rowid DESC", (limit,))]

    def pending_jobs(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(
                "SELECT * FROM jobs WHERE status IN ('queued','running','interrupted') ORDER BY created_at,rowid")]

    def get(self, table: str, ident: str) -> dict | None:
        if table not in {'sources', 'jobs'}: raise ValueError('invalid table')
        with self.lock:
            row = self.conn.execute(f'SELECT * FROM {table} WHERE id=?', (ident,)).fetchone()
        return dict(row) if row else None

    def add_source(self, value: dict) -> None:
        fields = ('id','kind','name','original','local_path','genre','status','duration','width','height','size','error','added_at','updated_at','fps_num','fps_den','audio')
        defaults={'fps_num':30,'fps_den':1,'audio':0}
        self.execute(f"INSERT INTO sources ({','.join(fields)}) VALUES ({','.join(['?']*len(fields))})", tuple(value.get(f, defaults.get(f, '')) for f in fields))

    def update_source(self, source_id: str, **changes) -> None:
        allowed = {'name', 'local_path', 'status', 'duration', 'width', 'height', 'size', 'error', 'fps_num', 'fps_den', 'audio'}
        changes = {k:v for k,v in changes.items() if k in allowed}
        if not changes: return
        changes['updated_at'] = timestamp()
        self.execute(f"UPDATE sources SET {', '.join(k+'=?' for k in changes)} WHERE id=?", tuple(changes.values())+(source_id,))

    def add_job(self, value: dict) -> None:
        fields = ('id', 'source_id', 'kind', 'status', 'progress', 'message', 'options', 'output_path', 'error', 'created_at', 'updated_at')
        self.execute(f"INSERT INTO jobs ({','.join(fields)}) VALUES ({','.join(['?']*len(fields))})", tuple(value.get(f, '') for f in fields))

    def update_job(self, ident: str, **changes) -> None:
        allowed = {'status', 'progress', 'message', 'output_path', 'error','options'}
        changes = {k:v for k,v in changes.items() if k in allowed}
        if not changes: return
        changes['updated_at'] = timestamp()
        self.execute(f"UPDATE jobs SET {', '.join(k+'=?' for k in changes)} WHERE id=?", tuple(changes.values())+(ident,))

    def delete_source(self, source_id: str) -> None:
        with self.lock:
            candidate_ids=[r['id'] for r in self.conn.execute(
                'SELECT id FROM highlights WHERE source_id=?',(source_id,))]
            self.conn.execute('DELETE FROM sources WHERE id=?', (source_id,))
            self.conn.execute('DELETE FROM highlights WHERE source_id=?', (source_id,))
            self.conn.execute('DELETE FROM transcripts WHERE source_id=?', (source_id,))
            self.conn.execute('DELETE FROM analysis_meta WHERE source_id=?', (source_id,))
            self.conn.execute('DELETE FROM edit_plans WHERE source_id=?', (source_id,))
            self.conn.execute('DELETE FROM monologues WHERE source_id=?',(source_id,))
            self.conn.execute('DELETE FROM review_decisions WHERE source_id=?',(source_id,))
            self.conn.execute('DELETE FROM asr_cache WHERE source_id=?',(source_id,))
            self.conn.execute('DELETE FROM export_presets WHERE scope_source_id=?',(source_id,))
            self.conn.commit()
        frame_dir=self.root/'candidate_frames'
        for ident in candidate_ids:
            for index in range(3):
                (frame_dir/f'{ident}_{index}.jpg').unlink(missing_ok=True)

    def export_presets(self, source_id: str = '') -> list[dict]:
        with self.lock:
            if source_id:
                rows=self.conn.execute('''SELECT * FROM export_presets
                    WHERE scope_source_id='' OR scope_source_id=?
                    ORDER BY is_default DESC, scope_source_id DESC, name COLLATE NOCASE''',
                    (source_id,)).fetchall()
            else:
                rows=self.conn.execute('''SELECT * FROM export_presets
                    WHERE scope_source_id=''
                    ORDER BY is_default DESC, name COLLATE NOCASE''').fetchall()
        result=[]
        for row in rows:
            item=dict(row)
            item['options']=json.loads(item['options'])
            item['is_default']=bool(item['is_default'])
            item['source_id']=item.pop('scope_source_id')
            result.append(item)
        return result

    def save_export_preset(self, name: str, source_id: str, options: dict, *,
                           preset_id: str = '', make_default: bool = False) -> dict:
        from .core import new_id
        clean_name=str(name).strip()
        if not 2 <= len(clean_name) <= 40 or any(ord(ch)<32 for ch in clean_name):
            raise ValueError('Название пресета должно содержать от 2 до 40 символов.')
        scope=str(source_id or '')
        now=timestamp()
        with self.lock, self.conn:
            existing=None
            if preset_id:
                existing=self.conn.execute('SELECT * FROM export_presets WHERE id=?',(preset_id,)).fetchone()
                if existing is None:
                    raise ValueError('Пресет не найден.')
                if str(existing['scope_source_id']) != scope:
                    raise ValueError('Нельзя перенести пресет между глобальной областью и конкретным источником при обновлении.')
            else:
                existing=self.conn.execute('''SELECT * FROM export_presets
                    WHERE scope_source_id=? AND name=? COLLATE NOCASE''',(scope,clean_name)).fetchone()
                if existing:
                    preset_id=str(existing['id'])
            if make_default:
                self.conn.execute('UPDATE export_presets SET is_default=0 WHERE scope_source_id=?',(scope,))
            if existing:
                self.conn.execute('''UPDATE export_presets SET name=?,options=?,
                    is_default=CASE WHEN ? THEN 1 ELSE is_default END,updated_at=? WHERE id=?''',
                    (clean_name,json.dumps(options,ensure_ascii=False),int(bool(make_default)),now,preset_id))
            else:
                preset_id=preset_id or new_id()
                self.conn.execute('''INSERT INTO export_presets
                    (id,name,scope_source_id,options,is_default,created_at,updated_at)
                    VALUES (?,?,?,?,?,?,?)''',
                    (preset_id,clean_name,scope,json.dumps(options,ensure_ascii=False),
                     int(bool(make_default)),now,now))
            row=self.conn.execute('SELECT * FROM export_presets WHERE id=?',(preset_id,)).fetchone()
        item=dict(row)
        item['options']=json.loads(item['options'])
        item['is_default']=bool(item['is_default'])
        item['source_id']=item.pop('scope_source_id')
        return item

    def set_export_preset_default(self, preset_id: str) -> dict:
        with self.lock, self.conn:
            row=self.conn.execute('SELECT scope_source_id FROM export_presets WHERE id=?',(preset_id,)).fetchone()
            if row is None:
                raise ValueError('Пресет не найден.')
            scope=str(row['scope_source_id'])
            self.conn.execute('UPDATE export_presets SET is_default=0 WHERE scope_source_id=?',(scope,))
            self.conn.execute('UPDATE export_presets SET is_default=1,updated_at=? WHERE id=?',
                              (timestamp(),preset_id))
            result=self.conn.execute('SELECT * FROM export_presets WHERE id=?',(preset_id,)).fetchone()
        item=dict(result)
        item['options']=json.loads(item['options'])
        item['is_default']=bool(item['is_default'])
        item['source_id']=item.pop('scope_source_id')
        return item

    def delete_export_preset(self, preset_id: str) -> bool:
        with self.lock, self.conn:
            cur=self.conn.execute('DELETE FROM export_presets WHERE id=?',(preset_id,))
            return cur.rowcount > 0

    def save_analysis(self, source_id: str, highlights: list[dict], transcripts: list[dict],
                      mode: str, language: str, model: str, *,
                      merge_existing: bool = False,
                      replace_range: tuple[float, float] | None = None, preserve_transcripts: bool = False) -> list[str]:
        """Commit analysis atomically; partial VOD scans preserve candidates outside their range."""
        from .core import new_id
        with self.lock, self.conn:
            old=[dict(r) for r in self.conn.execute(
                'SELECT * FROM highlights WHERE source_id=?',(source_id,))]
            old_transcripts=[dict(r) for r in self.conn.execute(
                'SELECT start,end,text FROM transcripts WHERE source_id=?',(source_id,))]

        def overlaps_range(start, end):
            if not merge_existing or not replace_range:
                return True
            left,right=replace_range
            overlap=max(0.,min(float(end),right)-max(float(start),left))
            duration=max(.01,float(end)-float(start))
            midpoint=(float(start)+float(end))/2
            return overlap/duration >= .25 or left <= midpoint <= right

        # Match stable scenes across a rerun so human approvals survive.
        # Ambiguous matches are deliberately NOT inherited.
        def match_old(scene, used):
            from difflib import SequenceMatcher
            a,b=float(scene['start']),float(scene['end'])
            best=None;best_score=0.
            for prev in old:
                if prev['id'] in used:continue
                pa,pb=float(prev['start']),float(prev['end'])
                intersection=max(0.,min(b,pb)-max(a,pa))
                union=max(b,pb)-min(a,pa)
                overlap=intersection/max(.01,union)
                if overlap<.75:continue
                previous=str(prev.get('transcript') or '').strip().casefold()
                current=str(scene.get('transcript','')).strip().casefold()
                text_score=SequenceMatcher(None,previous,current).ratio() if previous and current else None
                if text_score is not None and text_score<.60:continue
                if text_score is None and overlap<.95:continue
                score=overlap*(.7+.3*(text_score if text_score is not None else 1))
                if score>best_score:best=prev['id'];best_score=score
            return best

        used=set();ids=[]
        for scene in highlights:
            match=match_old(scene,used)
            if match:used.add(match)
            ids.append(match or new_id())

        new_rows=[(ids[i],source_id,h['start'],h['end'],h['score'],h['title'],h['reason'],
                   h['transcript'],h['mode'],json.dumps(h['signals'],ensure_ascii=False),timestamp())
                  for i,h in enumerate(highlights)]
        if merge_existing and replace_range:
            kept_old=[r for r in old if r['id'] not in used and
                      not overlaps_range(r['start'],r['end'])]
            old_rows=[(r['id'],source_id,r['start'],r['end'],r['score'],r['title'],r['reason'],
                       r['transcript'],r['mode'],r['signals'],r['created_at']) for r in kept_old]
            rows=old_rows+new_rows
            kept_transcripts=[r for r in old_transcripts
                              if not overlaps_range(r['start'],r['end'])]
            transcript_rows={(round(float(r['start']),3),round(float(r['end']),3),str(r['text']))
                             for r in kept_transcripts}
            for row in transcripts:
                key=(round(float(row['start']),3),round(float(row['end']),3),str(row['text']))
                transcript_rows.add(key)
            final_transcripts=sorted(transcript_rows,key=lambda x:(x[0],x[1],x[2]))
        else:
            rows=new_rows
            final_transcripts=[(float(t['start']),float(t['end']),str(t['text'])) for t in transcripts]

        if preserve_transcripts:
            final_transcripts=[(float(t['start']),float(t['end']),str(t['text'])) for t in old_transcripts]
        with self.lock,self.conn:
            if self.conn.execute('SELECT 1 FROM sources WHERE id=?',(source_id,)).fetchone() is None:
                raise ValueError('Исходник был удалён во время анализа.')
            self.conn.execute('DELETE FROM highlights WHERE source_id=?',(source_id,))
            self.conn.execute('DELETE FROM transcripts WHERE source_id=?',(source_id,))
            self.conn.executemany("""INSERT INTO highlights
                (id,source_id,start,end,score,title,reason,transcript,mode,signals,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",rows)
            self.conn.executemany('INSERT INTO transcripts(source_id,start,end,text) VALUES(?,?,?,?)',
                                  [(source_id,a,b,text) for a,b,text in final_transcripts])
            self.conn.execute('''INSERT OR REPLACE INTO analysis_meta
                 (source_id,mode,language,model,run_at,count) VALUES(?,?,?,?,?,?)''',
                 (source_id,mode,language,model,timestamp(),len(rows)))
        return ids

    def highlights(self, source_id: str, limit: int=200, *, interval=None) -> list[dict]:
        conditions='source_id=?';params=[source_id]
        if interval is not None:
            conditions+=' AND start>=? AND end<=?'
            params.extend((float(interval[0])-.001,float(interval[1])+.001))
        params.append(limit)
        with self.lock:
            records=[dict(x) for x in self.conn.execute(
                f'SELECT * FROM highlights WHERE {conditions} ORDER BY score DESC,start LIMIT ?',tuple(params))]
        for row in records:row['signals']=json.loads(row['signals'])
        return records

    def highlight(self, ident: str) -> dict | None:
        with self.lock:
            row=self.conn.execute('SELECT * FROM highlights WHERE id=?', (ident,)).fetchone()
        return dict(row) if row else None

    def refine_highlight(self, source_id: str, ident: str, *, transcript: str,
                         reason: str, signals: dict, mode: str='quick_refined_asr') -> None:
        'Attach real ASR evidence to one existing candidate without changing its identity or score.'
        with self.lock, self.conn:
            row=self.conn.execute('SELECT signals FROM highlights WHERE id=? AND source_id=?',
                                  (ident,source_id)).fetchone()
            if row is None:
                raise ValueError('Кандидат не найден или принадлежит другому источнику.')
            current=json.loads(row['signals'] or '{}')
            if not isinstance(current,dict):current={}
            current.update(signals)
            self.conn.execute('''UPDATE highlights SET transcript=?,reason=?,mode=?,signals=?
                WHERE id=? AND source_id=?''',
                (str(transcript)[:2400],str(reason)[:550],mode,
                 json.dumps(current,ensure_ascii=False),ident,source_id))

    def analysis_meta(self, source_id: str) -> dict | None:
        with self.lock:
            row=self.conn.execute('SELECT * FROM analysis_meta WHERE source_id=?',(source_id,)).fetchone()
        return dict(row) if row else None

    def transcripts(self, source_id: str) -> list[dict]:
        with self.lock:
            return [dict(row) for row in self.conn.execute(
                'SELECT start,end,text FROM transcripts WHERE source_id=? ORDER BY start',
                (source_id,))]

    def save_plan(self, source_id: str, options: dict, plan: dict) -> str:
        from .core import new_id
        ident = new_id()
        self.execute('INSERT INTO edit_plans(id,source_id,created_at,options,plan) VALUES(?,?,?,?,?)',
                     (ident,source_id,timestamp(),json.dumps(options,ensure_ascii=False),
                      json.dumps(plan,ensure_ascii=False)))
        return ident

    def latest_plan(self, source_id: str) -> dict | None:
        with self.lock:
            row=self.conn.execute('SELECT * FROM edit_plans WHERE source_id=? ORDER BY created_at DESC, rowid DESC LIMIT 1',
                                  (source_id,)).fetchone()
        if row is None:return None
        result=dict(row)
        result['options']=json.loads(result['options'])
        result['plan']=json.loads(result['plan'])
        return result


    def replace_transcripts(self, source_id: str, rows:list[dict]) -> None:
        with self.lock, self.conn:
            self.conn.execute('DELETE FROM transcripts WHERE source_id=?',(source_id,))
            self.conn.executemany('INSERT INTO transcripts(source_id,start,end,text) VALUES(?,?,?,?)',
                                  [(source_id,r['start'],r['end'],r['text']) for r in rows])

    def save_monologues(self, source_id: str, episodes: list[dict], *, replace_range=None, preserve=False) -> None:
        """Only replace the interval that actually underwent speech analysis."""
        with self.lock,self.conn:
            if not preserve:
                if replace_range is None:self.conn.execute('DELETE FROM monologues WHERE source_id=?',(source_id,))
                else:
                    a,b=map(float,replace_range)
                    self.conn.execute("DELETE FROM monologues WHERE source_id=? AND (start+end)/2>=? AND (start+end)/2<?",(source_id,a,b))
            self.conn.executemany("""INSERT OR REPLACE INTO monologues
                (id,source_id,start,end,density,speech_seconds,method,transcript,confidence,issues,needs_review,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",[
                (e['id'],source_id,e['start'],e['end'],e['density'],e['speech_seconds'],e['method'],
                 e['transcript'],json.dumps(e['confidence'],ensure_ascii=False),
                 json.dumps(e['issues'],ensure_ascii=False),int(e['needs_review']),timestamp()) for e in episodes])

    def monologues(self, source_id:str) -> list[dict]:
        with self.lock:
            rows=[dict(r) for r in self.conn.execute('SELECT * FROM monologues WHERE source_id=? ORDER BY start',(source_id,))]
        for row in rows:
            row['confidence']=json.loads(row['confidence'])
            row['issues']=json.loads(row['issues'])
            row['needs_review']=bool(row['needs_review'])
            row['duration']=max(0.,row['end']-row['start'])
        return rows

    def decision(self, source_id:str, kind:str, item_id:str, decision:str, note:str='') -> None:
        if kind not in {'highlight','monologue'} or decision not in {'approved','rejected','pending'}:
            raise ValueError('Неверное редакторское решение.')
        if len(note)>1000:raise ValueError('Комментарий слишком длинный.')
        with self.lock,self.conn:
            if kind=='monologue':
                found=self.conn.execute('SELECT 1 FROM monologues WHERE source_id=? AND id=?',(source_id,item_id)).fetchone()
            else:
                found=self.conn.execute('SELECT 1 FROM highlights WHERE source_id=? AND id=?',(source_id,item_id)).fetchone()
            if not found:raise ValueError('Эпизод не существует или принадлежит другому источнику.')
            self.conn.execute("""INSERT INTO review_decisions(source_id,kind,item_id,decision,note,updated_at)
                VALUES(?,?,?,?,?,?) ON CONFLICT(source_id,kind,item_id) DO UPDATE SET
                decision=excluded.decision,note=excluded.note,updated_at=excluded.updated_at""",
                (source_id,kind,item_id,decision,note,timestamp()))

    def review_decisions(self, source_id:str) -> dict:
        with self.lock:
            rows=self.conn.execute('SELECT kind,item_id,decision,note,updated_at FROM review_decisions WHERE source_id=?',(source_id,)).fetchall()
        return {(r['kind'],r['item_id']):dict(r) for r in rows}

    def curated_highlights(self, source_id:str, *, only_approved:bool=False, interval=None, limit=200) -> list[dict]:
        decisions=self.review_decisions(source_id)
        result=[]
        for clip in self.highlights(source_id,-1,interval=interval):
            state=decisions.get(('highlight',clip['id']),{}).get('decision','pending')
            if state=='rejected' or (only_approved and state!='approved'):continue
            result.append(clip)
            if len(result)>=limit:break
        return result

    def save_settings(self, value: dict) -> dict:
        with self.lock:
            merged={**self.settings,**value}
            if 'output_dir' in value:
                merged['output_dir_mode']='portable' if Path(value['output_dir']).expanduser().resolve()==self.default_export_dir else 'custom'
            checked = validate_settings(merged)
            atomic_write_json(self.settings_path, checked)
            self.settings = checked
        return checked

    def close(self) -> None:
        with self.lock: self.conn.close()

    def save_export(self, source_id: str, job_id: str, kind: str, title: str, path: Path) -> str:
        from .core import new_id
        resolved=str(path.resolve())
        with self.lock,self.conn:
            found=self.conn.execute('SELECT id FROM exports WHERE source_id=? AND job_id=? AND kind=? AND path=? ORDER BY created_at,rowid LIMIT 1',
                                    (source_id,job_id,kind,resolved)).fetchone()
            if found:
                self.conn.execute('UPDATE exports SET title=? WHERE id=?',(title,found['id']))
                return found['id']
            ident=new_id()
            self.conn.execute('INSERT INTO exports(id,source_id,job_id,kind,title,path,created_at) VALUES(?,?,?,?,?,?,?)',
                              (ident,source_id,job_id,kind,title,resolved,timestamp()))
        return ident

    def exports(self, source_id: str | None=None) -> list[dict]:
        with self.lock:
            if source_id:
                rows=self.conn.execute('SELECT * FROM exports WHERE source_id=? AND rowid IN (SELECT MIN(rowid) FROM exports GROUP BY source_id,job_id,kind,path) ORDER BY created_at DESC,rowid DESC LIMIT 250',(source_id,)).fetchall()
            else:
                rows=self.conn.execute('SELECT * FROM exports WHERE rowid IN (SELECT MIN(rowid) FROM exports GROUP BY source_id,job_id,kind,path) ORDER BY created_at DESC,rowid DESC LIMIT 250').fetchall()
            return [dict(row) for row in rows]

    def get_export(self, ident: str) -> dict | None:
        with self.lock:
            row=self.conn.execute('SELECT * FROM exports WHERE id=?',(ident,)).fetchone()
            return dict(row) if row else None

    def get_asr_cache(self, cache_key: str) -> dict | None:
        with self.lock:
            row=self.conn.execute('SELECT * FROM asr_cache WHERE cache_key=?',(cache_key,)).fetchone()
        if not row:return None
        value=dict(row)
        try:value['segments']=json.loads(value.get('segments') or '[]')
        except (ValueError,TypeError):return None
        return value

    def save_asr_cache(self, cache_key: str, source_id: str, start: float, end: float,
                       model: str, language: str, detected_language: str, segments: list[dict]) -> None:
        payload=json.dumps(segments,ensure_ascii=False,separators=(',',':'))
        with self.lock, self.conn:
            self.conn.execute('''INSERT INTO asr_cache(cache_key,source_id,range_start,range_end,model,language,
                detected_language,segments,created_at) VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(cache_key) DO UPDATE SET detected_language=excluded.detected_language,
                segments=excluded.segments,created_at=excluded.created_at''',
                (cache_key,source_id,float(start),float(end),str(model),str(language),
                 str(detected_language),payload,timestamp()))
            self.conn.execute('''DELETE FROM asr_cache WHERE cache_key IN (
                SELECT cache_key FROM asr_cache ORDER BY created_at DESC LIMIT -1 OFFSET 5000)''')
