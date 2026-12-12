// Interface logic. Python calls IA.on(event, data); the page calls window.pywebview.api.*.
(function () {
  const $ = (id) => document.getElementById(id);
  let api = null;
  let state = null;          // last get_state() result
  let orb = null;
  let micOn = false;
  let held = false;
  let lastAnswer = "";
  let toastTimer = null;

  const LABELS = {
    idle: ["Microphone off", "Press and hold the button to ask, or type a question."],
    ready: ["Ready", "Hold the button or the space bar while you ask."],
    hearing: ["Hearing you", ""],
    listening: ["Listening", "It answers after you pause."],
    thinking: ["Thinking", ""],
    speaking: ["Speaking", ""],
    error: ["Something went wrong", ""],
  };

  // ---------- events from Python ----------

  const IA = {
    on(event, data) {
      switch (event) {
        case "state": setState(data.state, data.note); break;
        case "level": orb && orb.setLevel(data.value); break;
        case "question": showQuestion(data.text); break;
        case "answer_delta": showAnswer(data.text, false); break;
        case "answer_done": showAnswer(data.text, true, data.sources || [], data.not_found); break;
        case "answer_cancel": $("answer-card").classList.add("hidden"); break;
        case "error": toast(data.message, false); break;
        case "status": toast(data.message, true); break;
        case "library": showLibrary(data); break;
        case "folder_dropped": $("drop-overlay").classList.add("hidden"); refresh(); break;
      }
    },
  };
  window.IA = IA;

  function setState(s, note) {
    if (s === "idle") micOn = false;
    else if (["ready", "listening", "hearing"].includes(s)) micOn = true;
    orb && orb.setState(s);
    let [label, defNote] = LABELS[s] || [s, ""];
    if (s === "listening" && state) {
      const name = (state.settings.assistant_name || "Assistant").split(",")[0].trim();
      defNote = `Say "${name}" and your question. It answers when you stop talking.`;
    }
    $("state-label").textContent = label;
    $("state-note").textContent = note || defNote;
    $("stop-voice").classList.toggle("hidden", s !== "speaking");
    updateButtons();
  }

  function showQuestion(text) {
    $("answer-card").classList.remove("hidden");
    $("question").textContent = text;
    $("answer").textContent = "";
    $("answer").classList.remove("not-found");
    $("sources").innerHTML = "";
  }

  // Small local models sometimes add Markdown even when asked for plain text.
  function plain(text) {
    return (text || "")
      .replace(/\*\*(.+?)\*\*/g, "$1")
      .replace(/__(.+?)__/g, "$1")
      .replace(/^#{1,6}\s+/gm, "");
  }

  function showAnswer(text, done, sources, notFound) {
    $("answer-card").classList.remove("hidden");
    $("answer").textContent = plain(text);
    if (!done) return;
    lastAnswer = text;
    $("answer").classList.toggle("not-found", !!notFound);
    const ul = $("sources");
    ul.innerHTML = "";
    for (const src of sources) {
      const li = document.createElement("li");
      const n = document.createElement("span");
      n.className = "n";
      n.textContent = src.numbers.map((x) => `[${x}]`).join("");
      const name = document.createElement("span");
      name.textContent = src.label;
      const d = document.createElement("span");
      d.className = "d";
      d.textContent = src.modified ? `file dated ${src.modified}` : "";
      li.append(n, name, d);
      li.title = (src.title ? src.title + "\n" : "") + src.path + "\nClick to open";
      li.onclick = () => api.open_document(src.path);
      ul.appendChild(li);
    }
  }

  function showLibrary(data) {
    const folder = data.folder || "";
    const name = folder ? folder.split(/[\\/]/).filter(Boolean).pop() : "";
    $("docs-status").textContent = folder ? `${name}: ${data.message}` : data.message;
    $("docs-status").title = folder;
    $("s-index-status").textContent = data.message || "";
    if (data.documents) {
      const ul = $("s-doc-list");
      ul.innerHTML = "";
      for (const doc of data.documents) {
        const li = document.createElement("li");
        const a = document.createElement("span");
        a.textContent = doc.name + (doc.title ? ` (${doc.title})` : "");
        const b = document.createElement("span");
        b.textContent = doc.modified;
        li.append(a, b);
        ul.appendChild(li);
      }
    }
    if (data.skipped && data.skipped.length) {
      toast("Some files could not be read: " + data.skipped.slice(0, 3).join("; "), false);
    }
  }

  function toast(msg, info) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.toggle("info", !!info);
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), info ? 3500 : 7000);
  }

  // ---------- buttons ----------

  function pushToTalk() { return !state || state.settings.listen_mode !== "open"; }

  function updateButtons() {
    const talk = $("talk"), power = $("power");
    const live = !!(state && state.settings.engine === "realtime");
    const spoken = live || !!(state && state.settings.speak_answers);
    $("voice-toggle").classList.toggle("hidden", live);  // live voice always speaks
    $("read-aloud").classList.toggle("hidden", live);
    $("voice-toggle").textContent = spoken ? "Answers: spoken aloud" : "Answers: on screen";
    $("voice-toggle").classList.toggle("on", spoken);
    if (pushToTalk()) {
      talk.textContent = held ? "Release when done" : "Hold to talk";
      power.textContent = "Listen to the class";
      power.classList.remove("on");
    } else {
      talk.textContent = micOn ? "Mute microphone" : "Start listening";
      power.textContent = "Switch to push to talk";
      power.classList.add("on");
    }
  }

  function talkDown() {
    if (!pushToTalk() || held) return;
    held = true;
    $("talk").classList.add("held");
    api.talk_down();
    updateButtons();
  }

  function talkUp() {
    if (!held) return;
    held = false;
    $("talk").classList.remove("held");
    api.talk_up();
    updateButtons();
  }

  function bindControls() {
    const talk = $("talk");
    talk.addEventListener("pointerdown", (e) => { e.preventDefault(); if (pushToTalk()) talkDown(); });
    talk.addEventListener("pointerup", talkUp);
    talk.addEventListener("pointerleave", talkUp);
    talk.addEventListener("click", () => {
      if (pushToTalk()) return;
      if (micOn) api.stop(); else api.start();
    });
    $("voice-toggle").addEventListener("click", async () => {
      state = await api.save_settings({ speak_answers: !state.settings.speak_answers });
      updateButtons();
    });
    $("power").addEventListener("click", async () => {
      const mode = pushToTalk() ? "open" : "push_to_talk";
      state = await api.save_settings({ listen_mode: mode });
      if (mode === "open") api.start();
      updateButtons();
      const name = (state.settings.assistant_name || "Assistant").split(",")[0].trim();
      toast(mode === "open" ? `Listening to the class. Say "${name}" to ask a question.` : "Push to talk: hold the button or the space bar.", true);
    });

    document.addEventListener("keydown", (e) => {
      if (e.code !== "Space" || e.repeat) return;
      if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
      if (!$("settings").classList.contains("hidden")) return;
      e.preventDefault();
      talkDown();
    });
    document.addEventListener("keyup", (e) => {
      if (e.code === "Space") talkUp();
      if (e.code === "Escape") api.stop_speaking();
    });

    $("ask-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const q = $("ask-input").value.trim();
      if (!q) return;
      $("ask-input").value = "";
      api.ask(q);
    });

    $("read-aloud").onclick = () => lastAnswer && api.speak_last(lastAnswer);
    $("stop-voice").onclick = () => api.stop_speaking();
    $("docs-choose").onclick = chooseFolder;
    $("open-settings").onclick = openSettings;
    $("privacy-chip").onclick = openSettings;
    $("close-settings").onclick = () => $("settings").classList.add("hidden");

    // Drag a folder onto the window. Python receives the path; the page only shows the hint.
    let dragDepth = 0;
    document.addEventListener("dragenter", (e) => { e.preventDefault(); dragDepth++; $("drop-overlay").classList.remove("hidden"); });
    document.addEventListener("dragleave", () => { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) $("drop-overlay").classList.add("hidden"); });
    document.addEventListener("drop", () => { dragDepth = 0; setTimeout(() => $("drop-overlay").classList.add("hidden"), 300); });
  }

  async function chooseFolder() {
    const folder = await api.choose_folder();
    if (folder) await refresh();
  }

  // ---------- settings drawer ----------

  function provider(id) { return state.providers.find((p) => p.id === id) || state.providers[0]; }

  function fillSettings() {
    const s = state.settings;
    const sel = $("s-provider");
    sel.innerHTML = "";
    for (const p of state.providers) {
      const o = document.createElement("option");
      o.value = p.id; o.textContent = p.label;
      sel.appendChild(o);
    }
    sel.value = s.provider;
    $("s-engine").value = s.engine;
    $("s-model").value = s.model;
    $("s-base-url").value = s.base_url;
    $("s-realtime-url").value = s.realtime_url;
    $("s-rt-where").value = s.realtime_url.trim() ? "network" : "openai";
    $("s-realtime-model").value = s.realtime_model;
    $("s-listen").value = s.listen_mode;
    $("s-pause").value = s.pause_seconds;
    $("s-name").value = s.assistant_name || "";
    $("s-speak").checked = s.speak_answers;
    $("s-voice-engine").value = s.voice_engine;
    $("s-voice").value = s.voice;
    $("s-stt").value = s.speech_to_text;
    $("s-whisper").value = s.whisper_model;
    $("s-docs-only").checked = s.documents_only;
    $("s-on-top").checked = s.keep_on_top;
    $("s-folder").textContent = s.documents_folder || "No folder chosen";
    const prof = $("s-profile");
    prof.innerHTML = "";
    for (const name of state.profiles) {
      const o = document.createElement("option");
      o.value = name; o.textContent = name;
      prof.appendChild(o);
    }
    prof.value = s.profile;
    const vl = $("voice-list");
    vl.innerHTML = "";
    for (const v of state.windows_voices) { const o = document.createElement("option"); o.value = v; vl.appendChild(o); }
    $("version").textContent = `Version ${state.version}`;
    $("s-key").value = "";
    $("s-rt-key").value = "";
    $("test-result").textContent = "";
    showPrivacy();
    syncVisibility();
  }

  function syncVisibility() {
    const p = provider($("s-provider").value);
    const realtime = $("s-engine").value === "realtime";
    $("pipeline-settings").classList.toggle("hidden", realtime);
    $("realtime-settings").classList.toggle("hidden", !realtime);
    const onNetwork = $("s-rt-where").value === "network";
    $("rt-url-row").classList.toggle("hidden", !onNetwork);
    $("rt-model-row").classList.toggle("hidden", onNetwork);
    $("rt-key-row").classList.toggle("hidden", !realtime || onNetwork);
    $("engine-hint").textContent = realtime
      ? "Your spoken question goes to one service that listens, answers, and speaks back. Faster replies, fewer choices."
      : "Your question is turned into text, then answered by the provider you pick below. Answers show as text; reading aloud is optional.";
    $("key-row").classList.toggle("hidden", !p.needs_key);
    $("s-remember").checked = p.remembered;
    $("s-rt-remember").checked = provider("openai").remembered;
    $("key-hint").innerHTML = "";
    $("key-hint").textContent = p.has_key
      ? (p.remembered ? "A key is saved in Windows Credential Manager. Paste a new one to replace it." : "A key is set for this session.")
      : (p.key_url ? `No key yet. Get one at ${p.key_url}` : "No key yet.");
    $("url-row").classList.toggle("hidden", !p.editable_url);
    $("url-hint").textContent = p.is_local
      ? "Examples: " + Object.entries(state.local_examples).map(([k, v]) => `${k} ${v}`).join("; ")
      : "The service's OpenAI-compatible address, from its documentation.";
    if (p.is_local && !$("s-base-url").value) $("s-base-url").placeholder = p.base_url;
    $("s-model").placeholder = p.default_model ? `Default: ${p.default_model}` : "Required";
    $("pause-row").classList.toggle("hidden", $("s-listen").value !== "open");
    $("name-row").classList.toggle("hidden", $("s-listen").value !== "open");
    $("voice-rows").classList.toggle("hidden", realtime);
    $("stt-rows").classList.toggle("hidden", realtime);
    const sttCloud = $("s-stt").querySelector('option[value="cloud"]');
    sttCloud.disabled = !p.cloud_speech;
    if (!p.cloud_speech && $("s-stt").value === "cloud") $("s-stt").value = "local";
  }

  function showPrivacy() {
    const chip = $("privacy-chip");
    chip.textContent = state.privacy.badge;
    chip.className = "chip " + (state.privacy.cloud ? "cloud" : "local");
    const ul = $("privacy-lines");
    ul.innerHTML = "";
    for (const line of state.privacy.lines) {
      const li = document.createElement("li");
      li.textContent = `${line.what}: ${line.where}`;
      ul.appendChild(li);
    }
  }

  function collectSettings() {
    return {
      engine: $("s-engine").value,
      provider: $("s-provider").value,
      model: $("s-model").value,
      base_url: $("s-base-url").value,
      realtime_url: $("s-rt-where").value === "network" ? $("s-realtime-url").value : "",
      realtime_model: $("s-realtime-model").value,
      listen_mode: $("s-listen").value,
      pause_seconds: parseFloat($("s-pause").value) || 1.6,
      assistant_name: $("s-name").value.trim() || "Assistant",
      speak_answers: $("s-speak").checked,
      voice_engine: $("s-voice-engine").value,
      voice: $("s-voice").value,
      speech_to_text: $("s-stt").value,
      whisper_model: $("s-whisper").value,
      documents_only: $("s-docs-only").checked,
      keep_on_top: $("s-on-top").checked,
      profile: $("s-profile").value,
    };
  }

  async function saveKeys() {
    const p = $("s-provider").value;
    const key = $("s-key").value.trim();
    if (key) state = await api.set_key(p, key, $("s-remember").checked);
    else if (provider(p).has_key && provider(p).remembered !== $("s-remember").checked && !$("s-remember").checked) {
      state = await api.set_key(p, "", false);
    }
    const rtKey = $("s-rt-key").value.trim();
    if (rtKey) state = await api.set_key("openai", rtKey, $("s-rt-remember").checked);
  }

  async function saveSettings() {
    await saveKeys();
    state = await api.save_settings(collectSettings());
    fillSettings();
    applyState();
    $("settings").classList.add("hidden");
  }

  function openSettings() {
    fillSettings();
    $("settings").classList.remove("hidden");
  }

  function bindSettings() {
    for (const id of ["s-provider", "s-engine", "s-listen", "s-stt", "s-rt-where"]) {
      $(id).addEventListener("change", () => {
        if (id === "s-provider") { $("s-model").value = ""; $("s-base-url").value = provider($("s-provider").value).base_url || ""; }
        syncVisibility();
      });
    }
    $("save-settings").onclick = saveSettings;
    $("s-choose-folder").onclick = async () => { const f = await api.choose_folder(); if (f) { state = await api.get_state(); $("s-folder").textContent = f; } };
    $("s-clear-folder").onclick = async () => { await api.use_folder(""); state = await api.get_state(); $("s-folder").textContent = "No folder chosen"; $("s-doc-list").innerHTML = ""; };
    $("s-reindex").onclick = () => api.reindex();
    $("test-connection").onclick = async () => {
      const r = $("test-result");
      r.className = "hint"; r.textContent = "Testing...";
      await saveKeys();
      state = await api.save_settings(collectSettings());
      const err = await api.test_connection();
      r.textContent = err || "Connected. The model answered.";
      r.className = "hint " + (err ? "bad" : "ok");
      syncVisibility();
      showPrivacy();
    };
  }

  // ---------- startup ----------

  function applyState() {
    $("app-title").textContent = state.settings.window_title || state.app_name;
    showPrivacy();
    updateButtons();
  }

  async function refresh() {
    state = await api.get_state();
    applyState();
  }

  async function init() {
    api = window.pywebview.api;
    orb = new Orb($("orb"));
    bindControls();
    bindSettings();
    await refresh();
    setState("idle");
    if (!state.settings.first_run_done) {
      $("welcome").classList.remove("hidden");
      $("w-folder").onclick = async () => {
        const f = await api.choose_folder();
        if (f) { state = await api.get_state(); $("w-folder-name").textContent = f; }
      };
      $("welcome-other").onclick = async () => {
        $("welcome").classList.add("hidden");
        await api.finish_first_run();
        openSettings();
      };
      $("welcome-ok").onclick = async () => {
        const key = $("w-key").value.trim();
        const hasKey = provider("openai").has_key;
        if (!key && !hasKey) { $("w-error").textContent = "Paste an OpenAI API key, or choose Other setups."; return; }
        if (key) state = await api.set_key("openai", key, true);
        const name = $("w-name").value.trim() || "Assistant";
        state = await api.save_settings({ assistant_name: name, engine: "realtime", realtime_url: "", listen_mode: "open" });
        $("welcome").classList.add("hidden");
        await api.finish_first_run();
        updateButtons();
        api.start();
        toast(`Listening. Say "${name}" before a question.`, true);
      };
    }
  }

  window.addEventListener("pywebviewready", init);
})();
