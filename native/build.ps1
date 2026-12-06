param([string]$QtRoot = $env:QT_ROOT_DIR)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$build = Join-Path $root 'build'
$out = Join-Path $build 'app'
if (-not $QtRoot) { throw 'Set QT_ROOT_DIR to Qt 6.8+ MSVC x64 (with Qt Multimedia).' }
$qt = (Resolve-Path $QtRoot).Path
& cargo build --release --manifest-path (Join-Path $root 'Cargo.toml') --target-dir (Join-Path $build 'rust')
if ($LASTEXITCODE -ne 0) { throw 'Rust build failed' }
& cmake -S $root -B (Join-Path $build 'qt') -A x64 "-DCMAKE_PREFIX_PATH=$qt" "-DCMAKE_RUNTIME_OUTPUT_DIRECTORY_RELEASE=$out"
if ($LASTEXITCODE -ne 0) { throw 'Qt configuration failed' }
& cmake --build (Join-Path $build 'qt') --config Release --parallel
if ($LASTEXITCODE -ne 0) { throw 'Qt build failed' }
Copy-Item (Join-Path $build 'rust/release/ClipperNative.exe') $out -Force
& python (Join-Path $root 'embed_icon.py') $out
if ($LASTEXITCODE -ne 0) { throw 'Application icon embedding failed' }
& (Join-Path $qt 'bin/windeployqt.exe') --release --qmldir (Join-Path $root 'ui') (Join-Path $out 'ClipperStudio.exe')
if ($LASTEXITCODE -ne 0) { throw 'Qt deployment failed' }
$fontDir = Join-Path $out 'lib/fonts'
New-Item -ItemType Directory -Force $fontDir | Out-Null
Copy-Item (Join-Path $root '../AppPayload/caption_fonts/NotoSans-Bold.ttf') $fontDir -Force
Copy-Item (Join-Path $root '../AppPayload/caption_fonts/LICENSE-Noto.txt') $fontDir -Force
Write-Host "Native development build: $out"
