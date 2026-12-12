# Instructional Assistant

Instructional Assistant is a Windows desktop program that listens while an instructor teaches and answers questions from the instructor's own documents: manuals, approved course materials, and procedures. Each answer names the document and page it came from. When the documents do not cover a question, the assistant says so.

It can use a cloud model (OpenAI, Google Gemini, Anthropic Claude, or another OpenAI-compatible service) or a model running on your own computer or local network. In the fully local setup, speech recognition, document search, and the model all run on hardware you control, and once its models are downloaded the program works without an internet connection.

> Independent project. This is a personal project by Dr. Reginald Finley. Siemens has not reviewed, approved, or endorsed it. Siemens, SIMATIC, TIA Portal, WinCC, and ET 200SP are trademarks of Siemens AG and are named here only to describe the subject matter the assistant covers.

## What's new in version 2

- Answers from your documents. Choose a folder (or drag it onto the window). The assistant searches PDF, Word, PowerPoint, text, and Markdown files on your computer and answers from the matching passages, with the document name, page, and file date under each answer.
- A choice of providers: OpenAI, Google Gemini, Anthropic Claude, any OpenAI-compatible cloud service, or a local model server such as llama.cpp, Ollama, or LM Studio. Choose the provider, paste the key, and start.
- A fully local mode. Speech-to-text (Whisper), document search, and the model can all run on your own hardware.
- Three-step setup. On first start, paste an OpenAI API key, give the assistant a name, choose your course folder, and press **Start listening**.
- Listening to the class. The assistant listens while you teach and stays silent until it hears its name, for example "Saya, how long do we wait for that?" It answers aloud in OpenAI's realtime voice and uses the last few minutes of what it heard to understand what "that" refers to.
- Push to talk. Hold the button or the space bar while you ask. The assistant hears nothing in between.
- Answers on screen only, if you prefer. With **How answers are made** set to **Text first**, a button under the orb switches between spoken answers and answers that appear only in the window, so you can read an answer before the class hears it.
- A new window with an animated orb that shows when the assistant is hearing you, thinking, and speaking, a box for typed questions, and a settings screen.
- A connection to a local speech server. The **Live voice conversation** setting can connect to OpenAI or to a speech-to-speech server on your own network that uses the same protocol.

See `CHANGELOG.md` for the full list.

## Demo

![Instructional Assistant answering from a drive manual](docs/screenshot.png)

The screenshot is from a test run: a sample two-page PDF in a folder named "Drives Lab," with a stand-in local model server answering in **Text first** mode, so the **Answers: on screen** button and **Read aloud** are shown. With the default live voice, those two controls are hidden and the answer is spoken. The window is listening to the class for the name "Saya." The answer cites passage [1], and the source line under it gives the file name, page, and file date. Click a source line to open the document.

## Hardware required

- A Windows 10 or 11 PC. The code is plain Python and may run on macOS or Linux, but it has only been tested on Windows 11.
- A microphone. Speakers or a headset if you want spoken answers.
- For cloud providers: an internet connection.
- For the fully local mode: enough memory for a local model. A small model (about 4 to 9 billion parameters, 4-bit) needs roughly 4 to 7 GB of memory on top of Windows. A graphics card with CUDA speeds up speech recognition but is optional.

## Software required

- Python 3.12 (tested with 3.12.2)
- Microsoft Edge WebView2 Runtime. It ships with Windows 10 and 11; the window will not open without it.
- For a cloud provider: an account with that provider and an API key with a paid balance.
- Python packages listed in `requirements.txt`.

## Installation

Open PowerShell in the folder where you want the project.

