# J.A.R.V.I.S. PC Companion — v1

A real voice-controlled assistant for your Windows PC. Unlike the website
version, this is a program that runs directly on your computer, so it can
actually control it — open real applications, check system stats, take
screenshots, and change your volume, all by voice.

## What it can do right now (v1)

- Open desktop apps: "open notepad", "open chrome", "open calculator", etc.
- Open websites: "open youtube.com"
- Open common folders: "open my downloads folder"
- Take a screenshot: "take a screenshot"
- Check system info: "what's my CPU and battery at?"
- Change volume: "set volume to 50" (asks you to confirm first)
- Anything else: just talk to it like the website JARVIS — it'll answer
  normally if no action is needed.

## Setup (one-time)

1. **Install Python** (3.9 or newer) from python.org if you don't already
   have it — during install, check the box "Add Python to PATH".

2. **Open a terminal** in this folder (Shift + Right-click in the folder →
   "Open PowerShell window here", or use `cd` to navigate to it).

3. **Install the dependencies:**
   ```
   pip install -r requirements.txt
   ```

4. **Set up your API key:**
   - Copy `.env.example` to a new file named `.env`
   - Open `.env` and paste your Groq API key in (same key the website
     JARVIS uses, if you already have one — get one free at
     console.groq.com if not)

5. **Run it:**
   ```
   python jarvis_pc.py
   ```

## How to use it

Hold down **Ctrl+Alt+J**, speak your command, then release the keys.
JARVIS will transcribe what you said, decide what to do, act on it if
needed, and speak a reply back to you.

Example things to try:
- "Open notepad"
- "Take a screenshot"
- "What's my system status?"
- "Open my documents folder"
- "What's the capital of France?" (just answers normally, no action needed)

## Why hold a hotkey instead of just saying "Hey JARVIS"?

A wake-word ("Hey JARVIS, do this") needs an extra always-listening
speech model running in the background, which adds complexity and can
misfire. Push-to-talk is far more reliable for a first version. A real
wake word can be added later once this core loop feels solid.

## Known limitations of this v1

- Windows only (volume control and some app paths are Windows-specific)
- `open_app` knows a built-in list of common apps by name (Notepad, Chrome,
  Word, etc.) — for anything else, it tries the name as a literal `.exe`,
  which works for many installed programs but not all
- No wake word yet — must hold the hotkey
- English only for now (the website's Hindi mode isn't in this version yet)

## Adding more capabilities later

Every new ability is just:
1. A new Python function that actually does the thing
2. A short "tool" description telling the AI when to use it

Tell me what you want it to be able to do next (media playback control,
opening specific files, window management, etc.) and I'll add it in the
same pattern.
