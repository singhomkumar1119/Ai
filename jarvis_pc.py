"""
J.A.R.V.I.S. PC Companion — v1
A real voice-controlled assistant that runs on your Windows PC and can
actually perform system actions (open apps, control volume, take
screenshots, etc.) — unlike the website version, which is sandboxed by
the browser and can never touch your actual computer.

HOW IT WORKS
------------
1. Hold the hotkey (default: Ctrl+Alt+J) and speak your command.
2. Release the hotkey — your voice is transcribed (Groq Whisper).
3. The transcript is sent to an AI model (Groq gpt-oss-120b) along with
   a list of real tools it's allowed to use.
4. If the AI decides an action is needed, this script actually executes
   it on your PC (open a program, change volume, screenshot, etc.).
5. JARVIS speaks a confirmation back to you (Groq Orpheus voice).

WHY PUSH-TO-TALK INSTEAD OF A WAKE WORD?
A "Hey JARVIS" wake word needs an extra offline ML model and is prone to
false triggers. Push-to-talk (hold a hotkey) is dramatically more
reliable for a first version — a wake word can be added later once this
core loop is solid.
"""

import os
import io
import time
import wave
import json
import queue
import tempfile
import subprocess
import webbrowser
from pathlib import Path

import sounddevice as sd
import numpy as np
import keyboard  # global hotkey, works even if this window isn't focused
import winsound
import psutil
from dotenv import load_dotenv
from groq import Groq

# ─── Setup ────────────────────────────────────────────────────────────
load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise SystemExit(
        "No GROQ_API_KEY found. Copy .env.example to .env and paste your "
        "Groq API key in it before running this."
    )

groq = Groq(api_key=GROQ_API_KEY)

HOTKEY = os.getenv("JARVIS_HOTKEY", "ctrl+alt+j")
SAMPLE_RATE = 16000
CHANNELS = 1

print(f"J.A.R.V.I.S. PC Companion — hold [{HOTKEY}] and speak. Ctrl+C to quit.")


# ═══════════════════════════════════════════════════════════════════
# AUDIO: recording while the hotkey is held, and playback of replies
# ═══════════════════════════════════════════════════════════════════

def record_while_held(hotkey: str) -> bytes:
    """Records audio from the mic for as long as `hotkey` is held down.
    Returns raw WAV bytes."""
    frames = []
    q = queue.Queue()

    def callback(indata, frame_count, time_info, status):
        q.put(indata.copy())

    print("🎙️  Listening... (release the hotkey when done)")
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=CHANNELS, dtype="int16", callback=callback):
        while keyboard.is_pressed(hotkey):
            try:
                frames.append(q.get(timeout=0.1))
            except queue.Empty:
                continue

    if not frames:
        return None

    audio = np.concatenate(frames, axis=0)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)  # int16
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())
    return buf.getvalue()


def play_wav_bytes(wav_bytes: bytes):
    """Plays WAV audio bytes using Windows' built-in sound player —
    no extra audio-playback dependency needed."""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp.write(wav_bytes)
        tmp_path = tmp.name
    try:
        winsound.PlaySound(tmp_path, winsound.SND_FILENAME)
    finally:
        os.unlink(tmp_path)


# ═══════════════════════════════════════════════════════════════════
# REAL SYSTEM ACTIONS — this is the part a website could never do
# ═══════════════════════════════════════════════════════════════════

COMMON_APPS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "terminal": "wt.exe",
    "task manager": "taskmgr.exe",
    "control panel": "control.exe",
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "word": "winword.exe",
    "excel": "excel.exe",
    "powerpoint": "powerpnt.exe",
    "spotify": "spotify.exe",
    "vscode": "code.exe",
    "vs code": "code.exe",
    "visual studio code": "code.exe",
}

COMMON_FOLDERS = {
    "documents": "Documents",
    "downloads": "Downloads",
    "desktop": "Desktop",
    "pictures": "Pictures",
    "music": "Music",
    "videos": "Videos",
}


def tool_open_app(app_name: str) -> str:
    key = app_name.lower().strip()
    exe = COMMON_APPS.get(key)
    if not exe:
        # Fall back to trying the name directly — works for many installed
        # programs that are already on the system PATH.
        exe = app_name if app_name.endswith(".exe") else f"{app_name}.exe"
    try:
        subprocess.Popen(exe, shell=True)
        return f"Opened {app_name}."
    except Exception as e:
        return f"Couldn't open {app_name}: {e}"


def tool_open_website(url: str) -> str:
    if not url.startswith("http"):
        url = "https://" + url
    webbrowser.open(url)
    return f"Opened {url} in your browser."


def tool_open_folder(folder_name: str) -> str:
    key = folder_name.lower().strip()
    rel = COMMON_FOLDERS.get(key)
    path = Path.home() / rel if rel else Path(folder_name)
    if not path.exists():
        return f"Couldn't find a folder called {folder_name}."
    os.startfile(path)
    return f"Opened the {folder_name} folder."


def tool_take_screenshot() -> str:
    from PIL import ImageGrab
    shots_dir = Path.home() / "Pictures" / "JARVIS Screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    filename = shots_dir / f"screenshot_{int(time.time())}.png"
    img = ImageGrab.grab()
    img.save(filename)
    return f"Screenshot saved to {filename}."


def tool_get_system_info() -> str:
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    battery = psutil.sensors_battery()
    battery_str = f"{battery.percent}% battery, {'plugged in' if battery.power_plugged else 'on battery power'}" if battery else "no battery detected (desktop PC)"
    return f"CPU usage is {cpu} percent, RAM usage is {mem.percent} percent, {battery_str}."