```powershell
git clone https://github.com/reijinarudo/instructional-assistant.git
cd instructional-assistant
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell blocks the activation script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again.

No administrator rights are needed. The program installs and runs for your Windows account only.

## First start

```powershell
python run_assistant.py
```

The **Welcome** screen asks for three things:

1. **OpenAI API key.** Paste it. It is kept in Windows Credential Manager for your Windows account, so you paste it once.
2. **The assistant's name**, for example `Saya`. You say this name before a question.
3. **Course documents.** Press **Choose folder** and pick the folder for the course you are teaching. You can skip this and drag a folder onto the window later.

Press **Start listening**. Teach as usual, and when you want the assistant, say its name and your question: "Saya, what does the error LED on the CPU mean?" It answers aloud and shows the answer with the document and page in the window.

The welcome screen also says where your data goes. To use Gemini, Anthropic, another service, or a local model with no cloud service at all, press **Other setups** instead; this opens Settings (see [Choosing a provider](#choosing-a-provider) and [Local mode](#local-mode)).

On first start the speech recognition model (about 150 MB for `base.en`) and the document search model (about 70 MB) download into your Windows profile. After that they load from disk.

## Asking questions

- Push to talk: press **Switch to push to talk** under the orb, then hold **Hold to talk** or the space bar, ask the question, and release. The orb turns cyan while it hears you, amber while it finds the answer, and violet while it speaks.
- Listening to the class (default): the assistant starts in this mode. Change the name under **Assistant's name** in Settings. Everything said in the room is turned into text on this computer. Speech that does not contain the name is not answered and is not sent anywhere; the last three minutes of it are kept in memory, never saved, and sent along with a question as context. When you say the name, the question is answered after you pause (1.6 seconds by default). Speech recognition can spell a name differently than you do, so you can list other spellings separated by commas, for example `Saya, Sia, Sayah`. Press **Switch to push to talk** to go back.
- Typed questions: type in the box under the answer and press Enter.
- Spoken answers: **Live voice conversation** always answers aloud in OpenAI's voice. In **Text first** mode, the button under the orb switches between **Answers: spoken aloud** (Windows voice) and **Answers: on screen**, where a short tone tells you an answer is ready and **Read aloud** speaks it. Press **Stop speaking** or Esc to stop.

### What the answer shows

- Numbers in square brackets, such as [1], point to the source lines under the answer.
- Each source line gives the file name, the page (or slide), and the date the file was last changed. Put the version or revision date in each file name, for example `Drive Manual 2025-03.pdf`, so you can see which revision an answer came from.
- "I could not find this in your documents." means no passage matched well enough. With **Answer only from these documents** ticked (the default), the assistant will not fill the gap from general knowledge.
- When no folder is chosen, answers come from the model's general knowledge and show no sources.

### Keeping documents matched to the course

The index is checked when the program starts and when you press **Check for changed files** in Settings. Added, changed, and deleted files are picked up. Keep one folder per course, and replace a manual in that folder when the equipment or software version used in the course changes. The list under **Documents** in Settings shows every indexed file with its date.

Scanned PDFs contain pictures of text with no text layer. They need optical character recognition (OCR) before the assistant can search them. The window lists files it could not read.

## Choosing a provider

| Provider | Default model | Get a key | Notes |
| --- | --- | --- | --- |
| OpenAI (ChatGPT) | `gpt-5.4-mini` | https://platform.openai.com/api-keys | Also offers cloud speech-to-text and live voice conversation. |
| Google Gemini | `gemini-3.5-flash-lite` | https://aistudio.google.com/apikey | Uses Google's OpenAI-compatible endpoint. |
| Anthropic Claude | `claude-haiku-5-5` | https://platform.claude.com/settings/keys | Text answers. Speech-to-text and voice run on your computer. |
| Other cloud service | none | from the service | Any service with an OpenAI-compatible chat endpoint. Enter its address and a model name from its documentation. |
| Local model | `local` | no key | A model server on your computer or network. |

Model names change often. These defaults were checked against each provider's model list on 2026-12-11. Type a different name in the **Model** box to override the default; if the provider reports an unknown model, check its current model list.

Only OpenAI offers live voice conversation. With Gemini, Anthropic, another service, or a local model, set **How answers are made** to **Text first**; spoken answers then use the Windows voice on this computer.

Pricing is set by each provider and changes. Check the provider's pricing page before using it with a class.

## Local mode

In local mode the model runs on hardware you control. Any server with an OpenAI-compatible chat endpoint works. Three common ones:

| Server | Default address to enter in Settings |
| --- | --- |
| llama.cpp `llama-server` | `http://localhost:8080/v1` |
| Ollama | `http://localhost:11434/v1` |
| LM Studio | `http://localhost:1234/v1` |

