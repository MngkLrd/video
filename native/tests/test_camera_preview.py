"""Focused tests for replacement and cancellation of manual webcam preview jobs."""
import json
import queue
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "AppPayload"))

from clipper.jobs import JobManager


SOURCE_ID = "source"
OLD_ID = "a" * 12


class FakeRepository:
    def __init__(self):
        self.sources = {
            SOURCE_ID: {"id": SOURCE_ID, "kind": "vod", "local_path": "", "duration": 180.0},
            "other": {"id": "other", "kind": "vod", "local_path": "", "duration": 180.0},
        }
        self.jobs = {}

    def get(self, table, ident):
        if table == "sources":
            return self.sources.get(ident)
        if table == "jobs":
            return self.jobs.get(ident)
        return None

    def pending_jobs(self):
        return [
            dict(job) for job in self.jobs.values()
            if job["status"] in {"queued", "running"}
        ]

    def add_job(self, job):
        self.jobs[job["id"]] = dict(job)

    def update_job(self, ident, **fields):
        self.jobs[ident].update(fields)


def manager_with(repo):
    manager = JobManager.__new__(JobManager)
    manager.repo = repo
    manager._state_lock = threading.RLock()
    manager.stop = threading.Event()
    manager.events = {}
    manager.tasks = queue.Queue()
    manager._user_cancelled = set()
    return manager


def preview_job(status="running", source_id=SOURCE_ID):
    return {
        "id": OLD_ID,
        "source_id": source_id,
        "kind": "smart_reframe_scan",
        "status": status,
        "options": json.dumps({"production_webcam_preview": True, "start_seconds": 10}),
        "message": "Поиск вебки",
    }


class WebcamPreviewLifecycleTests(unittest.TestCase):
    def test_running_preview_is_cancelled_and_replaced(self):
        repo = FakeRepository()
        manager = manager_with(repo)
        old_event = threading.Event()
        repo.jobs[OLD_ID] = preview_job("running")
        manager.events[OLD_ID] = old_event

        replacement = manager.submit(
            SOURCE_ID, "smart_reframe_scan",
            {"production_webcam_preview": True, "start_seconds": 20},
        )

        self.assertTrue(old_event.is_set())
        self.assertEqual(repo.jobs[OLD_ID]["status"], "running")
        self.assertIn("заменяется новым предпросмотром", repo.jobs[OLD_ID]["message"])
        self.assertEqual(repo.jobs[replacement]["status"], "queued")
        self.assertEqual(repo.jobs[replacement]["kind"], "smart_reframe_scan")

    def test_queued_preview_is_cancelled_before_replacement(self):
        repo = FakeRepository()
        manager = manager_with(repo)
        old_event = threading.Event()
        repo.jobs[OLD_ID] = preview_job("queued")
        manager.events[OLD_ID] = old_event
        manager.tasks.put((OLD_ID, old_event))

        replacement = manager.submit(
            SOURCE_ID, "smart_reframe_scan",
            {"production_webcam_preview": True, "start_seconds": 30},
        )

        self.assertTrue(old_event.is_set())
        self.assertEqual(repo.jobs[OLD_ID]["status"], "cancelled")
        self.assertIn("заменён новым запросом", repo.jobs[OLD_ID]["message"])
        self.assertEqual(repo.jobs[replacement]["status"], "queued")

    def test_non_preview_smart_reframe_still_blocks_preview(self):
        repo = FakeRepository()
        manager = manager_with(repo)
        old_event = threading.Event()
        repo.jobs[OLD_ID] = {
            "id": OLD_ID,
            "source_id": SOURCE_ID,
            "kind": "smart_reframe_scan",
            "status": "running",
            "options": "{}",
            "message": "Поиск лица",
        }
        manager.events[OLD_ID] = old_event

        with self.assertRaisesRegex(ValueError, "аналогичная задача"):
            manager.submit(SOURCE_ID, "smart_reframe_scan", {"production_webcam_preview": True})

        self.assertFalse(old_event.is_set())

    def test_preview_for_another_source_does_not_cancel_existing_job(self):
        repo = FakeRepository()
        manager = manager_with(repo)
        old_event = threading.Event()
        repo.jobs[OLD_ID] = preview_job("running", SOURCE_ID)
        manager.events[OLD_ID] = old_event

        replacement = manager.submit(
            "other", "smart_reframe_scan",
            {"production_webcam_preview": True, "start_seconds": 20},
        )

        self.assertFalse(old_event.is_set())
        self.assertEqual(repo.jobs[OLD_ID]["status"], "running")
        self.assertEqual(repo.jobs[replacement]["source_id"], "other")


if __name__ == "__main__":
    unittest.main()
