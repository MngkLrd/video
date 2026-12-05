# Third-party Windows runtime

- The Windows executable uses Go, go-webview2, go-winloader and golang.org/x/sys. See the included notices and `desktop/go.mod`.
- CPython 3.13.11 embeddable Windows x64 is from [python.org](https://www.python.org/ftp/python/3.13.11/python-3.13.11-embed-amd64.zip). License and notices are in `runtime/LICENSE.txt`. The app adds its directories to `runtime/python313._pth`.
- Python package licenses are in `runtime/site-packages/*.dist-info`. Packages are NumPy 2.5.5, yt-dlp 2026.11.23, certifi 2026.11.20 and pip 26.3.
- FFmpeg and FFprobe 9.1 essentials x64 are unmodified programs from the [Gyan.dev builds](https://www.gyan.dev/ffmpeg/builds/#release-builds). This FFmpeg build is GPLv3. See `runtime/ffmpeg/LICENSE` and `runtime/ffmpeg/README.txt` for the upstream build configuration and linked libraries. The corresponding FFmpeg tree at revision 74e4393595 is included as `ffmpeg-source-74e4393595.tar.gz`.
- The [Microsoft WebView2 Evergreen bootstrapper](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution#deploying-the-evergreen-webview2-runtime) is included in `runtime` for Windows installations missing the runtime. WebView2 is a Microsoft system component.
- OpenCut Classic's MIT attribution is in `AppPayload/THIRD_PARTY_NOTICES.md`.
