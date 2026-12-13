# Saber — Python desktop companion

Double-click **Start Saber.cmd**. No Rust build or compiled application is needed.

The companion runs in Python 3.11+, uses Tkinter for its transparent desktop window, and runs your existing Qwen3.5 model locally through Ollama. Your original images, voice recordings, model and llama.cpp files are preserved. Ollama imports the model into `model/ollama`; the first import uses additional disk space but does not download new model weights.

## Use

- Drag the character or ARTORIA heading to move her. Drag the bottom-right corner to resize.
- Type in the box and press Enter. Shift+Enter adds a line.
- Microphone listens for one phrase, then puts the transcription in the box for you to review and send. Answers are text; no generated speech.
- Click Saber to see her react. Enable the selected recorded voice clip in Settings if desired.
- Small reduces the character area. The minus button hides to the system tray; click the tray icon to restore her.
- The × button quits the app and stops its model server. An independently running Ollama app is not stopped.
- **Ctrl+Alt+Esc** cancels the current request or action sequence, including when the window is hidden. Completed actions are not undone.

## Computer control

Try: **Open Notepad and type: Our contract is formed.**

Supported actions include opening configured apps and websites, finding windows and text fields, typing, invoking buttons, clicking observed coordinates, scrolling and common keyboard shortcuts. Each request is checked against a fixed tool schema. The model cannot submit arbitrary shell commands or executable paths. Window process IDs and accessibility control identities are checked before actions.

When Ask before actions is enabled, review cards show the requested action. Allow once executes it; Decline stops the task. Turning that setting off enables automatic execution of all supported tools. Add app aliases and executable paths in Settings.

Computer control uses Windows accessibility. Visual screenshot interpretation uses your supplied matching vision projector, imported together with the base GGUF into Ollama. Protected/elevated apps and some custom controls may not be accessible. The app reports failures instead of treating dispatched input as confirmed success.

## Personality, animation and audio

Edit `persona.txt` to change her character. Settings → Memory stores your preferences locally. She is a fictional Saber persona with reasoned opinions, not a claim of consciousness.

The nine-expression sprite sheet supports idle/blinking, listening, thinking, replying, clicked/surprised, happy, concerned and angry expressions, with subtle breathing. This is sprite animation, not a Live2D rig. Your existing MP3s can be selected and previewed in Settings; random reply voice lines can be enabled separately from click reactions. Recordings are random, not generated speech or matched dialogue.

Microphone input uses faster-whisper with the multilingual small model, running locally on the CPU. The speech model is downloaded once to model/whisper. Microphone permission and hardware must be available. Optional wake listening recognizes addressed Saber commands locally. There is no voice cloning or saved microphone recording.

## Installation on another Windows machine

1. Install Python 3.11 or newer with Tkinter.
2. Install Ollama from its official distribution.
3. Run `setup-python.cmd` to install the Python dependencies, including faster-whisper and sounddevice. They use prebuilt packages; no Rust or C++ build is required.
4. Keep the `model`, `animations`, `voice`, `scripts`, `companion`, `python_vendor`, `saber.py` and `persona.txt` paths beside the launcher.
5. Double-click `Start Saber.cmd`.

The current machine already has the needed Python packages and Ollama installed. Pillow and pystray were initially considered, but are not used by this version. PNG rendering, tray support, audio playback and screenshots use built-in Python/Tk or Windows facilities.

## Local files

- `data/python-settings.json`: preferences, app aliases and window position.
- `data/python-history.json`: conversation history.
- `data/python-actions.jsonl`: action arguments and results, including text read or entered.
- `data/python-server.log` and `data/model-import.log`: model diagnostics.
- `data/python-status.json`: current readiness and status.
- `data/tests/`: isolated test documents.

No conversation or screen data is sent to a cloud service. The model endpoint binds to localhost. The Ollama local endpoint does not use authentication; do not expose its port to a network. Review local logs before sharing them because they may include private text.

## Troubleshooting

If startup fails, inspect the notice and `data/python-server.log`. A second Saber instance can conflict with port 18765. Close the other instance before retrying. Use Settings → Retry model startup after resolving a startup error.

If the window is off-screen, close Saber and set `geometry` in `data/python-settings.json` to `520x780+100+40`.

If text entry cannot obtain focus, select the target app manually and retry. App accessibility and local-model reasoning are imperfect; review each proposed action.

Developer checks: `python -m unittest discover -s tests -v`. The optional `tests/desktop_smoke.py` opens a fresh test document and verifies typing/read-back/save; `tests/model_smoke.py` starts an isolated local-model connection and checks streaming chat. These tests deliberately perform real local actions when invoked.