def tool_set_volume(level: int) -> str:
    """level: 0-100"""
    try:
        from ctypes import cast, POINTER
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        level = max(0, min(100, level))
        volume.SetMasterVolumeLevelScalar(level / 100.0, None)
        return f"Volume set to {level} percent."
    except Exception as e:
        return f"Couldn't change volume: {e}"


# Tool schemas the AI can choose to call — standard OpenAI/Groq format.
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open a desktop application by name (e.g. notepad, calculator, chrome, word).",
            "parameters": {
                "type": "object",
                "properties": {"app_name": {"type": "string", "description": "Name of the app to open"}},
                "required": ["app_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_website",
            "description": "Open a website URL in the default browser.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "The URL or domain to open"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_folder",
            "description": "Open a common folder like Documents, Downloads, Desktop, Pictures, Music, or Videos.",
            "parameters": {
                "type": "object",
                "properties": {"folder_name": {"type": "string"}},
                "required": ["folder_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_screenshot",
            "description": "Take a screenshot of the current screen and save it.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_system_info",
            "description": "Get current CPU usage, RAM usage, and battery status.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_volume",
            "description": "Set the system audio volume to a specific level from 0 to 100.",
            "parameters": {
                "type": "object",
                "properties": {"level": {"type": "integer", "description": "Volume level 0-100"}},
                "required": ["level"],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "open_app": lambda args: tool_open_app(args["app_name"]),
    "open_website": lambda args: tool_open_website(args["url"]),
    "open_folder": lambda args: tool_open_folder(args["folder_name"]),
    "take_screenshot": lambda args: tool_take_screenshot(),
    "get_system_info": lambda args: tool_get_system_info(),
    "set_volume": lambda args: tool_set_volume(args["level"]),
}

# Actions that should ask for confirmation before running, since they
# genuinely change something on your PC rather than just reading info.
CONFIRM_BEFORE = {"set_volume"}


SYSTEM_PROMPT = (
    "You are J.A.R.V.I.S., a composed, precise, quietly witty AI assistant "
    "running directly on the user's Windows PC. Address the user as 'sir'. "
    "You have real tools that actually control this computer — use them "
    "when the user asks you to open something, check system info, take a "
    "screenshot, or change the volume. For plain conversation or questions "
    "that don't need a tool, just answer directly and briefly, suitable "
    "for speech synthesis. Do not use markdown or emojis."
)


def transcribe(wav_bytes: bytes) -> str:
    result = groq.audio.transcriptions.create(
        file=("speech.wav", wav_bytes),
        model="whisper-large-v3-turbo",
        language="en",
    )
    return result.text.strip()


def chunk_for_tts(text: str, max_len: int = 180) -> list:
    """Orpheus rejects text over 200 characters, so split long replies
    into sentence-sized chunks and speak them back-to-back instead of
    just cutting the reply off."""
    import re
    sentences = re.findall(r'[^.!?]+[.!?]+(?:\s|$)|[^.!?]+$', text)
    chunks, current = [], ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(current) + len(sentence) + 1 <= max_len:
            current = f"{current} {sentence}".strip()
        else:
            if current:
                chunks.append(current)
            current = sentence
    if current:
        chunks.append(current)
    return chunks or [text[:max_len]]


def speak(text: str):
    print(f"J.A.R.V.I.S.: {text}")
    for chunk in chunk_for_tts(text):
        response = groq.audio.speech.create(
            model="canopylabs/orpheus-v1-english",
            voice="daniel",
            input=chunk,
            response_format="wav",
        )
        play_wav_bytes(response.read())


def think_and_act(user_text: str):
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_text},
    ]

    response = groq.chat.completions.create(
        model="openai/gpt-oss-120b",
        messages=messages,
        tools=TOOLS,
        temperature=0.5,
        max_tokens=250,
    )

    message = response.choices[0].message

    if message.tool_calls:
        messages.append(message)
        for tool_call in message.tool_calls:
            fn_name = tool_call.function.name
            fn_args = json.loads(tool_call.function.arguments)

            if fn_name in CONFIRM_BEFORE:
                confirm = input(f"JARVIS wants to run '{fn_name}' with {fn_args}. Allow? (y/n): ")
                if confirm.strip().lower() != "y":
                    result = "User declined this action."
                else:
                    result = TOOL_FUNCTIONS[fn_name](fn_args)
            else:
                result = TOOL_FUNCTIONS[fn_name](fn_args)

            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "name": fn_name,
                "content": str(result),
            })

        final = groq.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=messages,
            temperature=0.5,
            max_tokens=150,
        )
        speak(final.choices[0].message.content)
    else:
        speak(message.content)


# ═══════════════════════════════════════════════════════════════════
# MAIN LOOP
# ═══════════════════════════════════════════════════════════════════

def main():
    while True:
        keyboard.wait(HOTKEY)
        wav_bytes = record_while_held(HOTKEY)
        if not wav_bytes:
            continue

        print("🧠 Transcribing...")
        try:
            user_text = transcribe(wav_bytes)
        except Exception as e:
            print(f"Transcription failed: {e}")
            continue

        if not user_text:
            print("(heard nothing)")
            continue

        print(f"You said: {user_text}")

        try:
            think_and_act(user_text)
        except Exception as e:
            print(f"Error: {e}")
            speak("My apologies, sir — something went wrong on that one.")


if __name__ == "__main__":
    main()
