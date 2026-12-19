# Clipper Native — 1.0.11

## Studio R6

Подбор Shorts различает явную смену темы внутри одной реплики Whisper и сохраняет короткое продолжение звука перед паузой, когда оно уже входит в выбранную сцену. Если у смешанной реплики нет точных меток слов, она исключается из подбора. При повторном распознавании автоцензура проверяет каждое пропущенное восклицание по соседним словам.

В режиме «Авто» у локального видео с анализом звука и кадров на компьютерах с четырьмя и более логическими процессорами два этапа могут выполняться одновременно. Ограничение для этого режима составляет 180 секунд анализируемого материала. Параметры Whisper, объём выборки и качество экспорта остались прежними.

## Studio R5

Для локальной нарезки выберите «Авто». Подбор использует разметку Whisper, паузы, изменения голоса и видеоряда. Qwen для этого не требуется. По умолчанию каждый Short остаётся непрерывным. Если включена группировка, сохраняются ограничения на смену темы и длинные паузы. Когда подходящих сцен мало, результат может содержать меньше роликов, чем запрошено.

Финальный MP4 и материал для повторного монтажа хранятся отдельно. При включённой автоцензуре проверяйте именно опубликованную дорожку. В исходнике для монтажа сохраняется чистый звук. Автоцензура зависит от распознавания речи и не гарантирует удаление слов, которые Whisper пропустил.

При экспорте с субтитрами на CPU в режиме balanced общая обработка кадров может дать больший файл. Настройки высокого качества и аппаратных кодировщиков сохранены. В отчёте задания поле first_short_ready показывает секунды до первого проверенного ролика.

## Studio R3

Слева переключайте рабочие разделы. В монтажной справа выберите инструмент для выделенного клипа. Потяните разделитель инспектора или границу ленты. Дважды нажмите на видео или используйте F для просмотра без панелей. Пробел управляет воспроизведением, стрелки перемещают курсор на кадр. В полях текста сохраняется обычное редактирование.

В инструменте «Кадр» перетаскивайте увеличенное изображение. Для веб-камеры выделите область в исходнике, затем передвиньте её в готовом кадре или измените размер за угол. В проекте сохраняется свободное положение относительно доступного пространства. Для прежних проектов работают именованные позиции. При изменении границ клипа кадр и длительность обновляются во время перетаскивания. Esc отменяет жест.

Для проверки интерфейса в отдельной тестовой папке используйте seed_editor_panels.py с локальным синтетическим роликом и параметрами сборки ниже. CLIPPER_SCREEN_AUDIT=1 сохраняет снимки рабочих экранов. CLIPPER_PRO_CHECK=1 дополнительно проверяет жесты камеры, кадрирование и узкое окно. Вместе с ними CLIPPER_RENDER_CAMERA=1 запускает отдельную проверку сохранения проекта и вертикального экспорта. Запускайте сценарии на новых тестовых данных. Рабочая сборка поставляется без Qt Test.

## Локальная сборка редактора

После открытия первого видео протяните мышью по линейке времени. Проверьте границы и итоговую длительность, выберите «Соединить» или «Оставить паузу» и нажмите «Убрать». Ctrl+G открывает переход к точному времени, I и O задают границы, Shift+Delete применяет вырез. Ctrl+Z отменяет всю операцию. Для продолжения работы сохраняйте проект и исходники, для готового MP4 нажмите Ctrl+E.

Для локальной проверки соберите отдельный вариант с `-DCLIPPER_EDITOR_QA=ON` и Qt Test. В тестовой копии укажите абсолютный путь к синтетическому 30-секундному MP4 со звуком, 30 кадрами/с и размером 960×540 в `CLIPPER_FIXTURE`. Задайте новый пустой каталог в `CLIPPER_NATIVE_DATA_DIR` и `CLIPPER_DATA_DIR`, отдельные тестовые пути в `CLIPPER_COMPONENTS_DIR` и `CLIPPER_SHARED_LIBRARY`. Запустите ClipperNative.exe с тестовым ClipperStudio.exe. Драйвер из native/tests/editor_flow.cpp сохраняет снимки окна в каталог данных и пишет QA COMPLETE при успехе. Задайте также `CLIPPER_TEST_GESTURES=1` для проверки обоих краёв, перемещения и отмены жеста. В обычной сборке драйвер отключён.

## Editor R2

В меню «Субтитры» откройте «Реплики» для поиска и правки текста, «Речь» для распознавания и SRT, «Стиль» для оформления, «Звук» для изменения интервалов приглушения. У реплик, интервалов и экспортированных видео отдельные полосы прокрутки. При добавлении нового результата сверху медиатека сохраняет положение видимой карточки в текущем сеансе.