## New companion controls

- Animated typing dots appear above Saber while she thinks and writes.
- Settings: enable or disable a random voice line with each reply. Volume is shared with click reactions.
- Chat box opacity changes only the panel; Saber stays opaque. Dragging and resizing keep both together.
- Free RAM unloads the local model from RAM/VRAM. The next request reloads it. Conversation and saved preferences remain.
- New chat clears conversation history while preserving separate saved preferences.
- Picture attaches one PNG/JPEG (up to 15 MB) for the next message. Image bytes are not saved to history.
- The supplied Qwen3.5 GGUF and mmproj-Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-BF16.gguf are imported together as saber-local-vision. Screen access enables screenshots for computer tasks; action review remains enabled.
- Microphone listens for up to 15 seconds, finishing after a pause. Review the transcript before sending. Stop cancels recording or transcription. Speech inference runs in a separate process and releases its memory afterwards.

Vision recognition and model unloading are checked by tests/vision_smoke.py. The local speech fixture transcribed accurately as Hello Saber. Open the Notebook. Live microphone accuracy depends on the Windows default input device and background noise.

## Hands-free controls

- Turn off Ask before actions to execute supported computer actions automatically. Window validation, target inspection, action logs and cancellation remain active.
- Live screen context captures the desktop every two seconds into a single replaceable memory buffer. The latest frame is supplied to the local model at every reasoning step; it is not a continuous video stream and does not initiate tasks by itself. Disable live screen or screen reading to stop it. No screen recordings are saved.
- Wake: on listens for an addressed phrase such as Saber, open Notepad. Saber alone opens a ten-second command window. Commands are sent automatically; speech without an addressed wake phrase is ignored. English Saber and Sabre spellings are recognized.
- The microphone status shows preparation, wake readiness, or command listening. Recognition runs locally with Whisper small, voice activity filtering and a noise-adaptive phrase detector. Select the correct device and en/ar/auto language in Settings > Microphone.
- Listening pauses during model tasks, manual microphone use and voice playback. Ctrl+Alt+Esc stops actions and turns wake listening off. Wake: off closes the microphone process. Free RAM also disables wake listening so the speech model is released.
- Animated magical background adds flowing blue ribbons, drifting gold lights and a subtle moving blue glow behind the conversation. It can be disabled in Settings.

Checks: tests/live_screen_smoke.py verifies refreshing frames and the screen-access switch. tests/agent_smoke.py --automatic verifies a complete isolated Notepad task without an approval dialog. Wake phrase matching and speech-file transcription are tested; live accuracy still depends on your microphone and room noise.

## Command reliability update

Single app commands such as Open Chrome and Close Discord use a direct verified path, without asking the language model to navigate the taskbar. Chrome and Discord installations are discovered automatically. Closing is graceful: save prompts are preserved, and tray apps may remain running. Multiple matching windows require clarification.

Complex tasks start with a fresh window list. Screen context stays ahead of the current request and action results. Accessibility inspection scans larger trees and prioritizes actionable controls; stable control identities survive index changes. Repeated identical write/focus actions are limited, and current observations remain valid JSON instead of being cut mid-field.

## Sharper screen reading

Screen context now follows the active app and uses a sharp window render when supported, retaining the last external app while you type to Saber. Region zoom and exact accessibility text reading help with small details. If native window rendering is unavailable, captures identify the visible-desktop fallback.

Settings > Model & vision lets you choose the installed alternative qwen3.5:9b and preview the image Saber currently sees. Model changes apply after restarting. The existing model remains the default because it matched or exceeded the alternative on the local comparison. The working context is now 12,288 tokens, with bounded tool history.

Saber temporarily yields its always-on-top position during tasks so target apps can receive clicks. Visual clicks and zooms use normalized coordinates converted by the app, with screenshot freshness and window-position checks.

See VISION_REPORT.md for test results and limitations.
# Mini Saber / gold HUD design

## Audio and conversation controls (latest)

- Idle comments now wait 20 seconds after a comment finishes (generation time is additional). Busy, listening and unsent-draft states still pause automatic comments.
- **Comment now** on the mini frame or main panel requests a fresh active-screen reaction, even with automatic comments switched off. Screen permission is required.
- Audio starts muted on every launch. Click the mic to record one phrase; it mutes again when the phrase is complete. Click it while recording, or use **Mute**, to stop audio input. Muting also stops wake-word listening and discards a canceled transcript.
- Settings → Microphone offers `microphone` and `desktop` sources. Desktop requires a Windows-exposed Stereo Mix/loopback recording device; this does not install a new loopback driver. Microphone mode rejects recognized mixer/virtual-loopback devices and never silently falls back to another input. Choose your physical microphone explicitly. Speaker sound reaching a physical mic is acoustic leakage; use headphones to prevent it.
- Settings → Model & vision offers **clean / bold** character tone. Bold allows swearing, teasing, and non-graphic adult humor; it is not a fully unrestricted explicit-content mode. This installation currently uses official Qwen3.5 4B for speed.

