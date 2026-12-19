"""Playwright-managed Chromium profile for the Live Scout tab-capture extension.

Playwright owns browser lifecycle and launches a dedicated persistent profile. Actual
background tab media capture is performed by the bundled MV3 extension using
chrome.tabCapture + an Offscreen Document; Playwright is not used as a recorder.
"""
from __future__ import annotations

import json
import os
import queue
import secrets
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

EXTENSION_ID = "mgllegdoeljndonmhdclljmpjdpnncdf"


class BrowserCaptureManager:
    def __init__(self, data_dir: Path, extension_source: Path):
        self.data_dir = Path(data_dir)
        self.extension_source = Path(extension_source)
        self.profile_dir = self.data_dir / "live_scout_chrome_profile"
        self.extension_dir = self.data_dir / "live_scout_extension"
        self.token_path = self.data_dir / "live_scout_extension_token.txt"
        self.server_url = ""
        self.token = self._load_token()
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._result: dict[str, Any] = {"running": False, "status": "not_started"}
        self._launch_error = ""
        self._install_status: dict[str, bool] | None = None
        self._probe_generation=0
        self._probing=False
        self._commands: queue.Queue = queue.Queue()

    def _load_token(self) -> str:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            value = self.token_path.read_text(encoding="utf-8").strip()
            if len(value) >= 40:
                return value
        except OSError:
            pass
        value = secrets.token_urlsafe(48)
        self.token_path.write_text(value, encoding="utf-8")
        try:
            os.chmod(self.token_path, 0o600)
        except OSError:
            pass
        return value

    def set_server_url(self, url: str) -> None:
        self.server_url = str(url).rstrip("/")

    def _prepare_extension(self) -> Path:
        if not (self.extension_source / "manifest.json").is_file():
            raise RuntimeError("В комплекте отсутствует расширение Live Scout.")
        self.extension_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(self.extension_source, self.extension_dir, dirs_exist_ok=True)
        config = {"serverUrl": self.server_url, "token": self.token, "extensionId": EXTENSION_ID}
        (self.extension_dir / "runtime-config.json").write_text(
            json.dumps(config, ensure_ascii=False), encoding="utf-8"
        )
        return self.extension_dir

    @staticmethod
    def _target_url(channel: str = "") -> str:
        channel = str(channel or "").strip().lstrip("@")
        if channel and all(c.isalnum() or c == "_" for c in channel):
            return f"https://www.twitch.tv/{channel}"
        return "https://www.twitch.tv/"

    @staticmethod
    def installation_status() -> dict[str, bool]:
        try:
            from playwright.sync_api import sync_playwright
            playwright = sync_playwright().start()
            try:
                installed = Path(playwright.chromium.executable_path).is_file()
            finally:
                playwright.stop()
            return {"playwright_available": True, "chromium_installed": installed}
        except Exception:
            return {"playwright_available": False, "chromium_installed": False}

    def invalidate_installation_status(self) -> None:
        with self._lock:
            self._install_status = None
            self._probe_generation+=1

    def _probe_installation(self,generation):
        try:
            result=self.installation_status()
            with self._lock:
                if self._probe_generation==generation:self._install_status=result
        finally:
            with self._lock:self._probing=False

    def status(self, *, background=False) -> dict[str, Any]:
        # /api/state also supplies FFmpeg and editor readiness. Never wait for
        # Playwright under the state lock or block startup on a browser probe.
        with self._lock:
            generation=self._probe_generation
            probe=self._install_status is None and not background
            if background and self._install_status is None and not self._probing:
                self._probing=True
                threading.Thread(target=self._probe_installation,args=(generation,),daemon=True).start()
        if probe:
            result=self.installation_status()
            with self._lock:
                if generation==self._probe_generation:self._install_status=result
        with self._lock:
            alive = bool(self._thread and self._thread.is_alive() and self._result.get("running"))
            return {**self._result, "running": alive,
                    **(self._install_status or {"playwright_available":None,"chromium_installed":None}),
                    "checking_installation":self._install_status is None,
                    "profile_dir": str(self.profile_dir),
                    "extension_id": EXTENSION_ID}

    def launch(self, channel: str = "") -> dict[str, Any]:
        if not self.server_url:
            raise RuntimeError("Локальный адрес приложения ещё не настроен.")
        target_url = self._target_url(channel)
        with self._lock:
            existing = bool(self._thread and self._thread.is_alive())
            if existing:
                command_event = threading.Event()
                command_result: dict[str, Any] = {}
                self._commands.put((target_url, command_event, command_result))
            else:
                self._stop.clear()
                self._ready.clear()
                self._launch_error = ""
                extension_dir = self._prepare_extension()
                self._result = {"running": False, "status": "starting", "url": target_url}
                self._thread = threading.Thread(
                    target=self._browser_thread,
                    args=(extension_dir, target_url),
                    name="LiveScoutPlaywrightChromium", daemon=True
                )
                self._thread.start()
        if existing:
            if not command_event.wait(45):
                raise RuntimeError("Управляемый Chromium не открыл новую Twitch-вкладку за 45 секунд.")
            if command_result.get("error"):
                raise RuntimeError(command_result["error"])
            return {**self.status(), "already_running": True, "opened_url": target_url}
        if not self._ready.wait(75):
            self._stop.set()
            raise RuntimeError("Chromium запускается дольше 75 секунд. Проверь установку Playwright и браузера.")
        if self._launch_error:
            raise RuntimeError(self._launch_error)
        return {**self.status(), "already_running": False}

    def open_control_panel(self) -> dict[str, Any]:
        """Open the extension's full-page control panel in the managed Chromium profile.

        This provides a reliable fallback when the toolbar action popup is hidden,
        unpinned, or unavailable to the user.
        """
        control_url = f"chrome-extension://{EXTENSION_ID}/control.html"
        with self._lock:
            alive = bool(self._thread and self._thread.is_alive() and self._result.get("running"))
            if not alive:
                raise RuntimeError("Сначала запусти управляемый Chromium из Live Scout.")
            command_event = threading.Event()
            command_result: dict[str, Any] = {}
            self._commands.put((control_url, command_event, command_result))
        if not command_event.wait(20):
            raise RuntimeError("Панель Live Scout не открылась за 20 секунд.")
        if command_result.get("error"):
            raise RuntimeError(command_result["error"])
        return {"opened": True, "url": control_url}

    def _browser_thread(self, extension_dir: Path, url: str) -> None:
        playwright = None
        context = None
        try:
            try:
                from playwright.sync_api import sync_playwright
            except ImportError as exc:
                raise RuntimeError(
                    "Playwright не установлен. Запусти install_browser_windows.bat и повтори запуск."
                ) from exc

            args = [
                f"--disable-extensions-except={extension_dir}",
                f"--load-extension={extension_dir}",
                "--no-first-run",
                "--no-default-browser-check",
            ]
            self.profile_dir.mkdir(parents=True, exist_ok=True)
            playwright = sync_playwright().start()
            chromium = playwright.chromium
            executable = Path(chromium.executable_path)
            if not executable.is_file():
                raise RuntimeError(
                    "Playwright Chromium не установлен. Запусти install_browser_windows.bat "
                    "(он установит Playwright и совместимый Chromium с поддержкой расширений)."
                )
            launch_options: dict[str, Any] = {
                "user_data_dir": str(self.profile_dir),
                "headless": False,
                "channel": "chromium",
                "args": args,
                "no_viewport": True,
                "timeout": 60000,
            }
            # Playwright's bundled Chromium is intentional: recent Chrome/Edge builds
            # no longer honor command-line extension sideloading flags. The managed
            # browser is a separate Chromium profile, not the user's everyday Chrome.
            context = chromium.launch_persistent_context(**launch_options)
            workers = context.service_workers
            if workers:
                extension_worker = workers[0]
            else:
                extension_worker = context.wait_for_event("serviceworker", timeout=15000)
            expected_prefix = f"chrome-extension://{EXTENSION_ID}/"
            if not str(getattr(extension_worker, "url", "")).startswith(expected_prefix):
                raise RuntimeError("Расширение Live Scout не загрузилось в управляемом Chromium.")

            pages = context.pages
            page = pages[0] if pages else context.new_page()
            if page.url in ("about:blank", ""):
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
            with self._lock:
                self._result = {"running": True, "status": "ready", "url": url,
                                "browser": "Playwright Chromium",
                                "profile_dir": str(self.profile_dir), "extension_id": EXTENSION_ID,
                                "extension_loaded": True}
            self._ready.set()
            while not self._stop.wait(0.25):
                try:
                    while True:
                        try:
                            command_url, command_event, command_result = self._commands.get_nowait()
                        except queue.Empty:
                            break
                        try:
                            new_page = context.new_page()
                            new_page.goto(command_url, wait_until="domcontentloaded", timeout=45000)
                            command_result["ok"] = True
                        except Exception as command_error:
                            command_result["error"] = self._friendly_error(command_error)
                        finally:
                            command_event.set()
                    if context.pages == []:
                        break
                except Exception:
                    break
        except Exception as exc:
            self._launch_error = self._friendly_error(exc)
            with self._lock:
                self._result = {"running": False, "status": "error", "error": self._launch_error}
            self._ready.set()
        finally:
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass
            if playwright is not None:
                try:
                    playwright.stop()
                except Exception:
                    pass
            with self._lock:
                self._result = {**self._result, "running": False,
                                "status": "closed" if not self._launch_error else "error"}
            self._ready.set()

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        message = str(exc).strip().splitlines()[0][:300] if str(exc).strip() else type(exc).__name__
        lowered = message.lower()
        if "executable doesn't exist" in lowered or "browserType.launch" in lowered:
            return ("Не удалось запустить Playwright Chromium. Запусти install_browser_windows.bat "
                    "и проверь, что установка браузера завершилась успешно.")
        if "target page, context or browser has been closed" in lowered:
            return "Окно управляемого браузера было закрыто. Запусти Live Scout повторно."
        return "Не удалось запустить управляемый браузер: " + message

    def close(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=8)