Пробел или K включает воспроизведение и ставит на паузу. Стрелки или J и L смещают позицию на кадр. Горячие клавиши не перехватывают ввод текста. Ctrl+B создаёт интервал на 0,4 секунды в пределах проекта.

Кнопка «Очистить всё…» открывает общий список для «Производства», «Медиатеки» и «Очереди». При активных заданиях очистка блокируется. Чтобы сохранить готовые видео и их карточки, снимите галочку удаления видео. История задач, записи пропавших результатов и старые журналы удаляются в обоих режимах. С включённой галочкой удаляются и записи экспортов, и перечисленные файлы зарегистрированных результатов в текущей или стандартной папке экспорта. Проверьте перечень до подтверждения. Удаление выполняется без корзины. Файлы исходников, закреплённые копии, файлы проектов и настройки сохраняются.

Для проверки через Qt Test создайте новую одноразовую библиотеку командой `python native/tests/seed_editor_panels.py <новый_каталог> <тестовый_ролик.mp4> --ffmpeg <ffmpeg.exe>`. Укажите этот каталог в переменных тестового запуска выше. С `CLIPPER_PANEL_CASE=1` драйвер проверяет прокрутку и правку, клавиатуру, рендер, отмену и подтверждение очистки. Удаление тестовых результатов требует маркера сценария и проверяет пути каждого файла. Ожидается запись `QA PANELS COMPLETE`.


## 1.0.11 — Whisper, субтитры и текстовые слои

- Добавлен выбор языка распознавания: авто, русский, английский и украинский. Для обычной транскрибации повышены beam size и best-of, включён контекст предыдущих фрагментов; быстрый режим цензуры остаётся облегчённым.
- В AI и Caption Studio отображаются параметры, примерный размер загрузки и назначение Tiny/Base/Small/Medium. Medium скачивается отдельно по запросу. Автовыбор использует Medium, если она установлена, иначе Small, затем Base и Tiny.
- Создание субтитров вынесено в явную кнопку. Добавлена отдельная дорожка субтитров с блоками реплик: переход к таймкоду, перетаскивание и редактирование двойным кликом.
- Добавлена дорожка текстовых надписей: текст, временной диапазон, положение, размер, цвет и стиль. Надписи видны в предпросмотре и прожигаются в экспортируемый MP4 отдельными ASS-слоями.
- Старые проекты без текстовых надписей продолжают открываться: поле text_overlays необязательное.


Restores production source/output cards, duration presets, job filters, results actions, editor media browser and tool tabs, expanded timeline controls, source in/out trim, real highlight browser, drag-to-track and a full AI component dashboard. Native loopback HTTP bypasses system proxies and records diagnostics. Restores global adjustment/effects tracks with static masks, including native draft preview and existing FFmpeg export. Full feature parity and exact mask-keyframe preview are not claimed.

Windows package uses the Native-only CI workflow. An independent portable Python runtime is reconstructed from official distributions when the original pinned vendor ZIP is unavailable. FFmpeg 8.0.1 is pinned by archive SHA256 and upstream source revision; the verified Tiny model is included. This is a new runtime baseline, not a byte-identical copy of 0.41.0. Packaging selects Windows CPython 3.13 x64 wheels explicitly, independent of the CI host Python version. Qwen/Ollama models remain optional and can be installed from AI settings. No main-branch source or release is changed.

## Editorial selection revision 3 (development)
Automatic production now ranks independent Shorts and long edits from shared evidence: anger/conflict/expression cues and coherent monologues for Shorts, screen activity and/or connected speech for long edits. Auto uses cached/installed Whisper when available and lightweight visual sampling; Twitch uses streamed audio and bounded storyboard retrieval, with honest degradation when unavailable. No additional mode or mandatory Qwen call. Existing raw feature caches are reused; candidate revision is bumped. Digest no longer caps action at 30%. Flags are heuristic evidence, not verified emotions/speaker identities or specific game events; real VOD quality and timing remain untested.

Alpha 7: Qt Live Scout controls with existing managed Chromium extension (no embedded web UI), session and telemetry view, markers, VOD alignment and recovery, export-folder settings, persisted production options, three quick presets, production plan viewer, SRT import/export, independent atomic native draft recovery. Live capture is not rewritten: browser tab capture still needs the existing extension and Playwright runtime. Real live streams, physical recording, and GPU timing remain untested.

