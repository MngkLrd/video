# v0.15 — Managed Tab Capture Architecture

## Decision

Use a Playwright-managed persistent Chromium profile plus a bundled Manifest V3 extension. Playwright launches and owns the browser lifecycle; the extension performs the actual media capture.

Do not attempt to automate capture by scraping the Twitch DOM or by recording the whole desktop. Do not rely on the current app page's getDisplayMedia picker for the main workflow.

## Why Playwright Chromium

Playwright supports loading unpacked extensions in Chromium using a persistent browser context and the extension-loading command-line arguments. Current Google Chrome and Microsoft Edge builds have removed the command-line flags required for side-loading unpacked extensions, so the managed browser uses Playwright's bundled Chromium instead.

The profile is dedicated to Clipper and persists under the application's user_data directory. Twitch login cookies survive app restarts. It does not reuse the user's everyday Chrome profile.

## Components

1. Python BrowserCaptureManager:
   - creates a per-install extension token;
   - copies the bundled extension into user_data;
   - writes runtime-config.json with local app URL and token;
   - launches Playwright Chromium using launch_persistent_context;
   - maintains a dedicated profile and closes it with the app.

2. MV3 extension:
   - action popup is the explicit user gesture;
   - service worker validates the active tab is Twitch and calls chrome.tabCapture.getMediaStreamId(targetTabId);
   - offscreen document consumes the stream ID through getUserMedia;
   - AudioContext analyser samples local audio and connects to destination so the user continues hearing the Twitch tab;
   - offscreen video element samples low-resolution frames and crops the selected chat ROI;
   - only scalar audio/video metrics and the selected chat crop are sent to the local app.

3. Local Python app:
   - creates an armed Live Scout session before browser launch;
   - capture-start is reset at the actual moment the extension obtains the stream;
   - accepts authenticated extension telemetry;
   - stores events in the existing LiveScoutManager / SQLite model.

## User workflow

1. Start Live Scout in the app.
2. App launches its managed Chromium window and navigates to Twitch (or the selected channel).
3. User signs in once in this dedicated profile.
4. User opens the stream, pins the Live Scout extension from the Extensions puzzle menu and clicks Capture this tab.
5. User returns to the captured Twitch tab and selects the chat region through the extension popup.
6. User can switch to other tabs, other windows and other applications. The selected Twitch tab remains captured as long as it remains open and on Twitch.
7. User stops from the extension popup or from the app.

The selected Twitch tab must not be closed or navigated/reloaded. To avoid requesting the broad `tabs` permission, the extension deliberately stops on any full navigation of the captured tab, even if the destination is another Twitch route. Switching to another tab is not a stop condition.

## Capture details

- Uses chrome.tabCapture.getMediaStreamId from the extension service worker after an explicit extension action.
- The stream ID is consumed by an Offscreen Document. Chrome 116+ supports a service-worker-created stream ID being consumed by an offscreen document of the same extension origin.
- Audio is sampled locally every 100 ms: RMS, peak, zero-crossing rate and broad speech-band energy ratio. Metrics are aggregated and posted approximately once per second.
- Audio is routed to AudioContext.destination to preserve playback.
- Video is sampled locally at approximately 1 fps at 160x90 for frame-difference activity.
- Chat ROI is selected with a content-script overlay. The offscreen document crops that rectangle from the tab-capture video and sends a small JPEG to local OCR about every two seconds.
- No raw audio, full video frames or full-stream recording are sent to the local server.
- No Whisper or LLM runs during the live broadcast.

## Session timing and failure handling

- Starting Live Scout creates an armed session.
- The actual started_at and capture_started_at values are reset when the extension successfully starts the MediaStream.
- An armed session can remain pending for 30 minutes to allow first-time Twitch sign-in.
- Once capture starts, telemetry loss for 90 seconds marks the session interrupted.
- Closing the captured tab or navigating it away from Twitch stops the extension stream and ends the session.
- Stopping from the app is detected by the next telemetry response; the offscreen document then closes its capture.
- Extension API requests require a per-install random token and the fixed extension origin. CORS preflight is scoped to that origin.

## Fallback

The old getDisplayMedia flow remains as a secondary UI action for cases where the managed browser cannot be installed or launched. It does not provide the same background-tab guarantee and is not the recommended Live Scout mode.

## Explicit limitations

- The managed Chromium requires a one-time Playwright browser download via install_browser_windows.bat.
- The Twitch profile is separate from the user's default Chrome/Edge profile.
- The user must pin the extension from the Extensions puzzle menu if it is not already visible.
- The extension requests `activeTab`, `tabCapture`, `offscreen`, `storage` and `scripting`, but does not request the broad `tabs` permission.
- Capture is scoped to a Twitch tab. It stops if the selected tab closes or navigates away from Twitch.
- Audio availability depends on the selected tab and browser. If audio is unavailable, video/chat signals may continue.
- Minimizing the entire Chromium window, system sleep and aggressive Windows power-saving behavior still require target-machine testing.
- No local media ring buffer is saved; if no VOD archive exists, event metadata alone cannot recreate footage.
- Real Windows smoke test is still required. Automated tests use mocked Playwright lifecycle and do not claim a real tabCapture run.