### Set up a local model on the same Windows computer

The steps below use Ollama because it has a Windows installer. Check https://ollama.com for current instructions and model names.

1. Install Ollama from https://ollama.com/download.
2. In PowerShell, download a small instruction-tuned model, for example a Qwen 3.5 model in the 4B to 9B size range. The command is `ollama pull <model name>`; the model page on ollama.com shows the exact name.
3. In Instructional Assistant Settings, choose **Local model (this computer or your network)**, set **That computer's address** to `http://localhost:11434/v1`, and set **Model** to the model name from step 2.
4. Press **Test connection**, then **Save**.

Notes from earlier local-model testing:

- Turn off "thinking" or reasoning output if the model has it. It delays the first word of the answer.
- A 4B to 9B model at 4-bit quantization leaves room for speech recognition on a 16 to 24 GB machine. Larger models answer better but can run the computer out of memory when speech is also running.
- Start with **Whisper model size** set to `base.en`. Use `small.en` if words are misheard and the computer keeps up.

### Use a model server on another computer

If another computer on your network runs the model (for example a desktop or a Mac mini running `llama-server`), enter its address, such as `http://my-server.local:8080/v1`. Speech recognition and document search still run on the classroom laptop; only the question and the matching passages travel to that server.

Lessons from running a server like this on a home network:

- Use the computer's network name ending in `.local`. Its IP address can change.
- Keep the server computer awake and logged in, or it drops off the network.
- If the server runs as a background service, restart it through the service manager. Starting a second copy by hand can leave the two competing for the same port.

### Connect to a local speech-to-speech server