Alpha 5–6: native WAV microphone recording, track gain/mute/solo, source-time volume automation, fades, clip DSP, exact short DSP audition, eight-voice draft audio playback with real per-voice PCM peaks, ASR captions and 0.2s censor intervals, editable caption cues and styles, built-in and persistent user presets, local font import, audio extraction, duplication, safe clear-after-successful-export, restored pinned Shorts edit-data and non-destructive unpinning. Draft playback clamps amplification to unity and is not the final DSP mix; final render and ASR still use 0.41.3 FFmpeg. Physical microphone and actual GPU playback not yet verified.

Alpha 4: native draft video composition (Qt Quick scene graph, at most four concurrent visible video layers), timeline transport, clip transforms, mirror/opacity/framing, static masks, manual transitions and webcam crop/position. Production webcam preview uses the existing bounded Smart Reframing job and mouse selection on the real captured frame. Exact effect rendering remains the existing FFmpeg path. Draft preview approximates transitions, masks and blur, originally had no audio mix (added in Alpha 5), and does not guarantee frame accuracy or GPU acceleration on a particular driver. More than four layers are rendered on export, not in the draft preview. No speed claim.

Alpha 3: separate QML timeline, up to 16 video and 8 audio tracks, clip drag/trim/split, snap, zoom, undo/redo, media import, export-result source import, native project JSON save/open, real timeline export through the 0.41.3 renderer. The player previews a selected source only, not the layered timeline. Existing audio DSP/mixer, transitions, subtitles, masks, and GPU composition are not exposed in the new editor yet. A native project stores source IDs and requires its original library/database.

Baseline synced to 0.41.3 (Audio Mixer and Automation). Alpha 2 exposes advanced production options, folder source, long editing modes, Split Screen, encoder/model choices, explicit AI installs, selected Shorts pinning and queue progress. Native timeline, microphone, manual webcam crop, caption design, live capture and audio mixer remain to be migrated. No performance gain asserted. The legacy sources are retained.

Native 1.0.0 is a standalone product line maintained on the isolated migration branch. The legacy 0.41.3 application remains unchanged and independent. Native is not a drop-in replacement: the explicitly listed legacy parity gaps remain outside this release.

## Versioning

Native product releases use Semantic Versioning starting at 1.0.0. Compatible fixes increment the patch number (1.0.1), compatible feature releases increment the minor number (1.1.0), and breaking changes increment the major number (2.0.0). Historical Alpha labels below are retained only as development history.

## Architecture
Rust launcher owns the lifetime of the existing Python engine and Qt process; the small C++ Qt host binds asynchronous HTTP JSON to QML. No WebView2, HTML/CSS or web frontend in the new UI. Reuse existing production API, FFmpeg, Whisper, Qwen and SQLite; no model downloads or AI rewrite. Qt Multimedia provides the native source and bounded layered preview; NLE engine selection and Rust media core are still open. Keep the Qt/C++ bridge narrow.

## Implemented
- Real source import and production requests: Twitch VOD/local source, time range, Shorts/long/both, duration/count, analysis modes, captions, speech pacing, censorship, webcam auto, resolution.
- Real sources/exports/jobs via /api/jobs/status, cancel/retry and native media preview with seek/volume.
- Native QML design baseline, no fabricated projects or job results.
- Separate default development data: AppPayload/user_data/native-migration; never run two apps against the same DB. Existing pinned MediaLibrary may remain shared by backend design; do not delete user media. CLIPPER_DATA_DIR explicitly overrides data root; CLIPPER_ROOT locates AppPayload; CLIPPER_PYTHON and CLIPPER_QT_HOST override executables.

## Windows development build
Install Rust stable with MSVC toolchain, Visual Studio 2022 C++ tools, CMake and Qt 6.8+ MSVC x64 with Qt Multimedia.
Use an existing complete 0.41.x vendor runtime (runtime/ alongside AppPayload/); do not commit it. The launcher can also use system Python with dependencies installed for development.
From repository root:
```powershell
.\native\build.ps1 -QtRoot "C:\Qt\6.8.3\msvc2022_64"
.\native\build\app\ClipperNative.exe
```
For a different location set CLIPPER_ROOT to the directory containing AppPayload and runtime. Existing 0.41.3 launcher is unchanged.

## Critical checks only
Build Rust and Qt; launch ClipperStudio.exe --smoke (no backend or jobs); for integration launch ClipperNative.exe with a valid runtime and confirm real backend state, import a short local fixture and queue/cancel a job. No bulk VOD or AI benchmark yet.

## Not migrated
Advanced saved-media editing, native system-window capture (managed browser capture is connected), full-accuracy timeline preview and render-path unification, live full DSP and unbounded audio mix, exact ASS visual parity. These capabilities remain in the legacy 0.41.3 application and are not claimed as Native 1.0.0 parity. A source-only iteration does not produce a new Windows package. Priority: production/optimization first; professional editor second. No changes to main or other branches.

