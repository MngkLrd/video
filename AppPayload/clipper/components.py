"""Optional local components, installed after a user initiates the action."""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import queue
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from . import process as subprocess
from .whisper_delivery import cached_model_path, prepare_model

APP_ROOT = Path(__file__).resolve().parent.parent
PYTHON_COMPONENTS = {
    "whisper": ("faster_whisper", "requirements-ai.txt"),
    "opencv": ("cv2", "requirements-vision.txt"),
    "browser": ("playwright", "requirements-browser.txt"),
}
WHISPER_MODELS = {"tiny", "base", "small", "medium"}
WHISPER_PACK = ("tiny","base","small")
QWEN_MODELS = {"qwen2.5:3b", "qwen2.5:7b", "qwen3.5:2b", "qwen3.5:4b", "qwen3.5:9b"}
OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_INSTALLER = "https://ollama.com/download/OllamaSetup.exe"


def runtime_components() -> Path:
    configured = os.environ.get("CLIPPER_COMPONENTS_DIR")
    return Path(configured) if configured else APP_ROOT / "user_data" / "components"


def activate_installed_components(root: Path | None = None) -> None:
    """Load only the installer-owned, current component directories."""
    if root is None:
        if not os.environ.get("CLIPPER_COMPONENTS_DIR") and (os.name != "nt" or not (APP_ROOT.parent / "runtime").is_dir()):
            return
        root = runtime_components()
    try:
        active = json.loads((root / "active.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for key in PYTHON_COMPONENTS:
        if key=="whisper" and (APP_ROOT.parent/"runtime"/"whisper"/"faster_whisper").is_dir():
            continue  # bundled engine must win over an old partially installed copy
        if key=="opencv" and (APP_ROOT.parent/"runtime"/"vision"/"cv2").is_dir():
            continue  # never shadow bundled OpenCV with an older per-version copy
        name = active.get(key, "")
        if not isinstance(name, str) or not name.startswith(key + "-") or Path(name).name != name:
            continue
        directory = root / name
        if directory.is_dir() and str(directory) not in sys.path:
            # Keep app code and the bundled runtime ahead of third-party optional modules.
            index = next((i for i, path in enumerate(sys.path)
                          if Path(path).name in ("addons", "site-packages")), len(sys.path))
            sys.path.insert(index, str(directory))
    importlib.invalidate_caches()


def local_ollama_request(path: str, payload=None, timeout=2):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(OLLAMA_URL + path, data=data,
                                 headers={"Content-Type": "application/json"})
    # Never let local model traffic go through an environment HTTP proxy.
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout)


def _bounded_local_call(fn, *, timeout=3., cancelled=lambda:False):
    """Bound even a blocked Windows resolver / loopback HTTP response."""
    result=queue.Queue(maxsize=1)
    def call():
        try:result.put((True,fn()))
        except Exception as exc:result.put((False,exc))
    threading.Thread(target=call,daemon=True,name='ollama-probe').start()
    deadline=time.monotonic()+timeout
    while True:
        if cancelled():raise InterruptedError('Запуск Ollama отменён.')
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('Локальный запрос Ollama не ответил вовремя.')
        try:ok,value=result.get(timeout=min(.15,remaining))
        except queue.Empty:continue
        if ok:return value
        raise value


def ollama_models(*, cancelled=lambda:False) -> list[str] | None:
    def query():
        with local_ollama_request('/api/tags',timeout=2) as response:
            raw=response.read(524289)
            if len(raw)>524288:raise ValueError('Слишком большой ответ API Ollama.')
            document=json.loads(raw)
        return [model['name'] for model in document['models']
                if isinstance(model,dict) and isinstance(model.get('name'),str)]
    try:return _bounded_local_call(query,timeout=3.,cancelled=cancelled)
    except InterruptedError:raise
    except (OSError,ValueError,KeyError,TypeError):return None


def ollama_executable() -> str | None:
    # Standard Windows installation paths work even when Explorer has not
    # refreshed PATH after an install. Do not require the tray app to be open.
    for root,suffix in ((os.environ.get('LOCALAPPDATA'),'Programs/Ollama/ollama.exe'),
                        (os.environ.get('LOCALAPPDATA'),'Ollama/ollama.exe'),
                        (os.environ.get('ProgramFiles'),'Ollama/ollama.exe'),
                        (os.environ.get('ProgramFiles(x86)'),'Ollama/ollama.exe')):
        if root:
            path=Path(root)/suffix
            if path.is_file():return str(path)
    return shutil.which('ollama')


def installed_ollama_models() -> list[str]:
    """Read Ollama's local manifests without launching the daemon."""
    from os import environ
    roots=[Path(environ.get('OLLAMA_MODELS') or Path.home()/'.ollama'/'models')]
    names=set()
    for root in roots:
        catalog=root/'manifests'
        if not catalog.is_dir():continue
        for p in catalog.glob('*/*/*/*'):
            if p.is_file():
                parts=p.relative_to(catalog).parts
                if len(parts)==4 and parts[1]=='library':
                    try:
                        m=json.loads(p.read_text(encoding='utf-8'))
                        if m.get('layers'):names.add(parts[2]+':'+parts[3])
                    except (OSError,ValueError):pass
    return sorted(names)


def cached_whisper_models(root=None) -> list[str]:
    return [name for name in sorted(WHISPER_MODELS) if cached_model_path(name,root)]


class OwnedOllama:
    """A server started by this app, with a process-tree lifetime guard."""
    def __init__(self,guard,log_path):
        self.guard=guard
        self.proc=guard.proc
        self.log_path=log_path
    def poll(self):return self.proc.poll()
    def close(self):self.guard.close()
    def terminate(self):self.close()


def ensure_ollama(model: str | None, cancelled=lambda:False, *, status=None,log_path=None):
    """Start local serve on demand and verify the actual API/model catalogue.
    Return None for an already running external server; never stop that server.
    """
    from .supervision import launch,process_options
    report=status or (lambda _msg:None)
    def validate(models):
        if model and model not in models and model+':latest' not in models:
            raise RuntimeError(f'Модель {model} не установлена. Выберите скачанную модель.')
    report('Ollama · проверяю локальный API 127.0.0.1:11434')
    existing=ollama_models(cancelled=cancelled)
    if existing is not None:
        validate(existing)
        report(f'Ollama уже работает · {model or "сервер"} доступна')
        return None
    report('Ollama · ищу установленную программу')
    try:executable=_bounded_local_call(ollama_executable,timeout=8.,cancelled=cancelled)
    except TimeoutError as exc:raise RuntimeError('Не удалось найти Ollama за 8 секунд. Проверьте установку.') from exc
    if not executable:raise RuntimeError('Ollama не найдена в PATH и стандартных папках Windows. Установите компонент в AI.')
    path=Path(log_path) if log_path else APP_ROOT/'user_data'/'logs'/'ollama_server.log'
    path.parent.mkdir(parents=True,exist_ok=True)
    report('Ollama · запускаю фоновый сервер')
    def spawn():
        with path.open('wb') as output:
            return subprocess.Popen([executable,'serve'],stdin=subprocess.DEVNULL,stdout=output,
                stderr=subprocess.STDOUT,env={**os.environ,'OLLAMA_HOST':'127.0.0.1:11434','OLLAMA_NUM_PARALLEL':'1','OLLAMA_MAX_LOADED_MODELS':'1'},**process_options())
    guard=launch(spawn,cancelled=cancelled,status=lambda msg:report('Ollama · '+msg),timeout=20)
    owned=OwnedOllama(guard,path)
    began=time.monotonic();deadline=began+40
    try:
        while time.monotonic()<deadline:
            if cancelled():raise InterruptedError('Запуск модели отменён')
            elapsed=time.monotonic()-began
            report(f'Ollama · жду локальный API · {elapsed:.0f}/40 сек')
            models=ollama_models(cancelled=cancelled)
            if models is not None:
                validate(models)
                if owned.poll() is not None:
                    # A tray/service process may have won the port race. It
                    # is external and must not be shut down on job cleanup.
                    owned.close()
                    report(f'Ollama доступна · {model or "сервер"}')
                    return None
                report(f'Ollama API готов · {model or "сервер"} доступна')
                return owned
            code=owned.poll()
            if code is not None:
                try:
                    with path.open('rb') as log:
                        log.seek(0,2);log.seek(max(0,log.tell()-3500));tail=log.read().decode('utf-8','replace').strip().splitlines()
                except OSError:tail=[]
                detail=' | '.join(tail[-3:])[-300:]
                raise RuntimeError(f'Ollama завершилась при запуске (код {code}). {detail} Журнал: {path.name}')
            time.sleep(.4)
        raise RuntimeError(f'Ollama не ответила на 127.0.0.1:11434 за 40 секунд. Журнал: {path.name}')
    except BaseException:
        owned.close();raise


def stop_owned_ollama(process):
    if process is None:return
    if isinstance(process,OwnedOllama):
        process.close();return
    # Compatibility for a process created by older component workflows.
    from .supervision import Guard
    Guard(process).close()


class ComponentManager:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.root = self.data_dir / "components"
        self.supported = os.name == "nt" and (APP_ROOT.parent / "runtime" / "python.exe").is_file()
        if self.supported:
            activate_installed_components(self.root)
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.worker: threading.Thread | None = None
        self.process = None
        self.owned_ollama = None
        self.current = ""
        self.model = ""
        self.phase = "idle"
        self.message = ""
        self.progress = None
        self.log = []
        self.whisper_ready = cached_whisper_models(self.root)
        self.models = installed_ollama_models()
        self.ollama_running=False
        self.revision = 0

    def snapshot(self) -> dict:
        with self.lock:
            return {"supported": self.supported, "current": self.current, "phase": self.phase,
                    "message": self.message, "progress": self.progress, "log": self.log[-10:], "model": self.model,
                    "whisper_models": self.whisper_ready[:], "qwen_models": self.models,
                    "revision": self.revision, "ollama_installed": bool(ollama_executable()), "ollama_running": self.ollama_running}

    def _update(self, message: str, progress=None, *, log=False) -> None:
        with self.lock:
            self.message = message
            self.progress = progress
            if log:
                self.log.append(message[:500])
                self.log = self.log[-30:]

    def start(self, component: str, model: str = "") -> dict:
        if component not in {*PYTHON_COMPONENTS, "qwen", "check"}:
            raise ValueError("Неизвестный компонент.")
        if component == "whisper" and model not in WHISPER_MODELS | {"all"}:
            raise ValueError("Выберите модель tiny, base или small.")
        if component == "qwen" and model not in QWEN_MODELS:
            raise ValueError("Выберите модель Qwen из списка.")
        if component != "check" and not self.supported:
            raise ValueError("Установка из приложения доступна в Windows-сборке.")
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise ValueError("Дождитесь завершения текущей операции с компонентами.")
            self.current = component
            self.model = model
            self.phase = "checking" if component == "check" else "running"
            self.message = "Проверка компонентов…" if component == "check" else "Подготовка к установке…"
            self.progress = None
            self.log = []
            self.worker = threading.Thread(target=self._work, args=(component, model),
                                           daemon=True, name="local-components")
            self.worker.start()
            return self.snapshot()

    def _work(self, component: str, model: str) -> None:
        try:
            if component == "check":
                self._check()
            elif component == "qwen":
                self._install_qwen(model)
            else:
                self._install_python(component)
                if component == "whisper":
                    requested=WHISPER_PACK if model=="all" else (model,)
                    for i,name in enumerate(requested,1):
                        self._update(f"Whisper {name}: модель {i}/{len(requested)} · подготовка файлов.",0,log=True)
                        directory,revision=prepare_model(name,self.root,self._update,self.stop)
                        self._verify_whisper(directory, name)
                        if revision:
                            # Mark as ready only after the actual model load succeeds.
                            marker=directory/'.ready'
                            pending=directory/'.ready.tmp'
                            pending.write_text(revision,encoding='ascii')
                            pending.replace(marker)
                        with self.lock:
                            if name not in self.whisper_ready:self.whisper_ready.append(name)
                elif component == "browser":
                    self._update("Скачивание Chromium для Live Scout…")
                    self._run_python("import runpy; runpy.run_module('playwright', run_name='__main__')",
                                     "install", "chromium")
            with self.lock:
                self.phase = "completed"
                self.message = "Проверка завершена." if component == "check" else "Компонент готов к использованию."
                self.progress = 100
                self.revision += 1
        except Exception as exc:
            with self.lock:
                self.phase = "failed"
                self.message = str(exc)[:600] or type(exc).__name__
                self.progress = None
                self.revision += 1
        finally:
            if component=='qwen' and self.owned_ollama:
                stop_owned_ollama(self.owned_ollama)
                self.owned_ollama=None
                self.ollama_running=False

    def _verify_whisper(self, directory, name, *, quiet=False):
        self._update(f"Whisper {name}: проверка модели на CPU…",99,log=not quiet)
        self._run_python(
            "import sys; from faster_whisper import WhisperModel; "
            "WhisperModel(sys.argv[1], local_files_only=True, device='cpu', compute_type='int8'); "
            "print('Модель открывается без сети')",
            str(directory),quiet=quiet,timeout=90)

    def _check(self) -> None:
        ready = []
        if importlib.util.find_spec("faster_whisper"):
            for name in cached_whisper_models(self.root):
                directory=cached_model_path(name,self.root)
                if directory is not None:
                    # Report a real DLL/model error, instead of silently appearing idle.
                    self._verify_whisper(directory,name,quiet=True)
                    ready.append(name)
        models = ollama_models()
        with self.lock:
            self.whisper_ready = ready
            self.ollama_running = models is not None
            self.models = sorted(set((models or [])+installed_ollama_models()))

    def _run(self, args: list[str], *, quiet=False, env=None, timeout=900) -> None:
        if self.stop.is_set():
            raise RuntimeError("Приложение закрывается.")
        process = subprocess.Popen(args,stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT,encoding="utf-8", errors="replace", env=env)
        with self.lock:
            self.process = process
        lines=queue.Queue()
        def read():
            try:
                for line in process.stdout:
                    lines.put(line)
            finally:
                lines.put(None)
        reader=threading.Thread(target=read,name="component-output",daemon=True)
        reader.start()
        recent = []
        deadline=time.monotonic()+timeout
        try:
            while True:
                if self.stop.is_set():
                    raise RuntimeError("Установка прервана.")
                if time.monotonic()>=deadline:
                    stage=self.message
                    raise RuntimeError(f"Компонент не ответил за {timeout} сек. Этап: {stage}")
                try:
                    line=lines.get(timeout=.25)
                except queue.Empty:
                    continue
                if line is None:
                    break
                line=line.strip()
                if not line:continue
                recent=(recent+[line[-350:]])[-4:]
                if not quiet:
                    self._update(line[-350:], log=True)
            try:
                code=process.wait(timeout=max(.1,deadline-time.monotonic()))
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"Компонент не завершился за {timeout} сек.") from exc
            if code:
                raise RuntimeError("Компонент не установлен: "+" | ".join(recent)[-550:])
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            reader.join(1)
            if process.stdout and not reader.is_alive():
                process.stdout.close()
            with self.lock:
                self.process = None

    def _run_python(self, code, *args, quiet=False, component_path=None, timeout=900):
        # Child processes start with the embedded Python ._pth; activate the same
        # component paths explicitly so verification matches the running engine.
        startup = (
            "from clipper.components import activate_installed_components; "
            "activate_installed_components(); "
        )
        if component_path is not None:
            startup += f"import sys; sys.path.insert(0, {str(component_path)!r}); "
        self._run([sys.executable, "-X", "utf8", "-u", "-c", startup + code, *args], quiet=quiet,timeout=timeout,
                  env={**os.environ, "CLIPPER_COMPONENTS_DIR": str(self.root), "PYTHONIOENCODING": "utf-8", "HF_HUB_DISABLE_XET":"1"})

    def _install_python(self, component: str) -> None:
        module, requirements = PYTHON_COMPONENTS[component]
        verify_code = f"import {module}"
        if component == "whisper":
            verify_code += "; import socksio; import socks"
        self._update("Проверка встроенного движка Faster Whisper…" if component=="whisper" else "Проверка библиотек…",log=True)
        try:
            self._run_python(verify_code, quiet=True,timeout=45)
            return
        except (RuntimeError, OSError) as exc:
            if component=="whisper" and (APP_ROOT.parent/"runtime"/"whisper"/"faster_whisper").is_dir():
                raise RuntimeError(f"Встроенный Faster Whisper не запустился: {exc}") from exc
            if component=="opencv" and (APP_ROOT.parent/"runtime"/"vision"/"cv2").is_dir():
                raise RuntimeError(f"Встроенный OpenCV не запустился: {exc}") from exc
        self.root.mkdir(parents=True, exist_ok=True)
        target = Path(tempfile.mkdtemp(prefix=component + "-", dir=self.root))
        try:
            self._update("Скачивание пакетов Python из PyPI…")
            wheels=APP_ROOT/'wheelhouse'/'whisper'
            offline=component=='whisper' and os.name=='nt' and any(wheels.glob('*.whl'))
            if offline:self._update('Установка Faster Whisper из комплектных Windows-пакетов, без обращения к PyPI.')
            flags=['--no-index','--find-links',str(wheels)] if offline else ['--retries','5','--timeout','60']
            self._run([sys.executable, "-u", "-m", "pip", "install", "--disable-pip-version-check",
                       "--only-binary=:all:", *flags, "--target", str(target), "-r", str(APP_ROOT / requirements)])
            self._update("Проверка импортируемых библиотек…")
            self._run_python(verify_code, quiet=True, component_path=target)
            manifest = self.root / "active.json"
            try:
                active = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                active = {}
            active[component] = target.name
            from .core import atomic_write_json
            atomic_write_json(manifest, active)
            activate_installed_components(self.root)
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise

    def _wait_ollama(self, seconds: float) -> bool:
        until = time.monotonic() + seconds
        while time.monotonic() < until and not self.stop.is_set():
            if ollama_models() is not None:
                return True
            self.stop.wait(1)
        return False

    def _install_qwen(self, model: str) -> None:
        if ollama_models() is None:
            executable = ollama_executable()
            if not executable:
                self._update("Скачивание официального установщика Ollama…")
                cache = self.data_dir / "component-installers"
                cache.mkdir(parents=True, exist_ok=True)
                installer = cache / "OllamaSetup.exe"
                partial = cache / "OllamaSetup.part"
                try:
                    with urllib.request.urlopen(OLLAMA_INSTALLER, timeout=45) as response, partial.open("wb") as out:
                        total = int(response.headers.get("Content-Length", 0))
                        received = 0
                        while chunk := response.read(1024 * 1024):
                            if self.stop.is_set():
                                raise RuntimeError("Загрузка прервана.")
                            out.write(chunk)
                            received += len(chunk)
                            self._update(f"Установщик Ollama: {received // (1024*1024)} МБ",
                                         min(99, received * 100 / total) if total else None)
                    partial.replace(installer)
                finally:
                    partial.unlink(missing_ok=True)
                # The official Windows installer is signed; validate before starting it.
                quoted = str(installer).replace("'", "''")
                command = (f"$sig=Get-AuthenticodeSignature -LiteralPath '{quoted}'; "
                           "if($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Ollama') "
                           "{ throw 'Invalid Ollama installer signature' }")
                self._update("Проверка подписи установщика…")
                self._run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command], quiet=True)
                self._update("Завершите установку в открывшемся окне Ollama.")
                self._run([str(installer)], quiet=True)
                executable = ollama_executable()
                if not executable and not self._wait_ollama(10):
                    raise RuntimeError("Ollama после установки не найдена. Повторите проверку.")
            self._update("Ожидание запуска локального сервера Ollama…")
            if not self._wait_ollama(2):
                self.owned_ollama=ensure_ollama(None,self.stop.is_set,
                    status=lambda msg:self._update(msg,log=True),
                    log_path=self.data_dir/'logs'/'ollama_install.log')
        models = ollama_models()
        if models is None:
            raise RuntimeError("Ollama не отвечает.")
        if model not in models:
            self._update(f"Загрузка {model}…")
            with local_ollama_request("/api/pull", {"model": model, "stream": True}, timeout=180) as response:
                for line in response:
                    if self.stop.is_set():
                        raise RuntimeError("Загрузка прервана.")
                    event = json.loads(line)
                    if event.get("error"):
                        raise RuntimeError(str(event["error"]))
                    total, completed = event.get("total"), event.get("completed")
                    # Ollama reports each blob independently, so avoid treating
                    # that percentage as the total model download.
                    suffix = f" · слой {completed*100/total:.0f}%" if total and completed is not None else ""
                    self._update(str(event.get("status", "Загрузка модели")) + suffix)
        models = ollama_models()
        if models is None or model not in models:
            raise RuntimeError("Qwen не появилась в списке локальных моделей.")
        with self.lock:
            self.models = models

    def close(self) -> None:
        self.stop.set()
        with self.lock:
            processes = [self.process, self.owned_ollama]
        for process in processes:
            if process and process.poll() is None:
                try:
                    process.terminate()
                except OSError:
                    pass
