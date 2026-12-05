# Third-party notices

## OpenCut Classic

This application adapts selected timeline concepts and small utility patterns from OpenCut Classic:

- Timeline scale and pixel/time conversion approach.
- 120,000 ticks-per-second media timebase and frame-aligned snapping.
- Adaptive timeline ruler tick/label intervals.
- Track rows, clip trim handles, keyframe indicators and effect lanes.

Repository: https://github.com/opencut-app/opencut-classic
Relevant source areas: `apps/web/src/timeline/scale.ts`, `apps/web/src/timeline/pixel-utils.ts`, `apps/web/src/timeline/ruler-utils.ts`, `apps/web/src/timeline/components/timeline-element.tsx`, `apps/web/src/timeline/components/layout.ts`.

The original OpenCut Classic project is licensed under the MIT License. The adapted implementation in this application has been rewritten for the existing vanilla JavaScript + Python + FFmpeg architecture. The OpenCut React application and Rust/WASM compositor are not bundled.

Copyright 2025-2026 OpenCut

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the “Software”), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED “AS IS”, WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Faster Whisper portable runtime
- faster-whisper 1.2.1 and Python dependencies: license files in runtime/whisper package metadata.
- Tiny model: Systran/faster-whisper-tiny, revision d90ca5fe260221311c53c58e660288d3deb8d356, MIT. Original Whisper license and conversion model card are under models/whisper.
- Microsoft Visual C++ runtime DLLs are application-local x64 libraries from Microsoft's v14 redistributable 14.52.37029. No system-wide installation is launched by Clipper.

## Bundled OpenCV
- OpenCV Python Headless 4.14.0.94 (Windows amd64 abi3 wheel), Apache-2.0. Haar Cascade XML assets and third-party notices included in runtime/vision/cv2; wheel metadata under runtime/vision.

## Subtitle Studio fonts

Open Sans ExtraBold (Google Corporation, Apache-2.0); Noto Sans Bold and Noto Serif Bold (Google/Noto project, see distribution copyright notice). The original unmodified font files and license texts are included in caption_fonts/.