## Parity restoration audit
Baseline: main 1865fd61 (0.41.3). Native implementation restores production cards, editor media/moments, batch segmentation, effects tracks, mask keyframes and interpolated draft preview, project transition options, keyboard navigation, component dashboard. Remaining parity gaps: complete legacy discovery/review parity, full batch webcam/subtitle parity, native GPU effect accuracy, full frame-accurate playback, saved-result editing, native desktop capture, full live DSP/unbounded audio mix, exact ASS parity and other legacy workflows. Do not mark parity complete until actual end-to-end checks pass.

## Additional parity pass
Fixed invalid Flow implicitHeight assignment found by QML startup gate. Restored Native tools for remote discovery/refinement/export, local highlight analysis, monologue discovery and editorial decisions, Director plan display and handoff to timeline. Batch now exposes layout, SRT/burned captions, language, model, gray tint and webcam crop via existing camera dialog. Added project FPS choices (new/empty project only to protect existing timestamps) and corrected automatic-transition preset persistence. Remaining gaps include complete batch preset management, saved-media editing, native desktop capture, full frame-accurate playback, complete waveform filmstrip coverage and editor layout polish. New UI and real workflows require validation.

## Alpha 7.6 editor ergonomics
Native batch export presets use the existing global/source-scoped repository API with apply, create/update, default and confirmed deletion; presets store export options, not time ranges. Restored source thumbnails, cached real audio waveform peaks, track and clip context menus, and three draggable editor panel separators. Waveform decoding is serial, bounded and automatic only for sources up to 30 minutes; longer sources require explicit action. Source thumbnails are representative, not frame-accurate filmstrips. Split Screen and original-webcam masking exposed in batch tools. Full legacy UI equivalence and saved-result editing are still pending.

## Alpha 7.6
Fixed ClipVisual reserved Item.data collision. Added separate exported-video Subtitle Studio with SRT import/edit/save/export, preview using clean master when available, caption style/presets, and re-render via existing backend. New clean-video route serves only registered exports' existing editable masters. Original published MP4 is not overwritten; no promise of removal of already burned captions when the clean master is absent. Real Live Scout capture and full preview fidelity remain open. Real export-subtitle workflow still needs validation.

## Alpha 7.6
Fix Subtitle Studio QML inline AudioOutput syntax. Restore Live Scout health and telemetry detail, signal/evidence labels, manual bookmark shortcut, browser install action, fingerprint alignment progress/cancel and configurable recovery planning. Explicit event selection is validated against the current session; preview and recovery use the same backend range-selection algorithm. No raw live ASR/LLM, native system-window capture or real Twitch validation is claimed. Original browser extension unchanged.

## Alpha 7.6
Native preview transition scheduler follows the FFmpeg renderer's automatic eligibility, exact FPS quantisation, outgoing held frames and dip fades. Shared pure JS mask interpolation and summed per-track peak estimates, monotonic playback clock, frame stepping and source FPS seek targets. CI compares three transition scenarios directly against Python project_transitions. Still draft Qt decoding: not frame-accurate on all codecs, mask feather/ellipse and DSP are not exact live, real hardware performance not measured.

## Alpha 7.7
Restored light/dark workspace themes using the original 0.41.3 CSS light palette; primary pages and shared controls respond to the theme. Media, subtitles and effect colors remain independent of UI theme. Native-only JSON preferences persist theme and panel visibility/size atomically. Reset layout in Settings. CI captures production/editor/AI in both themes. Full visual equivalence and real media preview are not claimed.

## Alpha 7.8 — saved-media workflow
Added direct source-to-editor action in the library, restored edit routing from production and exports (exits batch and expanded timeline modes), protects recovered drafts and existing timeline when reopening saved Shorts. Result imports are anchored to the current project, cursor and track; late results remain in the media library instead of changing an edited timeline. Existing subtitle and censor sidecars use the existing master import path. Native smoke checks editor routing. Full Windows workflow and visual parity still require validation.

## Alpha 7.9 — workspace UX restoration
Restored original workbench SVG navigation glyphs, original section order, source/queue counters, tooltip hints, compact two-row header, clickable live job/AI progress with an active-task menu and queue target highlighting, source search/type filter, and restrained hover animation. The activity model reads existing job/component status only (no added polling); full legacy activity coverage (live sessions and individual API requests), exact original layout, editor glyph coverage, media cards and real Windows UX verification remain pending. Smoke verifies filtering and task ordering/progress semantics.

