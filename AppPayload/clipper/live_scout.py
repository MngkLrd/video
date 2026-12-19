"""Low-cost live stream observation: audio/chat/visual signals, no live ASR or LLM.

The browser captures exactly one user-selected tab/window via getDisplayMedia and
sends only coarse metrics plus optional chat-region snapshots to this loopback app.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import re
import sqlite3
import statistics
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clamp(value: Any, low: float, high: float, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return max(low, min(high, number))


def _normalise_text(value: str) -> str:
    value = value.casefold().strip()
    value = re.sub(r"https?://\S+", "", value)
    value = re.sub(r"[^\w\u0400-\u04ff]+", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip()


class LiveScoutManager:
    """Persistent session/event store and lightweight signal fusion."""

    def __init__(self, data_dir: Path):
        self.root = Path(data_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.root / "live_scout.sqlite3", check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS live_sessions (
            id TEXT PRIMARY KEY, channel TEXT NOT NULL DEFAULT '', profile TEXT NOT NULL,
            capture_surface TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
            started_at TEXT NOT NULL, ended_at TEXT NOT NULL DEFAULT '',
            last_elapsed REAL NOT NULL DEFAULT 0, metrics_count INTEGER NOT NULL DEFAULT 0,
            chat_messages INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
            vod_source_id TEXT NOT NULL DEFAULT '', alignment_json TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS live_events (
            id TEXT PRIMARY KEY, session_id TEXT NOT NULL, start_sec REAL NOT NULL,
            end_sec REAL NOT NULL, score REAL NOT NULL, priority TEXT NOT NULL,
            kind TEXT NOT NULL, status TEXT NOT NULL, evidence TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            FOREIGN KEY(session_id) REFERENCES live_sessions(id)
        );
        CREATE INDEX IF NOT EXISTS live_events_session_start ON live_events(session_id,start_sec);
        CREATE TABLE IF NOT EXISTS live_signal_state (
            session_id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL,
            FOREIGN KEY(session_id) REFERENCES live_sessions(id)
        );
        CREATE TABLE IF NOT EXISTS live_buckets (
            session_id TEXT NOT NULL, bucket INTEGER NOT NULL,
            audio_rms REAL NOT NULL DEFAULT 0, audio_peak REAL NOT NULL DEFAULT 0,
            voice_ratio REAL NOT NULL DEFAULT 0, speech_like REAL NOT NULL DEFAULT 0,
            visual_change REAL NOT NULL DEFAULT 0, chat_new INTEGER NOT NULL DEFAULT 0,
            chat_unique INTEGER NOT NULL DEFAULT 0, samples INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(session_id,bucket)
        );
        """)
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS live_audio_fingerprints (
            session_id TEXT NOT NULL, tick_index INTEGER NOT NULL,
            elapsed_seconds REAL NOT NULL, descriptor TEXT NOT NULL,
            quality REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
            PRIMARY KEY(session_id,tick_index),
            FOREIGN KEY(session_id) REFERENCES live_sessions(id)
        );
        CREATE INDEX IF NOT EXISTS live_audio_fingerprints_session_elapsed
            ON live_audio_fingerprints(session_id,elapsed_seconds);
        """)
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(live_sessions)")}
        if "vod_url" not in columns:
            self.conn.execute("ALTER TABLE live_sessions ADD COLUMN vod_url TEXT NOT NULL DEFAULT ''")
        if "capture_started_at" not in columns:
            self.conn.execute("ALTER TABLE live_sessions ADD COLUMN capture_started_at TEXT NOT NULL DEFAULT ''")
        if "capture_tab_title" not in columns:
            self.conn.execute("ALTER TABLE live_sessions ADD COLUMN capture_tab_title TEXT NOT NULL DEFAULT ''")
        if "vod_source_id" not in columns:
            self.conn.execute("ALTER TABLE live_sessions ADD COLUMN vod_source_id TEXT NOT NULL DEFAULT ''")
        if "alignment_json" not in columns:
            self.conn.execute("ALTER TABLE live_sessions ADD COLUMN alignment_json TEXT NOT NULL DEFAULT ''")
        self.conn.execute("UPDATE live_sessions SET status='interrupted', error='Приложение было закрыто во время наблюдения' WHERE status='capturing'")
        self.conn.commit()
        self._runtime: dict[str, dict[str, Any]] = {}
        self._ocr = None
        self._ocr_error = ""
        self._ocr_lock = threading.Lock()

    def close(self) -> None:
        with self.lock:
            self.conn.commit()
            self.conn.close()

    def _ocr_installed(self) -> bool:
        if self._ocr_error:
            return False
        try:
            import importlib.util
            return (importlib.util.find_spec("rapidocr") is not None or
                    importlib.util.find_spec("rapidocr_onnxruntime") is not None)
        except (ImportError, ValueError):
            return self._ocr is not None

    def capabilities(self) -> dict:
        # Do not load OCR models merely by opening the Live Scout page. The
        # runtime is initialized lazily only when a chat ROI frame arrives.
        return {"capture": True, "audio_metrics": True,
                "chat_ocr": self._ocr_installed(),
                "chat_ocr_error": self._ocr_error,
                "live_asr": False, "live_llm": False}

    def _get_ocr(self):
        if self._ocr is not None:
            return self._ocr
        if self._ocr_error:
            return None
        with self._ocr_lock:
            if self._ocr is not None:
                return self._ocr
            if self._ocr_error:
                return None
            try:
                try:
                    from rapidocr import RapidOCR  # current package
                except ImportError:
                    from rapidocr_onnxruntime import RapidOCR  # compatibility package
                self._ocr = RapidOCR()
                return self._ocr
            except Exception as exc:  # optional capability must not break audio monitoring
                self._ocr_error = f"OCR не установлен или не загрузился: {type(exc).__name__}"
                return None

    def start(self, channel: str = "", profile: str = "universal", capture_surface: str = "unknown") -> dict:
        if profile not in {"universal", "gaming", "talk", "podcast"}:
            raise ValueError("Неизвестный профиль Live Scout.")
        channel = str(channel or "").strip().lstrip("@")[:64]
        if channel and not re.fullmatch(r"[A-Za-z0-9_]{1,25}", channel):
            raise ValueError("Укажи логин Twitch-канала без URL.")
        if capture_surface not in {"browser", "window", "unknown"}:
            raise ValueError("Live Scout принимает только вкладку браузера или отдельное окно.")
        ident = uuid.uuid4().hex[:12]
        now = _utc()
        with self.lock, self.conn:
            self.conn.execute("UPDATE live_sessions SET status='interrupted',ended_at=?,error=? WHERE status='capturing'",
                              (now, "Заменена новой сессией Live Scout"))
            self._runtime.clear()
            self.conn.execute("INSERT INTO live_sessions(id,channel,profile,capture_surface,status,started_at) VALUES(?,?,?,?,?,?)",
                              (ident, channel, profile, capture_surface, "capturing", now))
        self._runtime[ident] = {
            "metrics": deque(maxlen=240), "chat": deque(maxlen=1800),
            "seen_chat": {}, "last_event_end": -1.0, "last_speech_run": 0,
            "speech_active": False, "last_signals": {},
            "last_elapsed": -1.0, "last_seen_monotonic": time.monotonic(),
            "capture_started_monotonic": None, "last_telemetry_monotonic": None,
            "last_telemetry_at": "", "last_fingerprint_monotonic": None,
        }
        return self.get_session(ident)

    def capture_started(self, session_id: str, tab_title: str = "Twitch") -> dict:
        """Record the actual moment the extension starts capturing the selected tab."""
        now = _utc()
        runtime = self._runtime.get(session_id)
        if runtime is None:
            raise ValueError("Сессия Live Scout не активна. Сначала запусти её в основном приложении.")
        with self.lock, self.conn:
            cur = self.conn.execute("""UPDATE live_sessions SET started_at=?,capture_started_at=?,capture_tab_title=?,
                capture_surface='browser',status='capturing',ended_at='',last_elapsed=0,
                metrics_count=0,chat_messages=0,error='' WHERE id=? AND status='capturing'""",
                (now, now, str(tab_title or 'Twitch')[:180], session_id))
            if cur.rowcount == 0:
                raise ValueError("Сессия Live Scout уже остановлена.")
            self.conn.execute("DELETE FROM live_audio_fingerprints WHERE session_id=?", (session_id,))
        runtime["metrics"].clear()
        runtime["chat"].clear()
        runtime["seen_chat"].clear()
        runtime["last_event_end"] = -1.0
        runtime["last_speech_run"] = 0
        runtime["speech_active"] = False
        runtime["last_signals"] = {}
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM live_signal_state WHERE session_id=?", (session_id,))
        runtime["last_elapsed"] = -1.0
        runtime["last_seen_monotonic"] = time.monotonic()
        runtime["capture_started_monotonic"] = runtime["last_seen_monotonic"]
        runtime["last_telemetry_monotonic"] = None
        runtime["last_telemetry_at"] = ""
        runtime["last_fingerprint_monotonic"] = None
        return self.get_session(session_id)

    def active_session(self) -> dict | None:
        self._expire_stale()
        with self.lock:
            row = self.conn.execute("SELECT * FROM live_sessions WHERE status='capturing' ORDER BY started_at DESC LIMIT 1").fetchone()
        if not row:
            return None
        value = dict(row)
        raw_alignment = value.get('alignment_json') or ''
        try:
            value['alignment'] = json.loads(raw_alignment) if raw_alignment else None
        except (TypeError, ValueError):
            value['alignment'] = None
        return value

    def stop(self, session_id: str) -> dict:
        with self.lock, self.conn:
            cur = self.conn.execute("UPDATE live_sessions SET status='stopped',ended_at=? WHERE id=? AND status='capturing'",
                                    (_utc(), session_id))
            if cur.rowcount == 0:
                row = self.conn.execute("SELECT id,status FROM live_sessions WHERE id=?", (session_id,)).fetchone()
                if not row:
                    raise ValueError("Сессия Live Scout не найдена.")
        self._runtime.pop(session_id, None)
        return self.get_session(session_id)

    def add_manual_marker(self, session_id: str, note: str = "", *,
                          pre_roll_seconds: float = 25.0,
                          post_roll_seconds: float = 30.0) -> dict:
        """Add a human-confirmed moment with surrounding context to recover later."""
        runtime = self._runtime.get(str(session_id or ""))
        session = self.get_session(session_id)
        if not session or session.get("status") != "capturing" or runtime is None:
            raise ValueError("Ручные отметки доступны только во время активного Live Scout.")
        elapsed = float(runtime.get("last_elapsed", -1.0))
        last_metric = runtime.get("last_telemetry_monotonic")
        if elapsed < 0 or last_metric is None:
            raise ValueError("Пока не поступил первый сигнал. Подожди секунду и попробуй снова.")
        telemetry_age = max(0.0, time.monotonic() - float(last_metric))
        if telemetry_age > 10:
            raise ValueError("Телеметрия устарела. Проверь захват и дождись свежего сигнала перед отметкой.")
        elapsed += telemetry_age
        try:
            pre_roll = float(pre_roll_seconds)
            post_roll = float(post_roll_seconds)
        except (TypeError, ValueError):
            raise ValueError("Контекст до/после должен быть числом секунд.")
        if (not math.isfinite(pre_roll) or not math.isfinite(post_roll)
                or not 0 <= pre_roll <= 120 or not 0 <= post_roll <= 120):
            raise ValueError("Контекст до и после должен быть от 0 до 120 секунд.")
        clean_note = re.sub(r"\s+", " ", str(note or "")).strip()[:120]
        start = max(0.0, elapsed - pre_roll)
        end = elapsed + post_roll
        ident = uuid.uuid4().hex[:12]
        now = _utc()
        evidence = {
            "manual": True,
            "manual_note": clean_note,
            "marker_elapsed": round(elapsed, 3),
            "pre_roll_seconds": round(pre_roll, 1),
            "post_roll_seconds": round(post_roll, 1),
            "elapsed_seconds": round(elapsed, 3),
            "active_signals": 0,
            "score_breakdown": {"manual": 100.0},
        }
        with self.lock, self.conn:
            self.conn.execute("INSERT INTO live_events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (ident, session_id, start, end, 100.0, "high", "manual_marker",
                 "candidate", json.dumps(evidence, ensure_ascii=False), now, now))
        with self.lock:
            row = self.conn.execute("SELECT * FROM live_events WHERE id=?", (ident,)).fetchone()
        return self._event_dict(row)

    def attach_vod(self, session_id: str, url: str, source_id: str = '') -> dict:
        from .core import validate_twitch_vod
        cleaned = validate_twitch_vod(url)
        source_id = str(source_id or '')[:12]
        with self.lock, self.conn:
            cur = self.conn.execute("UPDATE live_sessions SET vod_url=?,vod_source_id=?,alignment_json='',error='' WHERE id=?",
                                    (cleaned, source_id, session_id))
            if cur.rowcount == 0:
                raise ValueError("Сессия Live Scout не найдена.")
        return self.get_session(session_id)

    def align_vod(self, session_id: str, vod_info: dict, *,
                  playback_delay_seconds: float = 15.0,
                  manual_offset_seconds: float | None = None) -> dict:
        """Build a cautious capture-clock -> VOD-time mapping.

        Automatic mapping uses Twitch's VOD recorded_at/publishedAt timestamp and
        a user-adjustable playback delay. It is an estimate, not frame-accurate sync.
        A manual offset means: VOD time (seconds) at the moment Live Scout started.
        """
        session = self.get_session(session_id)
        if not session:
            raise ValueError('Сессия Live Scout не найдена.')
        if session.get('status') == 'capturing':
            raise ValueError('Сначала останови Live Scout, затем привяжи архивный VOD.')
        if not session.get('vod_url'):
            raise ValueError('Сначала добавь ссылку на архивный Twitch VOD.')
        try:
            duration = float(vod_info.get('duration') or 0)
        except (TypeError, ValueError):
            duration = 0.0
        if not math.isfinite(duration) or not 3 <= duration <= 7 * 86400:
            raise ValueError('Не удалось получить корректную длительность VOD.')

        started = str(session.get('started_at') or '')
        try:
            capture_dt = datetime.fromisoformat(started.replace('Z', '+00:00'))
            if capture_dt.tzinfo is None:
                capture_dt = capture_dt.replace(tzinfo=timezone.utc)
            capture_epoch = capture_dt.timestamp()
        except (TypeError, ValueError, OverflowError):
            raise ValueError('Не удалось прочитать время начала Live Scout.')

        if manual_offset_seconds is not None:
            try:
                offset = float(manual_offset_seconds)
            except (TypeError, ValueError):
                raise ValueError('Ручное смещение должно быть числом секунд.')
            if not math.isfinite(offset) or not 0 <= offset <= duration:
                raise ValueError('Ручное смещение должно находиться внутри длительности VOD.')
            mode = 'manual'
            delay = None
            uncertainty = 0
        else:
            try:
                delay = float(playback_delay_seconds)
            except (TypeError, ValueError):
                raise ValueError('Некорректная задержка Twitch.')
            if not math.isfinite(delay) or not 0 <= delay <= 180:
                raise ValueError('Задержка Twitch должна быть от 0 до 180 секунд.')
            raw_start = vod_info.get('timestamp')
            try:
                vod_start_epoch = float(raw_start) if raw_start is not None else None
            except (TypeError, ValueError):
                vod_start_epoch = None
            if vod_start_epoch is None or not math.isfinite(vod_start_epoch) or vod_start_epoch <= 0:
                raise ValueError('Twitch не предоставил время начала VOD. Укажи ручное смещение: таймкод VOD в момент запуска Live Scout.')
            offset = capture_epoch - vod_start_epoch - delay
            if offset < -30 or offset > duration + 30:
                raise ValueError('Время начала эфира не совпало с длительностью VOD. Проверь архив или задай ручное смещение.')
            offset = max(0.0, min(duration, offset))
            mode = 'wallclock_estimate'
            uncertainty = 30

        last_elapsed = max(0.0, float(session.get('last_elapsed') or 0))
        if offset + last_elapsed > duration + 120:
            raise ValueError('Наблюдение выходит за пределы длительности VOD. Проверь задержку или ручное смещение.')
        vod_start_epoch = vod_info.get('timestamp')
        try:
            vod_start_iso = datetime.fromtimestamp(float(vod_start_epoch), timezone.utc).isoformat(timespec='seconds') if vod_start_epoch else ''
        except (TypeError, ValueError, OverflowError, OSError):
            vod_start_iso = ''
        alignment = {
            'mode': mode, 'offset_seconds': round(offset, 3),
            'playback_delay_seconds': round(delay, 3) if delay is not None else None,
            'uncertainty_seconds': uncertainty, 'vod_duration_seconds': round(duration, 3),
            'vod_title': str(vod_info.get('name') or '')[:150],
            'vod_id': str(vod_info.get('id') or ''),
            'vod_metadata_timestamp': vod_start_iso, 'capture_started_at': started,
            'last_capture_seconds': round(last_elapsed, 3),
            'note': ('Ручное смещение задано пользователем.' if mode == 'manual' else
                     'Оценка по Twitch VOD timestamp и заданной задержке воспроизведения; предполагается, что timestamp близок к началу архива, требуется проверка на реальном эфире.')
        }
        with self.lock, self.conn:
            self.conn.execute('UPDATE live_sessions SET alignment_json=? WHERE id=?',
                              (json.dumps(alignment, ensure_ascii=False), session_id))
        return alignment

    def recovery_ranges(self, session_id: str, *, min_score: float = 25,
                        max_total_seconds: float = 3600, max_segments: int = 100,
                        extra_handle_seconds: float = 5, merge_gap_seconds: float = 8,
                        event_ids: list[str] | None = None) -> list[dict]:
        session = self.get_session(session_id)
        if not session:
            raise ValueError('Сессия Live Scout не найдена.')
        if session.get('status') == 'capturing':
            raise ValueError('Сначала останови Live Scout.')
        alignment = session.get('alignment') or {}
        if not alignment:
            raise ValueError('Сначала сопоставь события с VOD.')
        duration = float(alignment.get('vod_duration_seconds') or 0)
        offset = float(alignment.get('offset_seconds') or 0)
        last_elapsed = max(0.0, float(session.get('last_elapsed') or 0))
        min_score = _clamp(min_score, 0, 100, 25)
        max_total_seconds = _clamp(max_total_seconds, 60, 21600, 3600)
        max_segments = int(_clamp(max_segments, 1, 250, 100))
        extra_handle_seconds = _clamp(extra_handle_seconds, 0, 30, 5)
        merge_gap_seconds = _clamp(merge_gap_seconds, 0, 60, 8)

        events = self.events(session_id)
        selected = None
        if event_ids is not None:
            if not isinstance(event_ids,list) or not event_ids or len(event_ids)>500 or any(not isinstance(i,str) for i in event_ids):
                raise ValueError('Выберите от 1 до 500 событий.')
            selected = set(event_ids)
            if not selected.issubset({e['id'] for e in events if e.get('status')=='candidate'}):
                raise ValueError('Некоторые события не принадлежат выбранной сессии или недоступны.')
        candidates = []
        for event in events:
            if event.get('status') != 'candidate' or (selected is not None and event['id'] not in selected):
                continue
            if selected is None and event.get('kind') != 'manual_marker' and float(event.get('score') or 0) < min_score:
                continue
            start_live = max(0.0, float(event['start_sec']) - extra_handle_seconds)
            if event.get('kind') == 'manual_marker':
                end_live = float(event['end_sec']) + extra_handle_seconds
            else:
                end_live = min(last_elapsed, float(event['end_sec']) + extra_handle_seconds)
            start = max(0.0, self._map_live_to_vod(alignment, start_live))
            end = min(duration, self._map_live_to_vod(alignment, end_live))
            if end - start < 3:
                continue
            candidates.append({'start': round(start, 3), 'end': round(end, 3),
                               'duration': round(end - start, 3),
                               'score': round(float(event['score']), 2),
                               'event_ids': [event['id']], 'event_count': 1})
        if not candidates:
            return []

        merged = []
        for item in sorted(candidates, key=lambda x: (x['start'], x['end'])):
            if merged and item['start'] <= merged[-1]['end'] + merge_gap_seconds:
                prev = merged[-1]
                prev['end'] = round(max(prev['end'], item['end']), 3)
                prev['duration'] = round(prev['end'] - prev['start'], 3)
                prev['score'] = max(prev['score'], item['score'])
                prev['event_ids'].extend(item['event_ids'])
                prev['event_count'] += item['event_count']
            else:
                merged.append(dict(item))

        # yt-dlp's section validator caps a single requested range at one hour.
        # Split longer merged monologues into bounded contiguous sections rather
        # than dropping them or silently falling back to a full-VOD download.
        bounded = []
        for item in merged:
            cursor = item['start']
            while item['end'] - cursor > 3500:
                bounded.append({'start': round(cursor, 3), 'end': round(cursor + 3500, 3),
                                'duration': 3500.0, 'score': item['score'],
                                'event_ids': list(item['event_ids']),
                                'event_count': item['event_count']})
                cursor += 3500
            if item['end'] - cursor >= 3:
                bounded.append({'start': round(cursor, 3), 'end': item['end'],
                                'duration': round(item['end'] - cursor, 3),
                                'score': item['score'], 'event_ids': list(item['event_ids']),
                                'event_count': item['event_count']})

        chosen = []
        used_seconds = 0.0
        for item in sorted(bounded, key=lambda x: (-x['score'], x['start'])):
            if len(chosen) >= max_segments:
                break
            if used_seconds + item['duration'] > max_total_seconds:
                continue
            chosen.append(item)
            used_seconds += item['duration']
        return sorted(chosen, key=lambda x: x['start'])

    def ingest_fingerprints(self, payload: dict) -> dict:
        """Persist a small idempotent batch of normalized audio descriptors."""
        session_id = str(payload.get("session_id") or "")
        if not re.fullmatch(r"[a-f0-9]{12}", session_id):
            raise ValueError("Некорректная сессия аудиоотпечатков.")
        rows = payload.get("fingerprints")
        if not isinstance(rows, list) or not rows or len(rows) > 12:
            raise ValueError("Пакет аудиоотпечатков должен содержать от 1 до 12 точек.")
        session = self.get_session(session_id)
        if not session or session.get("status") != "capturing":
            raise ValueError("Сессия Live Scout не активна.")
        prepared = []
        seen_ticks = set()
        for item in rows:
            if not isinstance(item, dict):
                raise ValueError("Некорректная точка аудиоотпечатка.")
            try:
                elapsed = float(item.get("elapsed_seconds"))
                quality = float(item.get("quality"))
                vector = [float(x) for x in item.get("vector", [])]
            except (TypeError, ValueError):
                raise ValueError("Аудиоотпечаток содержит нечисловые значения.")
            if not math.isfinite(elapsed) or elapsed < 0 or elapsed > 7 * 86400:
                raise ValueError("Некорректное время аудиоотпечатка.")
            if not math.isfinite(quality) or not 0 <= quality <= 1:
                raise ValueError("Некорректное качество аудиоотпечатка.")
            if len(vector) != 16 or not all(math.isfinite(x) and -1.01 <= x <= 1.01 for x in vector):
                raise ValueError("Аудиоотпечаток должен содержать 16 конечных значений.")
            mean = sum(vector) / 16.0
            centered = [x - mean for x in vector]
            norm = math.sqrt(sum(x * x for x in centered))
            if not 0.5 <= norm <= 1.5:
                raise ValueError("Аудиоотпечаток не нормализован или не содержит спектральной информации.")
            normalized = [round(x / norm, 7) for x in centered]
            tick = int(round(elapsed / 0.5))
            if tick in seen_ticks:
                continue
            seen_ticks.add(tick)
            prepared.append((session_id, tick, tick * 0.5,
                             json.dumps(normalized, separators=(",", ":")),
                             quality, _utc()))
        if not prepared:
            return {"ok": True, "accepted": 0, "total": self.fingerprint_summary(session_id)["count"]}
        with self.lock, self.conn:
            cur = self.conn.executemany("""INSERT OR IGNORE INTO live_audio_fingerprints
                (session_id,tick_index,elapsed_seconds,descriptor,quality,created_at)
                VALUES(?,?,?,?,?,?)""", prepared)
            accepted = cur.rowcount if cur.rowcount >= 0 else 0
            self.conn.execute("UPDATE live_sessions SET last_elapsed=MAX(last_elapsed,?) WHERE id=?",
                              (max(x[2] for x in prepared), session_id))
        runtime = self._runtime.get(session_id)
        if runtime is not None and accepted:
            runtime["last_fingerprint_monotonic"] = time.monotonic()
        return {"ok": True, "accepted": accepted,
                "total": self.fingerprint_summary(session_id)["count"]}

    def fingerprint_rows(self, session_id: str) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("""SELECT tick_index,elapsed_seconds,descriptor,quality
                FROM live_audio_fingerprints WHERE session_id=? ORDER BY tick_index""",
                (session_id,)).fetchall()
        result = []
        for row in rows:
            try:
                vector = json.loads(row["descriptor"])
                if not isinstance(vector, list) or len(vector) != 16:
                    continue
                result.append({"tick_index": int(row["tick_index"]),
                               "elapsed_seconds": float(row["elapsed_seconds"]),
                               "vector": vector, "quality": float(row["quality"])})
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
        return result

    def fingerprint_summary(self, session_id: str) -> dict:
        with self.lock:
            row = self.conn.execute("""SELECT COUNT(*) AS count,
                SUM(CASE WHEN quality>=0.002 THEN 1 ELSE 0 END) AS usable,
                MIN(elapsed_seconds) AS first_seconds, MAX(elapsed_seconds) AS last_seconds
                FROM live_audio_fingerprints WHERE session_id=?""", (session_id,)).fetchone()
        count = int(row["count"] or 0)
        usable = int(row["usable"] or 0)
        return {"count": count, "usable_count": usable,
                "first_seconds": round(float(row["first_seconds"] or 0), 3),
                "last_seconds": round(float(row["last_seconds"] or 0), 3),
                "coverage": round(usable / count, 3) if count else 0.0,
                "available": count >= 36 and usable >= 29}

    def apply_fingerprint_alignment(self, session_id: str, fit: dict) -> dict:
        """Commit a successful audio time map without destroying the prior estimate."""
        session = self.get_session(session_id)
        if not session:
            raise ValueError("Сессия Live Scout не найдена.")
        if session.get("status") == "capturing":
            raise ValueError("Сначала останови Live Scout.")
        alignment = dict(session.get("alignment") or {})
        if not alignment:
            raise ValueError("Сначала выполни первичное сопоставление с VOD.")
        anchors = fit.get("anchors") or []
        if not anchors:
            raise ValueError("Нет подтверждённых опорных точек.")
        slope = float(fit.get("slope", 1.0))
        offset = float(fit.get("offset_seconds", 0.0))
        duration = float(alignment.get("vod_duration_seconds") or 0)
        if not math.isfinite(slope) or not 0.97 <= slope <= 1.03:
            raise ValueError("Оценка временного дрейфа выходит за допустимые пределы.")
        if not math.isfinite(offset) or not math.isfinite(duration) or duration <= 0:
            raise ValueError("Некорректная карта времени.")
        previous_offset = float(alignment.get("offset_seconds") or 0)
        mapped_start = offset
        mapped_end = offset + slope * float(session.get("last_elapsed") or 0)
        if mapped_end < -30 or mapped_start > duration + 30 or mapped_end > duration + 180:
            raise ValueError("Аудиосовпадения не укладываются в длительность VOD. Исходная привязка сохранена.")
        sync = {
            "method": "spectral_audio_fingerprint",
            "slope": round(slope, 8),
            "offset_seconds": round(offset, 3),
            "drift_ppm": round(float(fit.get("drift_ppm") or 0), 1),
            "uncertainty_seconds": round(float(fit.get("uncertainty_seconds") or 0.5), 3),
            "previous_offset_seconds": round(previous_offset, 3),
            "anchors": anchors,
            "anchor_count": len(anchors),
            "updated_at": _utc(),
        }
        alignment["fingerprint_sync"] = sync
        alignment["offset_seconds"] = round(offset, 3)
        alignment["mode"] = "audio_fingerprint"
        alignment["uncertainty_seconds"] = sync["uncertainty_seconds"]
        alignment["note"] = (
            f"Аудиосинхронизация по {len(anchors)} опорным точкам; "
            f"оценённый дрейф {sync['drift_ppm']:+.0f} ppm. "
            "Точность требует проверки на реальном Twitch VOD."
        )
        with self.lock, self.conn:
            self.conn.execute("UPDATE live_sessions SET alignment_json=? WHERE id=?",
                              (json.dumps(alignment, ensure_ascii=False), session_id))
        return alignment

    @staticmethod
    def _map_live_to_vod(alignment: dict, live_seconds: float) -> float:
        sync = alignment.get("fingerprint_sync") or {}
        anchors = sorted(sync.get("anchors") or [], key=lambda x: float(x.get("live_seconds", 0)))
        if len(anchors) >= 2:
            points = [(float(x["live_seconds"]), float(x["vod_seconds"])) for x in anchors]
            if live_seconds <= points[0][0]:
                left, right = points[0], points[1]
            elif live_seconds >= points[-1][0]:
                left, right = points[-2], points[-1]
            else:
                left, right = points[0], points[-1]
                for i in range(len(points) - 1):
                    if points[i][0] <= live_seconds <= points[i + 1][0]:
                        left, right = points[i], points[i + 1]
                        break
            span = right[0] - left[0]
            slope = (right[1] - left[1]) / span if span > 0 else 1.0
            return left[1] + (live_seconds - left[0]) * slope
        if len(anchors) == 1:
            return float(anchors[0]["vod_seconds"]) + (
                live_seconds - float(anchors[0]["live_seconds"]))
        if sync:
            return float(sync.get("offset_seconds", alignment.get("offset_seconds", 0))) + (
                live_seconds * float(sync.get("slope", 1.0)))
        return float(alignment.get("offset_seconds") or 0) + live_seconds

    def aligned_chat_peaks(self, source_id: str) -> list[list[float]]:
        """Return coarse chat bursts for an explicitly matched VOD, never OCR text.

        Events can merge over many minutes. Use the original five-second
        counters instead, with a local baseline and a distinct-user guard.
        A rough wall-clock match is insufficient for a short reaction.
        """
        if not source_id:
            return []
        with self.lock:
            sessions = self.conn.execute(
                """SELECT id,alignment_json FROM live_sessions WHERE vod_source_id=?
                   AND status='stopped' AND chat_messages>=4 AND alignment_json!=''""",
                (source_id,)).fetchall()
        peaks = {}
        for session in sessions:
            try:
                align = json.loads(session['alignment_json'])
                if not isinstance(align, dict) or align.get('mode') not in ('manual', 'audio_fingerprint'):
                    continue
                if not 0 <= float(align.get('uncertainty_seconds', 30)) <= 2.5:
                    continue
                duration = float(align['vod_duration_seconds'])
                with self.lock:
                    rows = self.conn.execute(
                        """SELECT bucket,chat_new,chat_unique FROM live_buckets
                           WHERE session_id=? ORDER BY bucket""", (session['id'],)).fetchall()
                history = {}
                for bucket, messages, users in rows:
                    history[bucket] = messages
                    if messages < 4 or users < 3:
                        continue
                    prior = [history[i] for i in range(bucket-12, bucket) if i in history]
                    if len(prior) < 3:
                        continue
                    ratio = messages / max(1.5, statistics.median(prior))
                    if ratio < 2:
                        continue
                    # Bucket midpoint minus an estimated 3 s for viewers to
                    # respond. Playback delay is already in the VOD mapping.
                    t = self._map_live_to_vod(align, bucket*5 - .5)
                    if 0 <= t < duration:
                        second = round(t, 2)
                        peaks[second] = max(peaks.get(second, 0), round(min(1., ratio/4), 3))
            except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
                # Ignore a stale/incomplete alignment instead of losing the VOD.
                continue
        return [[t, peaks[t]] for t in sorted(peaks)]

    def _ocr_lines(self, image_b64: str) -> list[str]:
        if not image_b64:
            return []
        engine = self._get_ocr()
        if engine is None:
            return []
        try:
            from PIL import Image
            import numpy as np
            raw = image_b64.split(",", 1)[-1]
            if len(raw) > 500_000:
                return []
            image = Image.open(io.BytesIO(base64.b64decode(raw, validate=True))).convert("RGB")
            image.thumbnail((720, 900))
            result = engine(np.asarray(image))
            # RapidOCR 3.x returns an object with txts/scores; 1.x returned
            # ([(box, text, score), ...], elapsed).
            if hasattr(result, "txts"):
                texts = list(getattr(result, "txts", None) or [])
                scores = list(getattr(result, "scores", None) or [])
                return [str(t).strip()[:240] for i, t in enumerate(texts)
                        if str(t).strip() and (i >= len(scores) or float(scores[i]) >= 0.45)][:80]
            if isinstance(result, tuple):
                result = result[0]
            lines = []
            for item in result or []:
                if len(item) >= 3 and float(item[2]) >= 0.45:
                    text = str(item[1]).strip()
                    if len(text) >= 2:
                        lines.append(text[:240])
            return lines[:80]
        except Exception:
            return []

    def ingest(self, payload: dict) -> dict:
        """Fuse cheap live signals into timestamped candidates.

        The live path deliberately avoids ASR/LLM. Speech confidence is a lightweight
        heuristic supplied by the browser; this method applies temporal smoothing,
        per-stream baselines and cross-signal scoring.
        """
        session_id = str(payload.get("session_id", ""))
        runtime = self._runtime.get(session_id)
        if runtime is None:
            raise ValueError("Сессия не активна. Перезапусти Live Scout.")
        elapsed = _clamp(payload.get("elapsed_seconds"), 0, 7 * 24 * 3600)
        if elapsed < runtime["last_elapsed"]:
            raise ValueError("Временная шкала Live Scout пошла назад.")
        runtime["last_elapsed"] = elapsed
        runtime["last_seen_monotonic"] = time.monotonic()
        runtime["last_telemetry_monotonic"] = runtime["last_seen_monotonic"]
        runtime["last_telemetry_at"] = _utc()

        rms = _clamp(payload.get("audio_rms"), 0, 1)
        peak = _clamp(payload.get("audio_peak"), 0, 1)
        voice_ratio = _clamp(payload.get("voice_band_ratio"), 0, 1)
        visual_change = _clamp(payload.get("visual_change"), 0, 1)
        speech_like_input = bool(payload.get("speech_like"))
        confidence_raw = payload.get("speech_confidence")
        speech_confidence = _clamp(confidence_raw, 0, 1, 1.0 if speech_like_input else 0.0)

        # Hysteresis prevents speech state from flickering on individual samples.
        was_speaking = bool(runtime.get("speech_active"))
        if speech_confidence >= 0.58:
            speech_active = True
        elif speech_confidence <= 0.24:
            speech_active = False
        else:
            speech_active = was_speaking
        runtime["speech_active"] = speech_active
        metric = {"t": elapsed, "rms": rms, "peak": peak, "voice": voice_ratio,
                  "speech": speech_active, "speech_confidence": speech_confidence,
                  "visual": visual_change}
        runtime["metrics"].append(metric)

        # OCR lines are deduplicated across repeated frames. Keep actual usernames
        # separate from unique text lines: unique messages are not unique people.
        new_chat = 0
        lines = self._ocr_lines(str(payload.get("chat_frame", "")))
        now_mono = time.monotonic()
        seen = runtime["seen_chat"]
        for line in lines:
            norm = _normalise_text(line)
            if len(norm) < 3:
                continue
            digest = hashlib.sha1(norm.encode("utf-8")).hexdigest()
            old = seen.get(digest)
            if old is not None and now_mono - old < 7:
                continue
            seen[digest] = now_mono
            new_chat += 1
            match = re.match(r'^\s*([A-Za-z0-9_]{2,25})\s*:\s*(.*)$', line)
            user = match.group(1).casefold() if match else ''
            message = _normalise_text(match.group(2) if match else line)
            message_hash = hashlib.sha1(message.encode("utf-8")).hexdigest()
            runtime["chat"].append({"t": elapsed, "hash": digest,
                                    "message_hash": message_hash, "user": user})
        for digest, seen_at in list(seen.items()):
            if now_mono - seen_at > 20:
                seen.pop(digest, None)

        recent_chat = [m for m in runtime["chat"] if 0 <= elapsed - m["t"] <= 15]
        recent_chat_5 = [m for m in runtime["chat"] if 0 <= elapsed - m["t"] <= 5]
        chat_count = len(recent_chat)
        named_users = {m["user"] for m in recent_chat if m.get("user")}
        chat_unique = len(named_users)
        named_count = sum(1 for m in recent_chat if m.get("user"))
        user_coverage = named_count / chat_count if chat_count else 0.0
        message_hashes = [m["message_hash"] for m in recent_chat]
        distinct_messages = len(set(message_hashes))
        repetition_ratio = (1.0 - distinct_messages / len(message_hashes)) if message_hashes else 0.0
        chat_rate_per_min = chat_count * 4.0
        chat_rate_5s = len(recent_chat_5) * 12.0

        # Build prior non-overlapping 15-second windows, excluding the current one.
        prior_chat_windows = []
        for age in (15, 30, 45, 60, 75, 90):
            window_end = elapsed - age
            if window_end < 15.0:
                continue
            window_start = window_end - 15.0
            prior_chat_windows.append(sum(1 for m in runtime["chat"]
                                          if window_start < m["t"] <= window_end))
        chat_baseline = statistics.median(prior_chat_windows) if prior_chat_windows else 0.0
        chat_relative = chat_count / max(2.0, chat_baseline)
        enough_chat_identity = chat_unique >= 3 or (chat_count >= 8 and repetition_ratio < 0.35)
        chat_burst = (chat_count >= 4 and chat_relative >= 1.8 and enough_chat_identity
                      and repetition_ratio < 0.80)
        chat_burst_strength = _clamp((chat_relative - 1.0) / 3.0, 0, 1)

        metrics = list(runtime["metrics"])
        previous = metrics[:-1]
        previous_rms = [m["rms"] for m in previous[-60:] if m["rms"] > 0.001]
        baseline_rms = statistics.median(previous_rms) if len(previous_rms) >= 8 else 0.006
        deviations = [abs(x - baseline_rms) for x in previous_rms]
        mad = statistics.median(deviations) if deviations else 0.0
        robust_sigma = max(0.0015, mad * 1.4826, baseline_rms * 0.30)
        loudness_ratio = rms / max(0.0015, baseline_rms)
        loudness_z = (rms - baseline_rms) / robust_sigma
        loudness_spike = (len(previous_rms) >= 8
                          and rms > max(0.006, baseline_rms * 2.0)
                          and peak > max(0.018, rms * 1.55)
                          and loudness_z >= 2.0)

        # Speech run is based on the smoothed state, not one raw noisy sample.
        speech_run = 0.0
        previous_t = None
        for m in reversed(metrics):
            if not m["speech"]:
                break
            if previous_t is None:
                speech_run = 1.0
            else:
                gap = previous_t - m["t"]
                if gap > 2.5:
                    break
                speech_run += max(0.1, gap)
            previous_t = m["t"]
        runtime["last_speech_run"] = speech_run

        def speech_density(window: float) -> float:
            recent = [m for m in metrics if 0 <= elapsed - m["t"] <= window]
            # Do not interpret one startup sample as 100% speech density. Require
            # enough temporal coverage before using a rolling-window ratio.
            minimum_samples = min(8, max(5, int(window * 0.25)))
            if len(recent) < minimum_samples:
                return 0.0
            observed_seconds = max(1.0, recent[-1]["t"] - recent[0]["t"] + 1.0)
            coverage = min(1.0, observed_seconds / window)
            return (sum(1 for m in recent if m["speech"]) / len(recent)) * coverage

        speech_density_15 = speech_density(15)
        speech_density_30 = speech_density(30)
        speech_density_60 = speech_density(60)
        long_speech = speech_run >= 25
        speech_signal = ((speech_active and voice_ratio >= 0.30)
                         or speech_density_15 >= 0.35 or speech_run >= 8)

        previous_visual = [m["visual"] for m in previous[-30:]]
        visual_baseline = statistics.median(previous_visual) if previous_visual else 0.0
        visual_threshold = max(0.18, visual_baseline * 1.75)
        visual_event = visual_change >= visual_threshold

        # Explainable score components. Loudness or visual motion alone are weak
        # evidence; calm long-form speech and chat-only bursts remain discoverable.
        chat_score = 0.0
        if chat_burst:
            chat_score = 40.0 + 5.0 * chat_burst_strength
        elif chat_count >= 3 and (chat_unique >= 2 or repetition_ratio < 0.25):
            chat_score = min(22.0, 5.0 * chat_count)
        chat_score *= (1.0 - min(0.55, repetition_ratio * 0.55))
        if user_coverage < 0.5:
            chat_score *= 0.85

        speech_score = max(24.0 if long_speech else 0.0,
                           min(30.0, speech_density_30 * 24.0),
                           min(28.0, speech_run / 60.0 * 28.0))
        audio_score = 20.0 if loudness_spike else 0.0
        visual_score = 10.0 if visual_event else 0.0
        synergy_score = 0.0
        if chat_burst and speech_signal:
            synergy_score += 16.0
        if chat_burst and loudness_spike:
            synergy_score += 9.0
        if speech_signal and visual_event:
            synergy_score += 5.0
        score = chat_score + speech_score + audio_score + visual_score + synergy_score
        profile = self._profile(session_id)
        profile_adjustment = 0.0
        if profile in {"talk", "podcast"} and long_speech:
            profile_adjustment += 8.0
        elif profile == "gaming" and visual_event and (chat_burst or loudness_spike):
            profile_adjustment += 8.0
        score = max(0.0, min(100.0, score + profile_adjustment))

        active_signals = sum((chat_burst, speech_signal, loudness_spike, visual_event))
        evidence = {
            "elapsed_seconds": round(elapsed, 2),
            "audio_rms": round(rms, 5), "audio_peak": round(peak, 5),
            "voice_band_ratio": round(voice_ratio, 3),
            "speech_confidence": round(speech_confidence, 3),
            "speech_active": speech_active,
            "speech_run_seconds": round(speech_run, 1),
            "speech_density_15": round(speech_density_15, 3),
            "speech_density_30": round(speech_density_30, 3),
            "speech_density_60": round(speech_density_60, 3),
            "loudness_spike": loudness_spike,
            "loudness_ratio": round(loudness_ratio, 2),
            "loudness_z": round(loudness_z, 2),
            "chat_new_messages": new_chat,
            "chat_messages_15s": chat_count,
            "chat_messages_5s": len(recent_chat_5),
            "chat_rate_per_min": round(chat_rate_per_min, 1),
            "chat_rate_5s_per_min": round(chat_rate_5s, 1),
            "chat_unique_users_15s": chat_unique,
            "chat_user_coverage": round(user_coverage, 3),
            "chat_repetition_ratio": round(repetition_ratio, 3),
            "chat_baseline_15s": round(chat_baseline, 2),
            "chat_relative_activity": round(chat_relative, 2),
            "chat_burst": chat_burst,
            "chat_burst_strength": round(chat_burst_strength, 3),
            "visual_change": round(visual_change, 3),
            "visual_baseline": round(visual_baseline, 3),
            "visual_event": visual_event,
            "active_signals": active_signals,
            "score_breakdown": {
                "chat": round(chat_score, 1), "speech": round(speech_score, 1),
                "loudness": round(audio_score, 1), "visual": round(visual_score, 1),
                "correlation": round(synergy_score, 1),
                "profile_adjustment": round(profile_adjustment, 1),
            },
        }
        event = None
        if score >= 35 or (long_speech and score >= 24) or (chat_burst and score >= 30):
            start = max(0.0, elapsed - (30.0 if long_speech else 25.0))
            end = elapsed + 35.0
            kind = ("chat_audio" if chat_burst and (speech_signal or loudness_spike) else
                    "long_monologue" if long_speech else
                    "chat_burst" if chat_burst else "audio_visual")
            event = self._upsert_event(session_id, start, end, score, evidence, kind)

        runtime["last_signals"] = evidence
        bucket = int(elapsed // 5)
        with self.lock, self.conn:
            self.conn.execute("""INSERT INTO live_buckets
              (session_id,bucket,audio_rms,audio_peak,voice_ratio,speech_like,visual_change,chat_new,chat_unique,samples)
              VALUES(?,?,?,?,?,?,?,?,?,1)
              ON CONFLICT(session_id,bucket) DO UPDATE SET
              audio_rms=(audio_rms*samples+excluded.audio_rms)/(samples+1),
              audio_peak=MAX(audio_peak,excluded.audio_peak),
              voice_ratio=(voice_ratio*samples+excluded.voice_ratio)/(samples+1),
              speech_like=MAX(speech_like,excluded.speech_like),
              visual_change=MAX(visual_change,excluded.visual_change),
              chat_new=chat_new+excluded.chat_new,chat_unique=MAX(chat_unique,excluded.chat_unique),samples=samples+1""",
              (session_id,bucket,rms,peak,voice_ratio,1 if speech_active else 0,visual_change,new_chat,len({m['user'] for m in recent_chat if m.get('user')})))
            self.conn.execute("UPDATE live_sessions SET last_elapsed=?,metrics_count=metrics_count+1,chat_messages=chat_messages+? WHERE id=?",
                              (elapsed,new_chat,session_id))
            self.conn.execute("""INSERT INTO live_signal_state(session_id,payload,updated_at) VALUES(?,?,?)
              ON CONFLICT(session_id) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at""",
              (session_id, json.dumps(evidence, ensure_ascii=False), _utc()))
        return {"ok": True, "elapsed_seconds": elapsed, "event": event,
                "signals": evidence, "ocr_available": self._ocr_installed()}

    def _profile(self, session_id: str) -> str:
        with self.lock:
            row = self.conn.execute("SELECT profile FROM live_sessions WHERE id=?", (session_id,)).fetchone()
        return row[0] if row else "universal"

    def _upsert_event(self, session_id: str, start: float, end: float, score: float,
                      evidence: dict, kind: str) -> dict:
        with self.lock, self.conn:
            row = self.conn.execute("""SELECT * FROM live_events WHERE session_id=? AND status='candidate'
              AND start_sec<=? AND end_sec>=? ORDER BY score DESC LIMIT 1""",
              (session_id, end, start - 8)).fetchone()
            now = _utc()
            if row:
                merged_evidence = json.loads(row["evidence"])
                numeric_max = {
                    "audio_peak", "speech_run_seconds", "speech_density_15", "speech_density_30",
                    "speech_density_60", "chat_messages_15s", "chat_messages_5s",
                    "chat_unique_users_15s", "chat_rate_per_min", "chat_rate_5s_per_min",
                    "chat_relative_activity", "chat_burst_strength", "loudness_ratio",
                    "loudness_z", "visual_change", "active_signals"
                }
                bool_or = {"loudness_spike", "chat_burst", "visual_event", "speech_active"}
                for key, value in evidence.items():
                    if key in numeric_max and isinstance(value, (int, float)):
                        old_value = merged_evidence.get(key, 0)
                        merged_evidence[key] = max(float(old_value or 0), float(value))
                    elif key in bool_or:
                        merged_evidence[key] = bool(merged_evidence.get(key)) or bool(value)
                    elif key == "score_breakdown" and isinstance(value, dict):
                        # Keep the component breakdown that belongs to the event's
                        # highest score, rather than combining peaks from different
                        # moments into a misleading synthetic score.
                        if float(score) >= float(row["score"] or 0):
                            merged_evidence[key] = dict(value)
                    else:
                        merged_evidence[key] = value
                observations = list(merged_evidence.get("observations") or [])
                observations.append({"t": evidence.get("elapsed_seconds"), "score": round(float(score), 1),
                                     "active_signals": evidence.get("active_signals", 0),
                                     "breakdown": dict(evidence.get("score_breakdown") or {})})
                merged_evidence["observations"] = observations[-12:]
                priority = "high" if score >= 70 else "medium" if score >= 45 else "low"
                self.conn.execute("""UPDATE live_events SET start_sec=MIN(start_sec,?),end_sec=MAX(end_sec,?),
                  priority=CASE WHEN ?>=score THEN ? ELSE priority END,
                  kind=CASE WHEN ?>=score THEN ? ELSE kind END,
                  score=MAX(score,?),evidence=?,updated_at=? WHERE id=?""",
                  (start,end,score,priority,score,kind,score,json.dumps(merged_evidence,ensure_ascii=False),now,row["id"]))
                ident = row["id"]
            else:
                ident = uuid.uuid4().hex[:12]
                self.conn.execute("INSERT INTO live_events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (ident,session_id,start,end,score,"high" if score>=70 else "medium" if score>=45 else "low",
                   kind,"candidate",json.dumps(evidence,ensure_ascii=False),now,now))
            result = self.conn.execute("SELECT * FROM live_events WHERE id=?",(ident,)).fetchone()
        return self._event_dict(result)

    @staticmethod
    def _event_dict(row: sqlite3.Row) -> dict:
        value = dict(row)
        value["evidence"] = json.loads(value["evidence"])
        return value

    def _expire_stale(self) -> None:
        now = time.monotonic()
        with self.lock:
            stale = []
            for sid, state in self._runtime.items():
                elapsed = now - state.get("last_seen_monotonic", now)
                with self.conn:
                    row = self.conn.execute(
                        "SELECT capture_started_at FROM live_sessions WHERE id=? AND status='capturing'", (sid,)
                    ).fetchone()
                if not row:
                    stale.append((sid, "Сессия Live Scout больше не активна"))
                    continue
                # The user may need time to sign in to Twitch in the managed
                # browser. An armed session gets a longer 30-minute window;
                # once capture starts, telemetry loss is detected after 90s.
                timeout = 90 if row["capture_started_at"] else 1800
                if elapsed > timeout:
                    reason = ("Потеряна связь с захватываемой вкладкой более чем на 90 секунд"
                              if row["capture_started_at"] else
                              "Не начат захват вкладки в течение 30 минут")
                    stale.append((sid, reason))
            if not stale:
                return
            with self.conn:
                for sid, reason in stale:
                    self.conn.execute("UPDATE live_sessions SET status='interrupted',ended_at=?,error=? WHERE id=? AND status='capturing'",
                                      (_utc(), reason, sid))
                    self._runtime.pop(sid, None)

    def get_session(self, session_id: str) -> dict | None:
        self._expire_stale()
        with self.lock:
            row = self.conn.execute("SELECT * FROM live_sessions WHERE id=?", (session_id,)).fetchone()
        if not row:
            return None
        value = dict(row)
        raw_alignment = value.get('alignment_json') or ''
        try:
            value['alignment'] = json.loads(raw_alignment) if raw_alignment else None
        except (TypeError, ValueError):
            value['alignment'] = None
        return value

    def sessions(self, limit: int = 20) -> list[dict]:
        self._expire_stale()
        with self.lock:
            rows = self.conn.execute("SELECT * FROM live_sessions ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def events(self, session_id: str) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM live_events WHERE session_id=? ORDER BY start_sec", (session_id,)).fetchall()
        return [self._event_dict(r) for r in rows]

    def metrics_summary(self, session_id: str) -> dict:
        with self.lock:
            row = self.conn.execute("""SELECT COUNT(*) buckets,COALESCE(MAX(chat_new),0) max_chat,
                COALESCE(MAX(audio_peak),0) max_peak,COALESCE(MAX(visual_change),0) max_visual
                FROM live_buckets WHERE session_id=?""", (session_id,)).fetchone()
            session = self.conn.execute("SELECT * FROM live_sessions WHERE id=?",(session_id,)).fetchone()
        if not session: return {}
        with self.lock:
            saved = self.conn.execute("SELECT payload,updated_at FROM live_signal_state WHERE session_id=?", (session_id,)).fetchone()
        latest = {}
        last_telemetry_at = ""
        if saved:
            last_telemetry_at = str(saved["updated_at"] or "")
            try:
                latest = json.loads(saved["payload"])
            except (TypeError, ValueError):
                latest = {}
        runtime = self._runtime.get(session_id)
        telemetry_age = None
        fingerprint_age = None
        if runtime is not None:
            now_mono = time.monotonic()
            last_metric = runtime.get("last_telemetry_monotonic")
            capture_started = runtime.get("capture_started_monotonic")
            if last_metric is not None:
                telemetry_age = max(0.0, now_mono - float(last_metric))
            elif capture_started is not None:
                telemetry_age = max(0.0, now_mono - float(capture_started))
            last_fp = runtime.get("last_fingerprint_monotonic")
            if last_fp is not None:
                fingerprint_age = max(0.0, now_mono - float(last_fp))
        status = str(session["status"] or "")
        capture_started_at = str(session["capture_started_at"] or "")
        if status != "capturing":
            health = "stopped" if status == "stopped" else status or "inactive"
        elif not capture_started_at:
            health = "armed"
        elif not int(session["metrics_count"] or 0):
            health = "waiting" if telemetry_age is None or telemetry_age <= 12 else "lost"
        elif telemetry_age is None or telemetry_age <= 5:
            health = "healthy"
        elif telemetry_age <= 15:
            health = "delayed"
        else:
            health = "lost"
        return {**dict(row), **dict(session),
                "latest_signals": latest,
                "last_telemetry_at": last_telemetry_at,
                "telemetry_age_seconds": round(telemetry_age, 1) if telemetry_age is not None else None,
                "telemetry_health": health,
                "fingerprint_age_seconds": round(fingerprint_age, 1) if fingerprint_age is not None else None,
                "ocr_available": self._ocr_installed()}
