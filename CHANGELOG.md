# Changelog

## 2.0.0 (2026-12)

### Added

- Document search. Choose a folder, or drag it onto the window, and the assistant answers from PDF, Word (.docx), PowerPoint (.pptx), text, and Markdown files in it. The index is built and stored on your computer and is updated when files are added, changed, or removed.
- Cited answers. Each answer cites numbered passages, and the source list gives the file name, page or slide, and file date. Click a source to open the document.
- "I could not find this in your documents." when nothing in the folder supports an answer. **Answer only from these documents** (on by default) keeps the assistant from filling gaps with general knowledge.
- Provider choice: OpenAI, Google Gemini, Anthropic Claude, any OpenAI-compatible cloud service, and local model servers (llama.cpp `llama-server`, Ollama, LM Studio, or a server on your network).
- Fully local mode: speech-to-text with faster-whisper, local document search with fastembed, and a local model server. Works without an internet connection once the models are downloaded.
- Live voice conversation (realtime engine) settings: connect to OpenAI's Realtime API or to a local speech-to-speech server that uses the same protocol. Document search is available to it through a search tool.
- Text-first output. Answers appear as text for the instructor by default. **Read aloud** speaks one answer; **Speak answers aloud** speaks every answer.
- Spoken answers with the Windows built-in voice, or the optional Kokoro voice.
- Push to talk (default): hold the button or the space bar. Open listening remains as a setting.
- Typed questions.
- A new window: animated orb that shows hearing, thinking, and speaking; answer panel with sources; settings screen; first-run notice about where data goes; a chip that shows whether the current settings send data to a cloud service.
- Settings saved per user in `%APPDATA%\InstructionalAssistant`. Keys stay in memory or, if you choose, in Windows Credential Manager.
- Automated tests (`python -m pytest`).
- `CHANGELOG.md`, `requirements-dev.txt`, and an updated `.env.example`.

### Changed

- The single `instructional_assistant.py` file is now the `instructional_assistant` package with separate modules for the window, providers, document search, speech, realtime, and audio. Start the program with `python run_assistant.py`.
- The window uses pywebview (WebView2) in place of Tkinter.
- Playback uses sounddevice in place of pygame and plays from memory.
- The realtime engine uses the current (GA) OpenAI Realtime message format.
- With a realtime server on your own network, questions are transcribed and searched on this computer and sent as text with the matching passages; the server answers and speaks. This works with speech-to-speech 0.2.9, which has no message for ending a spoken turn.
- Listening to the class: the assistant listens while the instructor teaches and answers only when it hears its name (**Assistant's name** in Settings, with alternate spellings). The last three minutes of class speech are kept in memory and sent with a named question as context. A button under the orb switches between push to talk and listening.
- First start asks for an OpenAI API key, the assistant's name, and a course folder, then starts listening. Defaults: live voice conversation with OpenAI, listening to the class, answers spoken aloud. **Other setups** opens Settings for Gemini, Anthropic, other services, and local models.
- Standing classroom instructions go with every answer: speech before a question is the instructor talking to the class, the assistant answers for the students and stops, and it does not comment on the lesson or praise anyone. When the documents do not cover a question it says only "I could not find this in your documents.", in the same voice as other answers.
- Live voice conversation always answers in OpenAI's voice. Answers that appear only on screen remain available in **Text first** mode.
- Indexing saves each document as it is read, shows which document it is on, makes the documents read so far searchable every 30 seconds, pauses while a question is answered, and uses half the processor. Choosing another folder stops the unfinished run.
- While listening to the class, the pause that ends a sentence adapts to room noise, and long stretches of talk are taken in pieces of up to 20 seconds.
- A short tone plays when an answer appears on screen and answers are not spoken. A button under the orb switches between spoken and on-screen answers.
- Markdown marks that a model adds anyway are removed before an answer is shown.
- OpenAI answers request no reasoning step (`reasoning_effort` none), so answers start sooner. Models that do not accept the setting are retried without it.
- The PyInstaller build produces a folder, `dist\InstructionalAssistant\`, that includes the interface, profiles, speech recognition, and document search.
- Dependencies updated and pinned; see `requirements.txt`.

### Removed

- pygame and Tkinter.
- OpenAI cloud text-to-speech was considered and left out: OpenAI lists its `/v1/audio/speech` models for shutdown on 2027-01-06.

### Known limitations

See the Known limitations section of the README.

## 1.0.0 (2026-10-09)

- First public release: OpenAI Realtime voice assistant with the `automation` and `academic` profiles.