## Alpha 7.10 — individual workspace polish
Restored aspect-ratio output cards, selective Shorts saving directly in production, unified result cards, source thumbnails and duration, original editor-tool glyphs, source seek/frame controls, speed and mute, logarithmic PCM peak display and track gain fader, mask geometry schematic, cue/censor navigation, AI dependency summary, and honest no-signal Live Scout metrics. Source seeking is approximate, mask diagram is not exact effect rendering, track gain fader commits on release; no live DSP or full visual parity claimed. Global shell unchanged. Windows validation pending.

## Alpha 7.11 — production grouping and media filters
Fixed Alpha 7.10 QML startup regression (invalid MenuItem.help). Restored production-only job filters, collapsible job cards, grouped registered outputs with authoritative manifest filtering, job-scoped Shorts selection/save, stage display, library export search/filter and legacy local-source filter semantics. Smoke tests grouping, discovery exclusions and local VOD filter. Collapse state remains session-local, unregistered legacy output paths remain outside grouped cards; all registered exports remain available in library. No full parity or successful build claimed until CI.

## Alpha 7.12 — timeline editing and monitor interaction
Restored clip-edge trim handles (commit through existing validated updateClip/undo), cross-track movement between unlocked compatible tracks, Ctrl-wheel zoom anchored to pointer, draggable ruler cursor, hour-aware ruler/timecodes, keyboard monitor controls, panel visibility state indicators. Trim and movement respect existing collision and source limits; keyframed masks/sidecars retain existing restrictions. Native smoke checks ruler and track destination mapping. Hardware seek remains approximate; full interaction regression testing pending.

## Alpha 7.13 — audio and mask controls
Added estimated master stereo peaks, peak-zone color and playback control in audio inspector, locked-track protection, and audio-key navigation. Mask geometry now uses shared interpolation at the cursor, bounded interactive schematic move/resize and keyframe insert/update with one undo per gesture. Actual video blur, feather and elliptic sampling remain approximations; master is an upper-bound estimate, not a measured mixed signal; live DSP still pending. Windows interaction validation pending.

## Alpha 7.14 — caption design and editing parity
Restored full caption-design parameters in production, animated 9:16 sample preview, bold/boxed styles and outline color in timeline, missing outline/shadow/accent controls and censor toggle in exported-video editor. Shared cue edit helper preserves word timing for unchanged text and equal-duration shifts; highlight uses actual displayed text and preserves whitespace. Timeline cue search retains original indices. Qt outline and shadow are approximate, censor text is applied at export, and actual ASS parity and full Windows validation remain pending.

## Alpha 7.15 — unified visual controls / GPU readiness
Fixed invalid semicolon following inline validator object in Alpha 7.14. Reused original workbench SVG glyphs via common StudioStyle module and shared native StudioButton for main navigation, editor, AI, settings and individual workspaces; consistent theme colors, sizing, padding, focus, checked/pressed/disabled states and hover transition. Input and combo corner radii aligned. Production shows actual encoder and fallback when reported. Existing NVIDIA NVENC / AMD AMF / Intel QSV / CPU selection and real encoder probing are retained; Windows decoder probe is D3D11VA, not a new NVDEC path. GPU preview and CUDA/NVDEC acceleration remain unverified on physical hardware. No original Python rendering changes. Full visual manual validation pending.

## Alpha 7.16 — production and library parity
Persistent collapsed job IDs and library/production/export filters use atomic bounded UI preferences. Restored job timings, cache hits, webcam warnings, shortage notices, result metadata, new-version and moments routing; no automatic new job on reuse. Library source status, resolution, size, compact actions, context menu, full VOD download, source details and guarded non-destructive deletion via existing API. Export details and job folder action. Current timeline and unresolved recovery protect referenced sources; other saved projects may require reimport. Unregistered legacy results and direct batch-from-export remain pending. CI smoke covers statistics, preferences and filters; real workflow validation pending.

## Alpha 7.17 — multi-selection and atomic group editing
Ctrl-click toggle, Shift-click range on one track, Ctrl+A, Delete, Escape, group duplicate and horizontal move with shared drag offset. Group placement uses a copy, checks track locks, overlap, duration and clip limits before one undo checkpoint. Single-clip trim/split/extract remain single-selection operations; group vertical move and clipboard are pending. CI smoke checks atomic placement, collision rejection, duplication and original preservation. Pointer interaction on real Windows still pending.

## Alpha 7.18 — manual visual feedback
Removed production width cap and reduced margins, reserved scrollbar space in production and inspector ScrollViews, integrated custom window controls and system move/resize into the themed header, embedded the existing blue C mark into both Windows EXEs and Qt window. Promoted webcam auto detection and manual blue frame to main controls, added explicit detection reset and frame-time selection. Existing sampled webcam layout detection is retained, not new continuous motion tracking. Frameless maximize, DPI, taskbar icon and actual camera selection require physical Windows testing. CI builds icon resources; main unchanged.

