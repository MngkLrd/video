# Решение архитектуры 0.41.3: WebView2 + нативные компоненты
Дата: 05.12.2026.

## Решение
Не мигрировать весь UI в данный момент. Текущая оболочка — Go/Win32 + WebView2, интерфейс JS/CSS, GPU compositor, локальный Python API, FFmpeg, Whisper/Ollama. Стрим-анализ, транскрипция и экспорт преимущественно идут вне WebView2. Переход только с Go на Rust не ускоряет эти операции сам по себе.

| Вариант | Плюсы | Затраты/риск |
|---|---|---|
| Текущий | Сохраняет UI, GPU preview, drag/drop, native bridge, быстрые итерации | Нужны замеры DOM, audio/video decode, памяти и времени кадра |
| Tauri 2 + Rust | Хороший системный bridge, Rust tooling | На Windows остаётся WebView2; переписывание оболочки без доказанного выигрыша |
| Rust + Slint/wgpu | Нативный UI, GPU textures, потенциальный контроль таймлайна | Перенос HTML/CSS/JS, отдельные codecs/audio preview, события, DPI, accessibility, пакетирование; проверить лицензии |
| Qt/QML + C++/Rust bridge | Зрелый native GUI/multimedia, FFmpeg backend | Новый UI/toolchain, cross-platform media details, зависимости и лицензирование |

## Стратегия без регрессий
1. Оставить UI и API контракт. Стабилизировать монтажку, измерять CPU/GPU/RAM, кадровое время, задержку seek/trim; раздельно скорость обработки Twitch/Whisper/FFmpeg.
2. Выносить узкие места в нативные модули только после профилирования (например, parser/cache, PCM/DSP, прокси/медиа-таймлайн, аппаратный декод). Rust допустим для изолированного процесса или FFI с versioned API; сохранять CPU fallback и отмену. Сначала тесты эквивалентности, затем A/B на том же VOD.
3. Нативный UI прототипировать на отдельной ветке, если измерения покажут нехватку WebView2: воспроизведение 2+ слоёв, 30/60 fps, pinch/drag, метры, 16 GB, AMD. Только после сравнения принимать миграцию. Не переписывать проект без подтверждённого выигрыша.
4. Сохранить существующую продуктовую очередность: монтажная → принятие пользователем → AI Director 2.0. Не обещать ускорение без замеров.

Источники:
- Tauri WebView: https://v2.tauri.app/reference/webview-versions/
- WebView2 performance: https://learn.microsoft.com/microsoft-edge/webview2/concepts/performance
- Slint renderer: https://docs.slint.dev/latest/docs/rust/src/slint/lib.rs
- Qt Multimedia FFmpeg: https://doc.qt.io/QT-6/advanced-ffmpeg-configuration.html
