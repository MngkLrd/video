# Twitch AI Clipper

**Актуальная версия: 0.41.3 · Windows x64.** Локальное настольное приложение для автоматических Shorts, длинных выжимок, обработки файлов и Twitch VOD, с полноценным монтажным рабочим пространством.

Это основной репозиторий исходников, а не только запись о старой версии. История v0.11 сохранена в [docs/baseline-v0.11.md](docs/baseline-v0.11.md).

## Где что находится

- [PROJECT_STATE.md](docs/PROJECT_STATE.md) — текущая архитектура, реализованные возможности, технические решения, ограничения и состояние QA.
- [AGENTS.md](AGENTS.md) — правила продолжения разработки, чтобы не восстанавливать проект из старых архивов.
- [README_RU.md](README_RU.md) — накопленные изменения релизов.
- [TEST_REPORT_RU.md](TEST_REPORT_RU.md) — история фактических проверок.
- [ARCHITECTURE_UI.md](docs/ARCHITECTURE_UI.md) — решение по WebView2/Rust/Qt и условия перехода на native.
- [DEVELOPMENT.md](docs/DEVELOPMENT.md) — обязательный регламент для разработчиков и автоматический regression gate.
- [BUILD_WINDOWS.md](docs/BUILD_WINDOWS.md) — сборка EXE и ZIP из Git, с закреплённым комплектом runtime.
- [vendor-bundle.json](docs/vendor-bundle.json) — версия, SHA-256 и состав внешних зависимостей.
- [roadmap.md](docs/roadmap.md) — будущие функции и приоритеты.

Исходники: `AppPayload/clipper` (Python), `AppPayload/web` (HTML/CSS/JS), `desktop/` (Go/WebView2), `AppPayload/browser_extension/` (Live Scout).

Готовый Windows ZIP распространяется отдельно: Python, FFmpeg, OpenCV, faster-whisper и модель Tiny занимают сотни мегабайт. Их не надо коммитить заново. Для следующего релиза код меняется в Git, комплект зависимостей повторно используется через скрипт упаковки.