## Alpha 7.19 — dedicated censorship effects lane
Derived timeline lane appears whenever censor_ranges contains imported or manually added intervals. + Пик and Ctrl+B insert centered 0.2s mute; range move, exact timing edit and deletion are undoable. Existing clean master sidecar, draft serialization and FFmpeg volume-mute pipeline remain authoritative; no duplicate project track or new audible tone. Lane disappears when last interval is deleted. Invalidated timing blocks add/move until corrected; deletion remains possible. Preview uses composition audio and refreshes on censor changes. Smoke tests bounded ranges. Real playback/edit validation pending.

## Alpha 7.20 — clip clipboard and group track movement
Internal session clipboard with Ctrl+C/X/V, copy/cut/paste menu and toolbar. Paste aligns earliest clip to playhead; single-lane selection can target compatible active lane; mixed selection retains original lane IDs. Vertical group movement preserves physical track offset, validates all lane types/locks and collisions before one checkpoint. Media source existence and project limits checked. Clipboard holds clips only, not project-level caption or censor sidecars, and is not the OS clipboard. Vertical drag preview stays on original lanes until drop. CI tests placement and rejection. Windows interaction still pending.

## Alpha 7.21 — AI diagnostics and model selection
Restored installed model choice beyond the fixed install catalogue, Whisper bundle readiness and use restrictions, runtime compatibility guidance, detailed progress, retry and diagnostic copy. Component polling adapts during installs and reports stale status; dependencies refresh after installer revision changes. Ollama status is explicitly last checked, not continuous process telemetry. Installed noncatalogue Qwen tags can be selected but cannot be installed by this UI. Existing on-demand server ownership and model delivery retained. No actual model download or GPU inference tested by CI.

## Alpha 7.22 — Live Scout parity
Recovery preview signature now includes playback delay and manual offset, uses distinct request serials and invalidates on session switch. Restored event search/filter, select visible candidates, score breakdown, chat/speech evidence, capture guidance, audio fingerprint coverage and alignment uncertainty. Backend polls live sessions across pages at adaptive intervals and exposes capturing session in global task menu. Managed Chromium extension remains the capture surface; no new native screen capture or continuous live ASR. Smoke checks recovery key and event filter. Real Twitch session still unverified.

## Alpha 7.23 — batch routing and range preview
Library source and export context menus open Batch Creator with selected source. Dedicated batch import uses published result, retaining already burned captions/censorship, never emits editorImported or modifies the open project. Existing clean-master editor behavior remains unchanged. Added server-calculated segment preview and parameter invalidation, duration/resolution information and guarded selection after async import. Unknown-duration VOD still requires metadata/download before plan preview. Original output files are not modified. Real Windows interaction validation pending.

## Alpha 7.24 — viewport-aware timeline filmstrip
Time-indexed source frame tiles, capped at 24 per visible clip, stable clip-relative grid with debounced scrolling/zoom, horizontal and vertical culling; bounded waveform canvas maps the visible pixels to original source samples. Existing two-decoder thumbnail semaphore and disk cache reused; cache trimmed periodically to approximately 2048 JPGs. These are sampled real thumbnails, not one image for every video frame. No measured speedup or real GPU validation yet. Node gate checks very long clip and viewport bounds.

## Alpha 7.25 — regression hardening
Fixed QML JS flatMap incompatibility found in successful 7.23 CI logs. Added actual Timeline action smoke using temporary synthetic effects clips, covering Ctrl/Shift/all selection, group lane transfer, undo/redo, copy/cut/paste, lock rejection and censorship insert/edit/delete/undo. UI and screenshot CI now fail on QML TypeError/ReferenceError/binding loop diagnostics. Guarded filmstrip initialization and repaint. No actual user files modified by smoke. Real Windows pointer, Twitch, GPU and full audiovisual parity still require separate validation.

## Alpha 8.0 — vendor-isolated GPU acceleration
Windows display-class hardware IDs select the adapter without launching NVIDIA/Radeon control panels or vendor utilities. Auto mode prefers AMD when a Radeon adapter is present and probes only `h264_amf`; if AMF fails it falls back to CPU and does not probe NVENC. NVENC is used only when NVIDIA is the selected adapter (or explicitly selected by the user). Intel QSV remains separate. Long-form D3D11VA probing is pinned by FFmpeg `vendor_id`, never to the system-default adapter. Registry detection and CI tests do not replace validation on physical AMD/NVIDIA hardware.