Hardware verification of this update could not run: automatic approval review failed because the account usage limit was reached. Source changes and non-hardware regression checks are separate from that blocked device test.

## Task visibility, sending, and spontaneous comments

Saber remains topmost during tasks when Always on top is enabled. For pointer actions, the interface moves aside if it covers the exact click location, without hiding the character. Settings changes no longer drop topmost merely because a task is running.

Discord text entry uses keyboard events so its composer updates properly. The new `send_message` tool requires explicit send intent, checks the exact draft, and presses Enter once. Draft-only instructions do not authorize this tool. Failed draft verification does not press Enter; repeated identical sends within a task are blocked. Enter delivery is not claimed as confirmed message delivery until the conversation is inspected.

Settings → Model & vision → **Occasional spontaneous screen comments** enables idle reactions, roughly no more than once per two minutes. Live screen reading must be enabled. Replies can express a specific opinion, gentle humor, or concern, without quoting private messages. This character behavior is not a claim of human feelings or consciousness. The commentary path has no action tools and cannot send messages, click, or type. New user commands and microphone input cancel background generation. Hidden-to-tray, busy, and typing states suppress comments. Free RAM also disables spontaneous comments to avoid immediately reloading the model. Background vision uses some GPU time; turn the option off for quiet play or maximum performance.

Tests: 31 regression tests, live local-model tool-choice check (no real message sent), real keyboard/Enter fixture with draft and failed-readback checks, synthetic game-comment test, and mini overlay visibility/avoidance checks. The Discord transport fix was tested with a disposable composer, not by messaging a real Discord contact.

The companion now starts in a draggable mini view by default. Drag the character or message frame to reposition it. Click the character (without dragging) to open the full conversation. The main header's **Mini** button returns to the small view. Position and chosen view are remembered. Right-click the mini frame for settings, hide-to-tray, and quit.

Type in the small message field and press Enter or the arrow. Replies stream into the scrollable bubble above Saber. Click the gold mic button to record a phrase and send its transcription automatically; the full app's Microphone button still offers review before sending. Stop cancels listening/actions. Mini and full views share one model, history, and speech pipeline.

The supplied chibi PNG is stored at `animations/saber-mini.png`. Both views use a dark charcoal and pale-gold HUD with angular borders, a perspective grid, a breathing character, and a subtle mic scan/glitch effect. Turn off Animated magical background to disable those ambient effects. Original artwork and voice files are retained.

Validation: mini typing and streamed replies, simulated voice transcription and mic errors, dragging versus click-to-open, view switching, restored monitor placement, and topmost suspension were checked. Live speech recognition still depends on the existing selected microphone and Whisper configuration; no new speech model is needed. Restart the companion to load this redesign.

# Whole-desktop overview

Always-on-top now refreshes the panel and character window ordering once per second without activating them or taking keyboard focus. It respects the toggle, hiding/minimizing, and temporary suspension during computer tasks. Tested against a competing topmost test window; not verified inside a Steam game. If a game uses exclusive fullscreen and hides Saber, try its Borderless Windowed display mode. This is a normal desktop overlay, not an injected game overlay.

Ask “Look at my whole desktop” to use the on-demand `desktop_overview` tool. It captures the visible desktop across all monitors, capped at 1280 pixels on the longest edge. Hidden content is not revealed. For exact text and actions, Saber can inspect or capture the relevant window at higher detail. Screen-reading permission is required.

The live preview remains focused on the active app; ordinary computer tasks do not automatically receive the desktop overview. This avoids adding a full-desktop image to every reply. Capture tested at 0.16 seconds on this machine; model interpretation adds variable time when requested. The test image stayed in memory and was not saved. All 26 unit tests passed.

# Downloaded Qwen 4B model

In Settings → Model & vision, select `saber-qwen3.5-4b-uncensored`, save,
then restart Saber. The existing selection is not changed automatically.
The supplied GGUF is stored in `model/` and imported into Saber’s local Ollama
storage. It uses the installed Qwen3.5 4B vision encoder, not the 9B projector.
An actual image request passed; this is a basic compatibility check, not a
guarantee of screen-reading or computer-control accuracy.