Under **How answers are made**, the **Live voice conversation** choice uses the OpenAI Realtime protocol, so it can connect to OpenAI or to a server on your network that implements the same protocol, such as the open-source Hugging Face [speech-to-speech](https://github.com/huggingface/speech-to-speech) package (Apache 2.0). With a server on your network, this program turns your question into text on this computer, searches your documents here, and sends the question with the matching passages to the server. The server writes the answer with its model and speaks it in its own voice.

1. Set up the server on the other computer by following that project's README. Its realtime server listens on port 8765 at the path `/v1/realtime`. To accept connections from other computers it must bind to the network (`--host 0.0.0.0` in its documentation). It has no password, so run it only on a network you trust.
2. In Settings, set **How answers are made** to **Live voice conversation**.
3. Set **Connect to** to **A speech computer on my network**, and set **That computer's address** to the server's address ending in `/v1`, for example `ws://my-server.local:8765/v1`.
4. Leave **Voice** blank to use the server's own voice. A voice name the server does not have can make its speech engine fail with no sound.

Notes:

- Document search works in realtime mode. With OpenAI, the model calls a search tool and this program returns the passages. With a server on your network, this program searches before every question, because small local models do not call the tool reliably.
- The speech-to-speech package describes its protocol support as a tested subset of OpenAI's. Version 0.2.9 has no message for ending a spoken turn, which is one reason this program sends local questions as text.
- Avoid hand-editing the installed server package. Package updates overwrite local edits.

## Where your data goes

The chip at the top of the window gives a one-line summary, for example "Cloud: sends data to OpenAI" or "Local: nothing leaves this computer." Settings lists each item.

| Setting | Microphone audio | Question text | Document passages | Spoken answer |
| --- | --- | --- | --- | --- |
| Live voice with OpenAI, listening to the class (default) | this computer | OpenAI, only when the name is said | matching passages, to OpenAI | OpenAI |
| Live voice with OpenAI, push to talk | OpenAI, while the button is held | OpenAI | matching passages, to OpenAI | OpenAI |
| Text first, cloud provider, local speech-to-text | this computer | the provider | the few matching passages, to the provider | this computer |
| Text first, OpenAI with cloud transcription | OpenAI | OpenAI | matching passages, to OpenAI | this computer |
| Local model on this computer | this computer | this computer | this computer | this computer |
| Local model or speech server on your network | this computer | that server | that server | this computer, or that server in realtime mode |

While listening to the class, speech is turned into text on this computer and only a question that contains the assistant's name is sent, along with up to three minutes of recent class speech as text. The exception is OpenAI cloud transcription: with it, all speech the microphone picks up while listening is sent to OpenAI to be transcribed. Use local speech-to-text when listening to a class.

In every setting, the document index is built and stored on this computer, in `%LOCALAPPDATA%\InstructionalAssistant`. Only the passages that match a question are sent with it.

The speech recognition and document search models download from Hugging Face on first use. No audio, question, or document is sent with those downloads.

## Privacy and permission

The microphone picks up everyone in the room, including students. With a cloud provider, the words of a question and the matching passages from your documents leave your computer. With OpenAI cloud transcription or live voice conversation through OpenAI, microphone audio leaves it too.

Before you use it with a class:

- Get approval from your organization or school.
- Tell the people in the room that it is listening.
- In a K-12 school, get district approval and parent permission.
- Check your provider's account settings and terms for how audio, text, and transcripts are stored.
- Keep student records, grades, and other personal information out of the document folder.

Test it on your own with no audience first. Begin with answers shown as text to you only, and turn on spoken answers once you trust what it says.

Keys are never written to disk in plain text. A key typed in Settings stays in memory until the program closes, unless you tick **Remember this key**, which stores it in Windows Credential Manager. Settings are saved in `%APPDATA%\InstructionalAssistant\settings.json` without any keys.

## Settings file (optional)

Everything can be set in the window. If you prefer a file, copy `.env.example` to `.env` next to `run_assistant.py` (or next to the `.exe`). Values in `.env` override the Settings screen each time the program starts. The version 1 settings (`OPENAI_API_KEY`, `REALTIME_MODEL`, `ASSISTANT_VOICE`, `ASSISTANT_PROFILE`, `WINDOW_TITLE`) still work.

## Teaching profiles

Two profiles ship with it:

- `automation`: industrial automation training (PLC programming, industrial networks, HMI, drives, commissioning).
- `academic`: biology, anatomy and physiology, statistics, and scientific literacy.

Choose one under **Teaching profile and window** in Settings. To make your own, copy a file from `profiles/`, edit the instructions, and save it in `%APPDATA%\InstructionalAssistant\profiles\`. It then appears in the list.

## Optional: Kokoro voice

The Windows built-in voice needs no download. For a more natural-sounding local voice, you can add Kokoro:

```powershell
pip install kokoro-onnx==0.6.1
```

Then download `kokoro-v1.0.onnx` and `voices-v1.0.bin` from the model-files release at https://github.com/thewh1teagle/kokoro-onnx/releases and place them in `%LOCALAPPDATA%\InstructionalAssistant\models\kokoro\`. In Settings, set **Voice engine** to **Kokoro natural voice** and, if you like, a voice name such as `af_heart`.

Kokoro is optional and is left out of `requirements.txt` and the `.exe`. Its pronunciation step depends on `phonemizer` and eSpeak NG, which are licensed under the GPL 3.0. Installing them is your choice; this project does not distribute them.

## Build a double-click executable

```powershell
pip install -r requirements-dev.txt
pyinstaller packaging/instructional_assistant.spec
```

The program is written to `dist\InstructionalAssistant\`. Double-click `InstructionalAssistant.exe` in that folder, or create a desktop shortcut to it. Copy the whole folder to move it to another computer.

The folder holds the window, both profiles, local speech recognition, and document search, about 290 MB in all. API keys, the speech and search models (they download on first use), and the optional Kokoro voice are left out.

## Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

The tests cover the provider layer, settings and key storage, document extraction, search, re-indexing, the answer request, the realtime messages, and a full question-to-answer run against a stand-in local model server. They need no network connection or API key.

## Project layout

```
instructional-assistant/
  run_assistant.py               starts the program
  instructional_assistant/
    app.py                       the window and the bridge to the interface
    assistant.py                 listening, searching, answering, speaking
    providers.py                 OpenAI, Gemini, Anthropic, other and local servers; privacy summary
    library.py                   document index and search
    answers.py                   the instructions that make answers cite sources
    speech.py                    speech-to-text and text-to-speech engines
    realtime.py                  realtime speech-to-speech engine
    audio.py                     microphone and playback
    config.py                    settings, keys, profiles
  ui/                            the interface (HTML, CSS, JavaScript)
  profiles/                      teaching instructions
  packaging/                     PyInstaller build file
  tests/                         automated tests
  docs/screenshot.png
  .env.example                   optional settings file template
  requirements.txt, requirements-dev.txt
  CHANGELOG.md
  LICENSE
```

## History

The project started in 2025 as SIA (Siemens Instructor Assistant), a proof of concept for instructor-led industrial automation training. The first version used Google speech recognition, a "Hey SIA" wake word, the OpenAI chat API, and OpenAI text-to-speech. Each answer took three to five seconds, which is a long wait in front of a class.

The second generation moved to the OpenAI Realtime API over a WebSocket, streaming 24 kHz microphone audio and playing the reply as it arrived. That version reused the continuous audio and debounce logic from my earlier desktop assistant, Aurora (now Project AION).

A companion design, GAIA (General Academic Instruction Assistant), covered science and statistics teaching. This repository combines the two: one program, with the subject area chosen by a profile file.

Version 2 (December 2026) added document search, the provider choice, the local mode, and the new window.

## Credits

The code in this repository was written for this project. It depends on these libraries, models, and services:

| Component | Author | License |
| --- | --- | --- |
| [pywebview](https://github.com/r0x0r/pywebview) | Roman Sirokov and contributors | BSD 3-Clause |
| [pythonnet](https://github.com/pythonnet/pythonnet) (installed with pywebview; used for the Windows voice) | Python.NET contributors | MIT |
| Microsoft Edge WebView2 Runtime and Windows speech (System.Speech) | Microsoft | Part of Windows, under Microsoft's terms |
| [openai-python](https://github.com/openai/openai-python) | OpenAI | Apache 2.0; API use under OpenAI's terms |
| [anthropic-sdk-python](https://github.com/anthropics/anthropic-sdk-python) | Anthropic | Apache 2.0; API use under Anthropic's terms |
| Google Gemini API (through its OpenAI-compatible endpoint) | Google | API use under Google's terms |
| [websockets](https://github.com/python-websockets/websockets) | Aymeric Augustin and contributors | BSD 3-Clause |
| [python-sounddevice](https://github.com/spatialaudio/python-sounddevice) | Matthias Geier | MIT |
| [NumPy](https://github.com/numpy/numpy) | NumPy developers | BSD 3-Clause |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and [CTranslate2](https://github.com/OpenNMT/CTranslate2) | SYSTRAN, OpenNMT | MIT |
| Whisper models (converted for faster-whisper) | OpenAI; conversion by SYSTRAN | MIT |
| [Silero VAD](https://github.com/snakers4/silero-vad) (bundled with faster-whisper) | Silero team | MIT |
| [pypdf](https://github.com/py-pdf/pypdf) | pypdf contributors | BSD 3-Clause |
| [fastembed](https://github.com/qdrant/fastembed) | Qdrant | Apache 2.0 |
| [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) embedding model | BAAI | MIT |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) (installed with fastembed) | Microsoft | MIT |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | Saurabh Kumar and contributors | BSD 3-Clause |
| [keyring](https://github.com/jaraco/keyring) | Jason R. Coombs and contributors | MIT |
| [PyInstaller](https://github.com/pyinstaller/pyinstaller) (build only) | PyInstaller team | GPL 2.0 with bootloader exception |
| [pytest](https://github.com/pytest-dev/pytest) (tests only) | pytest-dev | MIT |
| Optional: [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) | thewh1teagle | MIT; Kokoro model weights Apache 2.0; depends on phonemizer and eSpeak NG (GPL 3.0) |
| Optional: [speech-to-speech](https://github.com/huggingface/speech-to-speech) server | Hugging Face | Apache 2.0 |

Version 1 used Tkinter for the window and pygame for playback. Version 2 uses pywebview for the window and plays audio through sounddevice.

Parts of the code were drafted with help from ChatGPT (OpenAI), Gemini (Google), and Claude (Anthropic). Gemini suggested the shutdown design that let the version 1 window close while the microphone thread was running. Version 2 was written with Claude Code (Anthropic).

## Modifications in this release

Changes from the original SIA proof of concept:

- Renamed the program and removed Siemens branding from the window and the assistant's persona.
- Moved the system instructions out of the code into `profiles/`, and added the `academic` profile from the GAIA design.
- The API key is never written to disk in plain text. The old version saved it in plain text in `sia_config.json`.
- Model, voice, profile, and window title are settings.
- Fixed a bug that blocked a second question: the "answer in progress" flag was never cleared after a reply.
- Audio plays from memory, with no temporary files.

Version 2 changes are listed in "What's new in version 2" above and in `CHANGELOG.md`.

## Known limitations

- Tested on one Windows 11 laptop (Python 3.12.2, NVIDIA RTX 2060). Not yet tested on macOS or Linux.
- Live tests on 2026-12-11:
  - OpenAI: text-first answers with `gpt-5.4-mini` and cloud transcription, and live voice conversation with `gpt-realtime-2.1`, each answering from a sample PDF with a page citation.
  - A local network server (a Mac mini running llama-server with Qwen3-VL-4B, and speech-to-speech 0.2.9): text-first answers and live voice conversation both answered from a sample PDF and from three course study guides (about 1,000 pages) with page citations. First words took about 1.5 to 4 seconds. Questions outside the documents got the not-found message.
  - Gemini and Anthropic have not been tested with real keys yet.
- A small local model (4 billion parameters in the test above) sometimes adds a sentence the cited passages do not support, and it ignores the plain-text instruction at times. Larger models follow the document rules more closely. The cited page lets you check.
- While listening to the class, the assistant answers any sentence that contains its name, including one meant for the class ("I named my assistant Saya"). A name that is also a common word triggers it more often. It does not hear speech while it is answering.
- With a cloud provider, a named question sends up to three minutes of recent class speech, as text, to that provider as context.
- The search finds passages by keywords and by meaning. It can miss an answer worded differently from the document, and it can return a passage that looks related without answering the question. The cited page lets you check.
- Answers can be wrong or out of date. Check technical details against the current manufacturer documentation before acting on them.
- The first index of a large folder takes time: about a minute per 400-page study guide on the test laptop. Documents become searchable as they finish, and questions take priority, but choose the folder for the course you are teaching rather than a whole drive.
- Scanned PDFs without a text layer cannot be searched until they are run through OCR.
- Push to talk works while the window is in front. A key that works while another program is in front is not included yet.

## License

MIT. See `LICENSE`. Third-party libraries keep their own licenses, listed under Credits.

## Contact

Dr. Reginald Finley, contact@drreginaldfinley.com, https://drreginaldfinley.com