## Alpha 8.1 — mixed editorial analysis
Default local moment analysis now uses the event-anchored episode engine with transcript-only dialogue/monologue classification combined with audio and low-resolution visual activity. Balanced first-pass Whisper uses beam-size 1; full-quality ASR remains selectable with `fast_asr=false`. Qwen remains optional and is restricted to a source-wide shortlist of 12 candidates by default (hard cap 24), batched four candidates per request. This iteration changes source and analysis logic only; the normal Windows package job is skipped for `[source-only]` commits. No full application build or distributable is produced.

## Alpha 8.1 — UI recovery build
Restored the Create page's two-column layout with the Production panel on the right, including the output summary, start action, job filters and result list. The left-side controls retain the compact ordering used by the earlier layout. Webcam manual selection now queues its preview scan only after the dialog is opened; a delayed queue response is cancelled only when its request token is stale, not because the dialog is still becoming visible. Added UI contract tests for both regressions. The Windows package workflow runs QML startup/capture checks and the packaged application smoke test.

 
## Alpha 8.2 — webcam picker and modal stability

The manual webcam picker now waits until its dialog is open before requesting a frame, guards against duplicate preview requests, and distinguishes a preview queued behind another media task from a failed preview. The dialog no longer closes on an outside click; Escape and the explicit Cancel button remain available. A stale response is cancelled only when its request token no longer belongs to the active dialog.

All custom modal dialogs now share one placement component: they are parented to the application overlay and centered against the application window. Native Windows file/folder pickers remain OS-managed.

Russian hover explanations are available on shared buttons, labels, fields, selectors, checkboxes and numeric controls. The Create page includes explicit descriptions for the production options, including the webcam controls.

This is a source-only iteration. No Python media-analysis, FFmpeg rendering, encoder-selection or export pipeline behavior is intentionally changed.


## Alpha 8.3 — webcam preview request lifecycle

Manual webcam preview requests are serialized across dialog close/reopen. If an earlier request is still waiting for its HTTP response, the newly opened dialog keeps its request pending instead of racing a second POST against the first. A stale response is cancelled and then releases the pending request.

The backend treats a new manual preview for the same source as a replacement: queued previews are cancelled immediately; running previews receive their cancellation event and unwind in the single sequential worker before the replacement runs. This does not bypass duplicate protection for ordinary Smart Reframing jobs or for other sources.

Focused tests cover queued/running replacement, preservation of ordinary Smart Reframing conflict protection, and isolation between sources. CI build and QML startup smoke do not prove physical webcam capture or a real Twitch preview; those still require a Windows user-session check.


## 1.0.0 — monochrome studio redesign

Rebuilt the Native visual system around a premium black/graphite/white palette. The workspace shell, production, editor, AI, analysis, batch, Live Scout, settings, subtitle tools and shared controls use consistent monochrome surfaces, typography, spacing, focus/hover/disabled states and restrained transitions. Added fade between workspace pages, animated control feedback and modal/popup transitions. Timeline media data keeps high-contrast semantic colors: graphite video, violet/pink audio, orange effects, yellow subtitle markers and red censorship intervals; waveform and peak meters use matching signal colors. These saturated colors are reserved for media information, not primary navigation or buttons. Existing editing, production and AI logic is retained. Visual QA still requires review of generated Windows screenshots and real-user interaction.

## 1.0.1

Fixed null crop geometry bindings that caused the QML startup gate to fail before packaging. The webcam preview behavior on actual Windows media remains to be verified.

## 1.0.2

Fix camera preview cancellation caused by the inactive second camera dialog receiving another dialog's queue signal. Only the request owner can cancel its late response.


## 1.0.3

Fixed grouped Shorts selection: a local result-list variable shadowed the imported scoring function `ranked`, causing `UnboundLocalError` before export. Added a focused regression test to the critical editorial gate. Clarified the separate source-analysis action label; completed Shorts remain listed as vertical export cards when the production job succeeds.


## 1.0.4

Fixed camera preview queue ownership: dialogs now ignore queue notifications for requests they did not submit, while still cancelling their own stale request after closing or reopening. This prevents one camera dialog from cancelling another dialog's preview. Corrected the compact-text UI contract for the renamed "Анализ моментов" action. Re-runs the complete critical gate and native Windows package build.


## 1.0.5

Simplified media-to-editor actions. Library sources now use one action that opens the editor and inserts the source on the timeline. Editor media-browser files and detected moments likewise use one action that inserts the full source or selected moment into the timeline while opening source preview. Removed duplicate preview-only actions that navigated to the editor with an empty timeline.


## 1.0.6

Restored result thumbnails on the production home screen. Native export cards now display a cached frame extracted from the finished MP4, with portrait previews for Shorts and landscape previews for long-form exports. Added a dedicated local export-thumbnail endpoint and Qt URL binding. Corrected the media-action regression test so it only forbids the removed preview-only action on media tiles, not unrelated Play controls elsewhere in the application.


