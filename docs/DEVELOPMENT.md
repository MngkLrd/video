# Регламент разработчиков Twitch AI Clipper

## Источник истины и границы доступа

Репозиторий `MngkLrd/video`, актуальная ветка `main`. Версию смотри в VERSION.txt; 0.41.3 — актуальная версия, исходники и полный Windows ZIP. Правила AGENTS.md обязательны. Перед изменениями прочитай PROJECT_STATE.md, roadmap.md, тесты затронутого узла и последние PR. Никогда не начинай разработку со старого ZIP, если доступен Git.

1. `git fetch origin`, `git switch main`, `git pull --ff-only`, `git switch -c feature/<задача>`.
2. Меняй только область задачи. Не переписывай принятый интерфейс; не добавляй зависимости без обоснования, лицензии и проверки Windows.
3. Все данные проекта должны оставаться обратимыми. Проверяй старые project JSON без новых полей, старые sidecar и старые настройки. Не переписывай исходные медиа и не удаляй готовые экспорты.
4. Отдельные коммиты логически связанных изменений. В PR коротко опиши решение, риски, тесты, ограничения. Не force-push main, не включай чужие изменения/секреты; не меняй git history. Не запускай реальные VOD или массивные загрузки в CI.
5. До запроса релиза — изменение **только исходников**, без EXE/ZIP. Исключение: типовая проверка Go через `go vet` без выпуска бинарника.

## Контракт проекта

| Узел | Где смотреть | Что нельзя сломать |
|---|---|---|
| Production | clipper/jobs.py, production.py, remote.py | Таймауты, отмена, честный этап, точечные HQ-файлы, без полного VOD |
| Монтаж | project.py, project_render.py, app.js, workbench.js, editor_media.js | Общая таймбаза, Mute/Solo, независимые дорожки, экспорт, Undo, SRT/цензура |
| Audio FX | clipper/editor_audio.py | Единый валидируемый filter builder, legacy volume, ASR/экспорт/предпросмотр |
| Пин Shorts | saved_media.py | Сохранять чистый master и sidecars; в Windows %LOCALAPPDATA%/Twitch AI Clipper/MediaLibrary, не в папку версии. Не удалять данные при очистке задания |
| Native | desktop/main_windows.go | Loopback origin, nonce, доступ к clipboard только по Ctrl+V, микрофон только после разрешения |
| Компоненты | components.py, whisper_delivery.py | Не перекачивать установленные модели, ограничивать ресурсы, не запускать Ollama без необходимости |

Фото представлены компактным 60-секундным still-прокси (вставка 5 сек), звук — AAC M4A без видеодорожки; оригиналы не замещаются. Изменение dB хранится в clip.audio_fx отдельно от старого volume.

## Автоматическая проверка (без EXE)

Требования: Python 3.12+, Node 22+, FFmpeg/FFprobe с libass, afftdn, acompressor, dynaudnorm, alimiter. Для полной проверки установи только лёгкую pinned-зависимость: python -m pip install yt-dlp==2026.11.23 (та же версия в vendor). Проверка bundled OpenCV проходит уже в полном ZIP, пропускается в checkout без runtime. Для проверки native кода — версия Go из desktop/go.mod.

```sh
python tools/check_regression.py --quick
python tools/check_regression.py --go-vet
```

Первая команда проверяет синтаксис, версии, фильтры и целевые тесты последней монтажки/субтитров. Вторая — все сохранённые unittest-регрессии: Twitch fallback, worker timeouts, Shorts pacing, cache, split-screen, long pipeline, subtitles и editor media; плюс проверку типов Windows Go. Фикстуры синтетические, тесты работают в временных папках, не трогают пользовательские данные, не загружают модели. При наличии Playwright и Chromium дополнительно `python tools/check_regression.py --quick --ui` (CLIPPER_TEST_CHROMIUM — путь к Chromium при необходимости).

CI: .github/workflows/regression.yml запускает обязательную проверку **Source regression / regression** на PR/push main. В настройках репозитория владелец может включить обязательный status check и запрет прямых push main. Если workflow не стартовал или красный, выясни причину до merge. Не отключай тесты ради зелёного статуса. Новый баг сначала воспроизводится небольшим тестом, затем чинится.

## Ручная проверка перед выпуском

- Windows/WebView2: старт, импорт из Explorer (drop/paste), разрешение микрофона, запись/отмена; проверка ASR/экспорта.
- Выбрать 2 из 5 Shorts, сохранить, закрыть, открыть новую распакованную версию; проверить мастер/дорожки. Исходная папка может быть удалена только по явному действию пользователя.
- Перенести аудио/фото, Undo/Redo, настройки dB и шумоподавления, экспорт с адекватным звуком; ошибка/отмена не чистит проект; успешный экспорт с галочкой очищает только неизменённый проект.
- Проверить 9:16/16:9, вебку, субтитры/мат, Twitch-сетевые ошибки, Ollama и Whisper. Замеры скорости только на реальном стенде.
- Отчёт записать в TEST_REPORT_RU.md: что выполнено, что не выполнялось, результаты. Никакая автоматическая проверка не доказывает отсутствие всех регрессий.

## Когда заказчик запросит готовый EXE

См. BUILD_WINDOWS.md. Сначала gate, затем pinned vendor ZIP, Go и полная упаковка с тестом ZIP. Никаких патчей вместо готовой сборки. Код, версия и manifest должны совпасть с конкретным проверенным коммитом. Не хранить runtime, модели, EXE, Export, user_data и клиентские материалы в Git.

Следующая крупная продуктовая фаза — AI Director 2.0 только после принятия редактора заказчиком, см. roadmap.md.

### Технические справки
- FFmpeg: https://ffmpeg.org/ffmpeg-filters.html — afftdn, highpass, acompressor, dynaudnorm, volume, alimiter.
- Микрофон и разрешения: https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia.
- При импорте через WebView2 File API файлы копируются в imports; нативный выбор пути и CF_HDROP читают видео на месте. Не использовать импорт через загрузку для больших видео, если доступен путь.

Микшер 0.41.3: track.gain_db, clip.audio_envelope (fade_in/out, source-time keyframes). Валидировать старые проекты с нулевыми значениями, проверять FFmpeg/ASR/preview и сохранение points при split/trim.
