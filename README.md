<p align="center">
  <img src="animations/icon-portrait.jpg" width="160" alt="Saber">
</p>

<h1 align="center">Saber</h1>
<p align="center"><b>An AI desktop companion who lives on your screen, talks back, and can use your PC for you.</b></p>

---

Saber sits on top of your windows as an animated character. She chats in her own voice and personality, notices what you're doing, reacts with moods, and when you ask, she takes over the mouse and keyboard to get things done.

## What she can do

- **Talk like a person.** Short, dry, in-character replies. She remembers the things you tell her to remember.
- **Use your computer.** Start a message with `5` and it becomes a task: `5 open spotify and play lofi`, `5 open notepad and write a shopping list`, `5 reply to my last discord message`. She opens apps and sites, types, clicks, scrolls and checks her own work.
- **See your screen.** She can comment on what you're doing, or focus on one part of the screen you frame for her.
- **Listen and speak.** Use the microphone to talk to her. She can answer out loud with a Windows voice or a cloned voice.
- **Have moods.** She gets happy, bored, sleepy or annoyed (poke her too much and find out), and it shows on her face.
- **Shrink into a desktop pet.** She walks along your taskbar, and you can pick her up and throw her.
- **Extras:**
  - Reminders and a day planner
  - Chess against her
  - An Arabic interface
  - A Tools app with a video downloader and converter

## Install (Windows 10/11)

1. **Download** this repo: green **Code** button → **Download ZIP**, then unzip it anywhere. Or use `git clone`.
2. Double-click **`Install.cmd`**. It:
   - installs Python if you don't have it
   - installs Saber's libraries
   - offers to install **Ollama** (the free local AI she thinks with)
   - adds a **Saber** shortcut to your desktop
3. Saber starts and asks what to call you.
4. On her first start she downloads her brain, a few GB, one time only. After that, just double-click **Saber** on your desktop.

> You don't need a strong PC: the default model runs on most machines. If you have an NVIDIA GPU it'll be faster.

## Choosing her brain

Go to **Settings → Model & vision** and pick one:

| Option | Good for |
|---|---|
| **Ollama** (default) | Free, private, everything stays on your PC. Pick any Ollama model; she downloads it herself. |
| **Cloud API** | Weak PCs, or when you want the smartest replies. Paste a key from Google Gemini, Groq, OpenRouter or OpenAI. |
| **llama.cpp (CUDA / Vulkan)** | Advanced users with their own `.gguf` models and llama.cpp build. |

## Add a model or a voice: just drag it in

- **New brain:** drag a `.gguf` chat model (Qwen, Llama, Gemma…) onto Saber, or put it in the `model` folder and start her. She registers it and switches to it, and she loads it into Ollama on her own. Drop its `mmproj-….gguf` vision file too and she can read your screen with it.
- **New voice:** drag an `.mp3`/`.wav` onto Saber. She asks whether to use it as her **speaking voice** or as a **voice line**. A cloned voice needs your permission tick and a one-time voice-engine install (about 3 GB), which she offers to start for you.
- **Image models** (`.safetensors`, Flux/SD `.gguf`) dropped on her open the IMAGINE studio.

## Using her

- Type in her box and press **Enter**. **Shift+Enter** starts a new line.
- `5 ...` = do something on the PC. Anything else = just chatting.
- **Ctrl+Alt+Esc** stops whatever she's doing, instantly.
- **Settings → Ask before actions** (on by default) shows you every click and keystroke before she does it.
- Drag her to move her. **Mini** switches to the pet. The tray icon brings her back.
- Edit **`persona.txt`** to change her personality. `{user}` is replaced with your name.

## Privacy

Everything she knows about you stays in the `data/` folder on your PC:

- settings
- memories
- chat history
- logs

API keys are encrypted with your Windows account. With Ollama, nothing leaves your computer. Screen reading and the microphone are off until you turn them on.

## Project layout

```
Install.cmd          one-time setup
Start Saber.cmd      start her
saber.py             entry point
persona.txt          her personality
companion/           the app (UI, AI engine, PC control, voice, pet, chess...)
animations/          art and the pet's frames
voice/               voice lines
Tools/               separate Tools app (downloader / converter)
data/                your settings and memories (created on first run, never uploaded)
```

More technical notes are in [`PYTHON_README.md`](PYTHON_README.md).

## Troubleshooting

- **"Ollama is not installed"**: get it from [ollama.com/download](https://ollama.com/download), then restart Saber.
- **Stuck on "Downloading …"**: the first model download is big. Let it finish. Check `data/python-server.log` if it fails.
- **Microphone or speech doesn't work**: some libraries have no build for very new Python versions yet. Install Python 3.13 and run `Install.cmd` again.
- **Something crashed**: check `data/python-errors.log` and `data/python-fault.log`.

---

<sub>Fan project. Saber and *Fate* belong to TYPE-MOON; voice clips belong to their respective owners. Not affiliated with or endorsed by them.</sub>