## 1.0.7 — отдельные аудиодорожки и предсказуемое открытие Shorts

- Видео и звук локального видеоматериала автоматически размещаются на отдельных связанных дорожках. Перемещение, обрезка, разрез, дублирование и удаление связанного клипа сохраняют синхронизацию. Старые проекты мигрируют со встроенного звука на отдельную аудиодорожку при открытии.
- Дорожки видео, аудио и эффектов остаются раздельными. Волновая форма показывается на аудиодорожке. Отдельная полоса приглушения всегда видима; быстрый маркер приглушает исходный звук на 0,2 секунды, интервалы остаются редактируемыми и обратимыми.
- Открытие результата через «В монтаж» создаёт чистый проект только с выбранным Shorts. Предыдущий проект сохраняется в истории отмены Ctrl+Z. Медиабраузер остаётся открытым, чтобы добавлять другие видео, аудио и моменты.
- При воспроизведении исходного клипа курсор монтажной следует за позицией плеера; ручное перемещение курсора по-прежнему перематывает исходник.
- Карточка результата больше не содержит «Смотреть». «Экспортировать» открывает системный диалог сохранения готового MP4 в выбранную папку; повторный рендер не запускается.
- Сохранена AMD-first политика Alpha 8.0: Auto при обнаружении Radeon проверяет AMF; при отказе использует CPU и не запускает проверку NVENC для AMD-адаптера. Реальный GPU/драйвер проверяется на целевом ПК отдельно.
- Проверки включают QML startup/screenshot smoke, контракты редактора, Rust launcher, пакетный запуск и критический экспортный путь. Сборка не подтверждает физическую работу конкретной видеокарты или аудиоустройства.
- Исправлен QML runtime-дефект предпросмотра: `CompositionPreview.stop()` останавливает воспроизведение и DSP; добавлен отдельный регрессионный контракт.


## 1.0.8 — больше Shorts и кадрирование по умолчанию

- Максимальное число Shorts за одну задачу увеличено с 20 до 200. Лимит согласован между интерфейсом, проверкой параметров, JobManager и алгоритмом отбора. Фактическое количество по-прежнему зависит от числа пригодных эпизодов, найденных в исходнике.
- Для автоматического производства Shorts режим кадрирования по умолчанию — «Вписать»: весь исходный кадр остаётся видимым, свободные области заполняются размытым фоном. «Заполнить» остаётся доступным для ручного выбора и обрезает края.
- Быстрые пресеты игровых и разговорных Shorts также используют «Вписать». Явно сохранённая пользовательская настройка кадрирования не перезаписывается.
- Добавлены целевые регрессионные проверки для генерации более 20 Shorts, согласованности лимита и режима contain.


## 1.0.10 — предпросмотр проекта и точность кадров

- Исправлено воспроизведение проекта: кнопка теперь запускает и останавливает таймер предпросмотра, а часы воспроизведения перезапускаются при старте. Соотношение сторон предпросмотра берётся из настроек проекта.
- Рендер монтажной последовательности теперь выравнивает каждый клип и итоговый файл по точному числу кадров проекта. Если исходный поток заканчивается на пару кадров раньше заявленной длительности, последние кадры удерживаются, а итоговый CFR-файл ограничивается точным количеством кадров.
- Карточки файлов увеличены по высоте, чтобы строка действий полностью помещалась внутри карточки.
- В пакетный контроль качества добавлен реальный FFmpeg-тест: исходник на 993 кадра должен дать проектный экспорт на 995 кадров.


## 1.0.10 — timeline drag, automatic transitions and short-fragment grouping

- Clip drag no longer lets the parent Flickable steal the pointer gesture. Snap logic ignores the selected clip's linked audio/video partner and does not snap a clip back to a playhead that is already inside that clip.
- Splitting uses one exact source/timeline boundary for both halves. The second half starts exactly where the first half ends, avoiding sub-frame gaps and black seams. The split halves retain the automatic-transition marker.
- Automatic dissolve is enabled by default for newly inserted clips and legacy clips without an explicit manual transition. Explicit manual transitions remain untouched. Adjacent pieces of the same source remain a clean continuous cut rather than an unnecessary crossfade.
- Shorts assembly now accepts fragments up to the requested minimum duration (including 15-second fragments), joins adjacent sub-minimum fragments or strongly related transcript fragments when their combined duration fits the maximum, and ranks a completed group ahead of its too-short constituent clips.
- Episode selection revision bumped to 5. Added regression coverage for clip drag/snap, exact split continuity, automatic dissolve and three 15-second fragments producing one 45-second Short.
