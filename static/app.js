(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const state = {
    boot: null,
    auth: { enabled: false, user: null, csrf: "", registering: false },
    mode: "video",
    menuOpen: true,
    resultSlides: [],
    resultSlideIdx: 0,
    settings: { has_key: false, masked_key: "", model: "", models: [], token_limit: 20 },
    tokens: null,
    voices: [],
    themes: [],
    voiceGroups: [],
    minutes: 3,
    language: "id",
    tone: "informatif",
    aspect: "16:9",
    voice: "bima",
    speed: "normal",
    theme: "cinematic",
    gap: 0.5,
    sceneWords: 42,
    charVoices: false,
    charTouched: false,
    cast: [],
    draftCharacters: [],
    ideas: [],
    ideasTopic: "",
    selectedIdea: null,
    draft: null,
    draftContext: null,
    previewSectionIndex: 0,
    previewTab: "slide",
    previewReady: false,
    previewTimer: null,
    previewSeq: 0,
    loadingIdeas: false,
    loadingDraft: false,
    busyJob: false,
    currentJob: null,
    pollTimer: null,
    bottomTimer: null,
    tokenTicker: null,
    projects: [],
  };

  // ------------------------------------------------------------ utilities

  function toast(msg, type) {
    const t = $("toast");
    t.textContent = msg;
    t.className = "toast " + (type || "");
    t.classList.remove("hidden");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => t.classList.add("hidden"), 4600);
  }

  async function api(path, opts) {
    opts = opts || {};
    const init = { method: opts.method || "GET", headers: {} };
    init.credentials = "same-origin";
    if (init.method !== "GET" && state.auth.csrf) {
      init.headers["X-CSRF-Token"] = state.auth.csrf;
    }
    if (opts.body !== undefined && init.method !== "GET") {
      init.headers["Content-Type"] = "application/json";
      init.body = typeof opts.body === "string" ? opts.body : JSON.stringify(opts.body);
    }
    let resp;
    try {
      resp = await fetch(path, init);
    } catch (e) {
      const err = new Error("Tidak bisa terhubung ke server.");
      err.data = null;
      throw err;
    }
    let data = null;
    try {
      data = await resp.json();
    } catch (e) {
      data = null;
    }
    if (!resp.ok || (data && data.ok === false)) {
      const err = new Error((data && data.error) || "Permintaan gagal (HTTP " + resp.status + ")");
      err.data = data;
      err.status = resp.status;
      if (resp.status === 401 && state.auth.enabled && !path.startsWith("/api/auth/")) {
        state.auth.user = null;
        state.auth.csrf = "";
        $("authUser").classList.add("hidden");
        $("btnLogout").classList.add("hidden");
        showAuthModal();
      }
      throw err;
    }
    return data;
  }

  function handleApiError(err) {
    if (err && err.data && err.data.tokens) updateTokens(err.data.tokens);
    toast((err && err.message) || "Terjadi kesalahan.", "err");
  }

  function wordCount(text) {
    const m = (String(text || "").trim().match(/[\p{L}\p{N}]+(?:['’\-][\p{L}\p{N}]+)*/gu));
    return m ? m.length : 0;
  }

  function mmss(sec) {
    sec = Math.max(0, Math.round(sec));
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    const p = (n) => (n < 10 ? "0" + n : "" + n);
    return (h > 0 ? p(h) + ":" : "") + p(m) + ":" + p(s);
  }

  function fmtWait(sec) {
    sec = Math.max(0, Math.round(sec));
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    if (h > 0) return h + "j " + m + "m";
    if (m > 0) return m + "m " + s + "d";
    return s + "d";
  }

  function clip(text, n) {
    text = String(text || "").trim();
    return text.length > n ? text.slice(0, n - 1).trimEnd() + "…" : text;
  }

  function voiceById(id) {
    return state.voices.find((v) => v.id === id) || state.voices[0] || { id: "bima", name: "Bima", traits: "", genre: "", wpm_id: 150, wpm_en: 155, rate: 0 };
  }

  function speedById(id) {
    const speeds = (state.boot && state.boot.speeds) || [];
    return speeds.find((s) => s.id === id) || { id: "normal", rate: 0 };
  }

  function themeById(id) {
    return state.themes.find((t) => t.id === id) || state.themes[0] || { id: "cinematic", name: "Sinematik", desc: "" };
  }

  function themeHasAnim(x) {
    const t = x && typeof x === "object" ? x : themeById(x);
    return !!(t && (t.motion || t.anim));
  }

  function themeIsKartun(x) {
    const t = x && typeof x === "object" ? x : themeById(x);
    return !!(t && t.anim);
  }

  function themeIsStory(x) {
    const t = x && typeof x === "object" ? x : themeById(x);
    return !!(t && (t.story || t.anim));
  }

  function escHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
  }

  function toneById(id) {
    const tones = (state.boot && state.boot.tones) || [];
    return tones.find((t) => t.id === id) || { id: "informatif", label: "Informatif" };
  }

  function aspectById(id) {
    const a = (state.boot && state.boot.aspects) || [];
    return a.find((x) => x.id === id) || { id: "16:9", label: "16:9 — YouTube" };
  }

  function currentWpm() {
    const v = voiceById(state.voice);
    const sp = speedById(state.speed);
    const base = state.language === "id" ? v.wpm_id : v.wpm_en;
    return base * (1 + ((v.rate || 0) + (sp.rate || 0)) / 100);
  }

  function isImageMode() {
    return state.mode === "image";
  }

  function modeWord() {
    return isImageMode() ? "GAMBAR" : "VIDEO";
  }

  function applyModeUI() {
    const img = isImageMode();
    $("wsModeChip").textContent = "MODE: KONTEN " + modeWord();
    $("wsModeChip").className = "ws-mode-chip" + (img ? " image" : "");
    $("lblMinutes").textContent = img ? "// DURASI KONTEN (MENIT)" : "// DURASI VIDEO";
    $("lblAspect").textContent = img ? "// RASIO GAMBAR" : "// RASIO VIDEO";
    $("themeSub").textContent = img
      ? "32 gaya untuk slide gambar: Sinematik, Diorama, Glitch Newsroom, VHS, Blueprint Lab, Museum, dll."
      : "32 gaya animasi: Sinematik, Diorama, Glitch Newsroom, Impact Reel, VHS, Blueprint Lab, Museum, dll. — semua bergerak.";
    $("step2Note").textContent = img
      ? "AI menulis naskah lengkap sesuai ide & pengaturan di atas. Anda bisa melihat, mengedit, dan mengganti ide sebelum merender paket slide gambar."
      : "AI menulis naskah lengkap sesuai ide & pengaturan di atas. Anda bisa melihat, mengedit, dan mengganti ide sebelum render video.";
    $("step3Title").textContent = img
      ? "panel gambar (pratinjau & edit sebelum generate)"
      : "panel video (pratinjau & edit sebelum generate)";
    $("previewIdeaTitle").textContent = img ? "// TAMPILAN IDE GAMBAR" : "// TAMPILAN IDE VIDEO";
    $("lblVideoTitle").textContent = img ? "// JUDUL KONTEN" : "// JUDUL VIDEO";
    $("videoTitle").placeholder = img ? "Judul konten gambar" : "Judul video";
    $("btnGenerate").textContent = img ? "▶ GENERATE GAMBAR" : "▶ GENERATE VIDEO";
    $("btnNew").textContent = img ? "+ GAMBAR BARU" : "+ VIDEO BARU";
    $("outputIdle").innerHTML = img
      ? "Belum ada proses. Susun naskah di atas, lalu tekan <b>GENERATE GAMBAR</b>."
      : "Belum ada proses. Susun naskah di atas, lalu tekan <b>GENERATE VIDEO</b>.";
    document.querySelectorAll(".theme-badge").forEach((el) => {
      const kartun = el.dataset.kartun === "1";
      el.style.display = img && !kartun ? "none" : "";
      el.textContent = img ? "KARTUN" : "▶ ANIMASI";
    });
    const tabSlide = $("previewTabSlide");
    if (tabSlide) tabSlide.textContent = img ? "SLIDE CONTOH" : "CONTOH ADEGAN";
    const lblGap = $("lblGap");
    if (lblGap) lblGap.textContent = img ? "// JEDA PERPINDAHAN SLIDE (DETIK)" : "// JEDA ANTAR ADEGAN (DETIK)";
    const lblSceneWords = $("lblSceneWords");
    if (lblSceneWords) lblSceneWords.textContent = img ? "// KEPADATAN TEKS SLIDE" : "// KEPADATAN TEKS ADEGAN";
    updateContinueButton();
    checkStaleUI();
  }

  function updateContinueButton() {
    const btn = $("btnContinue");
    if (!btn) return;
    btn.textContent = isImageMode() ? "LANJUT: ATUR GAMBAR ↓" : "LANJUT: ATUR VIDEO ↓";
  }

  function updateMenuCounts() {
    const n = (state.projects || []).length;
    const el = $("menuProjCount");
    if (el) el.textContent = String(n);
  }

  function showMenu() {
    state.menuOpen = true;
    applyModeUI();
    $("workspace").classList.add("hidden");
    $("mainMenu").classList.remove("hidden");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function showWorkspace() {
    state.menuOpen = false;
    $("mainMenu").classList.add("hidden");
    $("workspace").classList.remove("hidden");
  }

  function openMode(mode) {
    state.mode = mode === "image" ? "image" : "video";
    applyModeUI();
    showWorkspace();
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  // ------------------------------------------------------------ tokens

  function updateTokens(t) {
    if (!t) return;
    state.tokens = t;
    const lim = Math.max(1, t.limit || 1);
    const rem = Math.max(0, t.remaining || 0);
    $("tokenText").textContent = rem + "/" + lim;
    $("tokenFill").style.width = Math.round((rem / lim) * 100) + "%";
    const box = $("tokenBox");
    box.classList.toggle("empty", rem <= 0);
    box.classList.toggle("low", rem > 0 && rem <= Math.max(1, Math.ceil(lim * 0.2)));
    updateTokenCountdown();
    updateAiButtons();
    updateSettingsTokenInfo();
  }

  function tokenBlocked() {
    return !!(state.settings.has_key && state.tokens && state.tokens.remaining <= 0);
  }

  function tokenLeftText() {
    if (!state.tokens) return "";
    const left = Math.max(0, state.tokens.reset_at - Date.now() / 1000);
    return fmtWait(left);
  }

  function updateTokenCountdown() {
    const t = state.tokens;
    if (!t) return;
    if (t.remaining <= 0) {
      const left = Math.max(0, Math.round(t.reset_at - Date.now() / 1000));
      if (left <= 0) {
        fetchTokens();
        return;
      }
      $("tokenReset").textContent = "HABIS • tunggu " + fmtWait(left);
    } else {
      $("tokenReset").textContent = "";
    }
    updateAiButtons();
    updateSettingsTokenInfo();
  }

  let fetchingTokens = false;
  async function fetchTokens() {
    if (fetchingTokens) return;
    fetchingTokens = true;
    try {
      const data = await api("/api/tokens");
      const wasBlocked = tokenBlocked();
      updateTokens(data.tokens);
      if (wasBlocked && data.tokens.remaining > 0) toast("Token AI kembali tersedia.", "ok");
    } catch (e) {
      /* ignore */
    } finally {
      fetchingTokens = false;
    }
  }

  function blockedByToken() {
    if (!tokenBlocked()) return false;
    updateTokenCountdown();
    toast("Token AI habis. Tunggu " + tokenLeftText() + " lagi — token kembali otomatis (jendela 5 jam).", "err");
    return true;
  }

  function blockedTitle() {
    return tokenBlocked() ? "Token AI habis — tunggu " + tokenLeftText() : "";
  }

  function updateAiButtons() {
    const exhausted = tokenBlocked();
    const title = blockedTitle();
    $("btnIdeas").disabled = state.loadingIdeas || exhausted;
    $("btnDraft").disabled = state.loadingDraft || exhausted;
    $("btnRegenerate").disabled = state.loadingDraft || exhausted;
    $("btnIdeas").title = title;
    $("btnDraft").title = title;
    $("btnRegenerate").title = title;
    updateGenerateButton();
  }

  function updateGenerateButton() {
    const g = $("btnGenerate");
    if (!g) return;
    g.disabled = !state.draft || state.busyJob || isDraftStale() || state.loadingDraft;
  }

  function updateSettingsTokenInfo() {
    const el = $("settingsTokenInfo");
    if (!el || !state.tokens) return;
    const t = state.tokens;
    if (!state.settings.has_key) {
      el.className = "settings-token-line";
      el.innerHTML = "Mode DEMO: token tidak terpakai (sisa <b>" + t.remaining + "/" + t.limit + "</b>). Isi API key agar AI menulis ide &amp; naskah.";
      return;
    }
    if (t.remaining <= 0) {
      el.className = "settings-token-line empty";
      el.innerHTML = "Token AI habis — tunggu <b>" + fmtWait(Math.max(0, t.reset_at - Date.now() / 1000)) + "</b> lagi. Token kembali otomatis (jendela 5 jam).";
    } else {
      el.className = "settings-token-line";
      const next = t.used > 0 ? " Token tertua kembali dalam " + fmtWait(Math.max(0, t.reset_at - Date.now() / 1000)) + "." : "";
      el.innerHTML = "Sisa token AI: <b>" + t.remaining + "/" + t.limit + "</b> dalam jendela 5 jam." + next;
    }
  }

  // ------------------------------------------------------------ bottom progress bar

  function showBottomBar(stage, pct, mode) {
    const bar = $("bottomProgress");
    bar.classList.remove("hidden", "indet", "done", "error");
    if (mode === "indet") bar.classList.add("indet");
    else if (mode === "done") bar.classList.add("done");
    else if (mode === "error") bar.classList.add("error");
    $("bpStage").textContent = stage || "Memproses…";
    if (mode === "indet") {
      $("bpPct").textContent = "…";
      $("bpFill").style.width = "35%";
    } else {
      const p = Math.max(0, Math.min(100, Number(pct) || 0));
      $("bpPct").textContent = Math.round(p) + "%";
      $("bpFill").style.width = p + "%";
    }
    document.body.classList.add("has-bottom-bar");
    clearTimeout(state.bottomTimer);
  }

  function hideBottomBar() {
    $("bottomProgress").classList.add("hidden");
    document.body.classList.remove("has-bottom-bar");
  }

  function hideBottomBarSoon(delay) {
    clearTimeout(state.bottomTimer);
    state.bottomTimer = setTimeout(hideBottomBar, delay || 700);
  }

  // ------------------------------------------------------------ bootstrap & init

  function applyBootstrap(data) {
    state.boot = data;
    state.voices = data.voices || [];
    state.themes = data.themes || [];
    state.voiceGroups = data.voice_groups || [];
    state.settings = Object.assign({ has_key: false, masked_key: "", model: "", models: [], token_limit: 20 }, data.settings || {});
    state.projects = data.projects || [];
    const d = data.defaults || {};
    state.minutes = d.minutes || 3;
    state.language = d.language || "id";
    state.tone = d.tone || "informatif";
    state.aspect = d.aspect || "16:9";
    state.voice = d.voice || (state.voices[0] && state.voices[0].id) || "bima";
    state.speed = d.speed || "normal";
    state.theme = d.theme || (state.themes[0] && state.themes[0].id) || "cinematic";
    state.gap = Number(d.gap != null ? d.gap : 0.5);
    state.sceneWords = Number(d.scene_words || 42);
    state.charVoices = typeof d.char_voices === "boolean" ? d.char_voices : themeIsStory(state.theme);
    state.charTouched = false;
    state.cast = [];
    state.draftCharacters = [];

    populateSelects(data);
    renderVoices();
    renderThemes();
    syncCharVoicesUI();
    updateChip();
    updateTokens(data.tokens);
    renderProjects(state.projects);
    updateEstimate();
    updatePreviewMeta();
    checkStaleUI();
    applyModeUI();
    updateMenuCounts();
  }

  function fillSelect(sel, options, value) {
    sel.innerHTML = "";
    options.forEach((o) => {
      const opt = document.createElement("option");
      opt.value = String(o.value);
      opt.textContent = o.label;
      sel.appendChild(opt);
    });
    sel.value = String(value);
  }

  function populateSelects(data) {
    fillSelect($("minutes"), (data.minutes_options || []).map((m) => ({ value: m, label: m + " menit" })), state.minutes);
    fillSelect($("tone"), (data.tones || []).map((t) => ({ value: t.id, label: t.label })), state.tone);
    fillSelect($("aspect"), (data.aspects || []).map((a) => ({ value: a.id, label: a.label })), state.aspect);
    fillSelect($("speed"), (data.speeds || []).map((s) => ({ value: s.id, label: s.label })), state.speed);
    fillSelect($("gap"), (data.gap_options || []).map((g) => ({ value: g.value, label: g.label })), state.gap);
    fillSelect($("sceneWords"), (data.scene_word_options || []).map((s) => ({ value: s.value, label: s.label })), state.sceneWords);
    $("language").value = state.language;
  }

  function renderVoices() {
    const wrap = $("voiceGroups");
    wrap.innerHTML = "";
    state.voiceGroups.forEach((group) => {
      const list = state.voices.filter((v) => v.group === group.id);
      if (!list.length) return;
      const gEl = document.createElement("div");
      gEl.className = "voice-group";
      const title = document.createElement("div");
      title.className = "voice-group-title";
      title.textContent = group.label.toUpperCase() + " — " + list.length + " SUARA";
      gEl.appendChild(title);
      const grid = document.createElement("div");
      grid.className = "voice-grid";
      list.forEach((v) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "voice-tile" + (v.id === state.voice ? " selected" : "");
        b.dataset.voice = v.id;
        b.title = v.name + " — " + v.traits + " • genre " + v.genre;
        const n = document.createElement("span");
        n.className = "voice-name";
        n.textContent = v.name;
        const tr = document.createElement("span");
        tr.className = "voice-traits";
        tr.textContent = v.traits;
        const ge = document.createElement("span");
        ge.className = "voice-genre";
        ge.textContent = v.genre;
        b.appendChild(n);
        b.appendChild(tr);
        b.appendChild(ge);
        b.addEventListener("click", () => setVoice(v.id));
        grid.appendChild(b);
      });
      gEl.appendChild(grid);
      wrap.appendChild(gEl);
    });
  }

  function setVoice(id) {
    state.voice = id;
    document.querySelectorAll(".voice-tile").forEach((el) => el.classList.toggle("selected", el.dataset.voice === id));
    updateCastInfo();
    updateEstimate();
    updatePreviewMeta();
    schedulePreview(150);
    checkStaleUI();
  }

  function renderThemes() {
    const grid = $("themeGrid");
    grid.innerHTML = "";
    state.themes.forEach((t) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "theme-tile" + (t.id === state.theme ? " selected" : "");
      b.dataset.theme = t.id;
      b.title = t.name + " — " + t.desc;
      const sw = document.createElement("div");
      sw.className = "theme-swatch";
      sw.style.background = "linear-gradient(135deg, " + t.bg + ", " + t.bg2 + ")";
      const l1 = document.createElement("div");
      l1.className = "sw-line";
      l1.style.top = "12px";
      l1.style.width = "58%";
      l1.style.background = t.text;
      l1.style.opacity = "0.9";
      const l2 = document.createElement("div");
      l2.className = "sw-line";
      l2.style.top = "21px";
      l2.style.width = "36%";
      l2.style.background = t.text;
      l2.style.opacity = "0.4";
      const bar = document.createElement("div");
      bar.className = "sw-bar";
      bar.style.background = t.accent;
      sw.appendChild(l1);
      sw.appendChild(l2);
      sw.appendChild(bar);
      const img = document.createElement("img");
      img.className = "theme-thumb";
      img.src = "/api/theme_thumb?id=" + encodeURIComponent(t.id);
      img.alt = "";
      img.loading = "lazy";
      img.draggable = false;
      img.addEventListener("error", () => { if (img.parentNode) img.parentNode.removeChild(img); });
      sw.appendChild(img);
      if (t.anim || t.motion) {
        const badge = document.createElement("span");
        badge.className = "theme-badge";
        badge.dataset.kartun = t.anim ? "1" : "0";
        badge.textContent = isImageMode() ? (t.anim ? "KARTUN" : "") : "▶ ANIMASI";
        if (isImageMode() && !t.anim) badge.style.display = "none";
        sw.appendChild(badge);
      }
      const info = document.createElement("div");
      info.className = "theme-info";
      const nm = document.createElement("span");
      nm.className = "theme-name";
      nm.textContent = t.name;
      const ds = document.createElement("span");
      ds.className = "theme-desc";
      ds.textContent = t.desc;
      info.appendChild(nm);
      info.appendChild(ds);
      b.appendChild(sw);
      b.appendChild(info);
      b.addEventListener("click", () => setTheme(t.id));
      grid.appendChild(b);
    });
  }

  function setTheme(id) {
    state.theme = id;
    document.querySelectorAll(".theme-tile").forEach((el) => el.classList.toggle("selected", el.dataset.theme === id));
    if (!state.charTouched) {
      const def = themeIsStory(id);
      if (state.charVoices !== def) {
        state.charVoices = def;
        syncCharVoicesUI();
      }
    }
    updateCastInfo();
    updateEstimate();
    updatePreviewMeta();
    checkStaleUI();
    schedulePreview(120);
  }

  function syncCharVoicesUI() {
    const sel = $("charVoices");
    if (sel) sel.value = state.charVoices ? "1" : "0";
    updateCastInfo();
  }

  function updateCastInfo() {
    const el = $("castInfo");
    if (!el) return;
    const th = themeById(state.theme);
    const narrator = voiceById(state.voice);
    const nLabel = escHtml(narrator.name) + (narrator.traits ? " (" + escHtml(narrator.traits) + ")" : "");
    if (!state.charVoices) {
      let html = '<span class="cast-chip cast-off">Narator saja: <b>' + nLabel + "</b></span>";
      if (themeIsStory(th)) {
        html += '<span class="cast-warn">Gaya "' + escHtml(th.name) + '" dibuat untuk cerita berkarakter — aktifkan suara karakter agar tiap tokoh punya suara berbeda.</span>';
      }
      el.innerHTML = html;
      return;
    }
    let html = '<span class="cast-chip cast-narr">Narator → <b>' + nLabel + "</b></span>";
    const cast = state.cast || [];
    if (cast.length) {
      cast.forEach((c) => {
        html += '<span class="cast-chip">' + escHtml(c.name) + " → <b>" + escHtml(c.voice_name || "?") + "</b>" +
          (c.traits ? ' <span class="cast-traits">(' + escHtml(c.traits) + ")</span>" : "") + "</span>";
      });
    } else {
      html += '<span class="cast-hint">Karakter &amp; suara dicocokkan otomatis saat naskah disusun (dialog ditulis dengan format Nama: "kalimat").</span>';
    }
    el.innerHTML = html;
  }

  function updateChip() {
    const has = state.settings.has_key;
    const ollama = state.settings.ollama || {};
    const ollamaReady = !!ollama.available;
    const chip = $("modeChip");
    chip.textContent = has ? "[ GEMINI OPSIONAL ]" : (ollamaReady ? "[ AI GRATIS SIAP ]" : "[ MODE DEMO ]");
    chip.className = "chip " + (has || ollamaReady ? "chip-ok" : "chip-warn");
    $("footerMode").textContent = has
      ? "MODE AI — " + (state.settings.model || "gemini") + " • key " + (state.settings.masked_key || "tersimpan")
      : (ollamaReady ? "AI GRATIS — Ollama lokal • " + (state.settings.ollama_model || "llama3.2") : "MODE DEMO — naskah contoh lokal");
    const f2 = $("footerMode2");
    if (f2) f2.textContent = $("footerMode").textContent;
    const ms = $("menuStatus");
    if (ms) {
      ms.textContent = has
        ? "[ AI READY ] — " + (state.settings.model || "gemini") + " • key " + (state.settings.masked_key || "tersimpan")
        : (ollamaReady ? "[ AI GRATIS SIAP ] — Ollama lokal " + (state.settings.ollama_model || "llama3.2") : "[ MODE DEMO ] — naskah contoh lokal");
      ms.className = "hero-status" + (has ? " ready" : "");
    }
    $("ideasHint").textContent = has
      ? "Tulis tema/ide, lalu tekan tombol untuk mendapatkan 3 pilihan ide berbeda yang sesuai tema Anda. (1 token AI)"
      : (ollamaReady
        ? "Ollama lokal menghasilkan ide & naskah gratis, cepat, dan tanpa biaya token."
        : "Mode demo: 3 ide contoh dibuat lokal. Aktifkan Ollama atau Gemini untuk AI sungguhan.");
  }

  // ------------------------------------------------------------ step 1: ide

  function currentIdeaPayload() {
    if (!state.selectedIdea) return null;
    if (state.selectedIdea.type === "ai") {
      const it = state.ideas[state.selectedIdea.index];
      if (!it) return null;
      return {
        idea: it.title + " — " + it.logline + " (pendekatan: " + it.label + ")",
        idea_title: it.title,
      };
    }
    if (state.selectedIdea.type === "own") {
      const text = $("ownIdea").value.trim();
      if (text.length < 3) return null;
      return { idea: text, idea_title: "" };
    }
    return null;
  }

  function renderIdeas() {
    const wrap = $("ideaCards");
    wrap.innerHTML = "";
    state.ideas.forEach((it, idx) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "idea-card";
      b.dataset.idx = String(idx);
      b.innerHTML = "";
      const head = document.createElement("div");
      head.className = "idea-card-head";
      const tag = document.createElement("span");
      tag.className = "idea-tag";
      tag.textContent = it.label || "Ide";
      const dot = document.createElement("span");
      dot.className = "radio-dot";
      head.appendChild(tag);
      head.appendChild(dot);
      const h = document.createElement("h3");
      h.className = "idea-title";
      h.textContent = it.title;
      const p = document.createElement("p");
      p.className = "idea-logline";
      p.textContent = it.logline || "";
      b.appendChild(head);
      b.appendChild(h);
      b.appendChild(p);
      b.addEventListener("click", () => {
        state.selectedIdea = { type: "ai", index: idx };
        $("ownRadio").checked = false;
        updateSelectedIdeaUI();
      });
      wrap.appendChild(b);
    });
  }

  function updateSelectedIdeaUI() {
    const sel = state.selectedIdea;
    document.querySelectorAll("#ideaCards .idea-card").forEach((el) => {
      el.classList.toggle("selected", !!(sel && sel.type === "ai" && Number(el.dataset.idx) === sel.index));
    });
    const ownSelected = !!(sel && sel.type === "own");
    $("ownCard").classList.toggle("selected", ownSelected);
    if (ownSelected) $("ownRadio").checked = true;
    const ip = currentIdeaPayload();
    $("btnContinue").disabled = !ip;
    $("selectedIdeaInfo").textContent = ip
      ? "Ide dipilih: " + clip(ip.idea_title || ip.idea, 90) + " — tekan LANJUT untuk mengatur " + (isImageMode() ? "gambar." : "video.")
      : ownSelected
        ? "Tulis ide Anda sendiri di kotak di atas (minimal 3 karakter) untuk melanjutkan."
        : "Pilih salah satu ide di atas untuk melanjutkan.";
    checkStaleUI();
  }

  async function makeIdeas() {
    const topic = $("topic").value.trim();
    if (topic.length < 3) {
      toast("Tulis tema/ide dulu (minimal 3 karakter).", "err");
      $("topic").focus();
      return;
    }
    if (state.loadingIdeas) return;
    if (blockedByToken()) return;
    state.loadingIdeas = true;
    $("btnIdeas").textContent = "MENYUSUN 3 IDE…";
    updateAiButtons();
    $("btnIdeas").disabled = true;
    showBottomBar(state.settings.has_key ? "AI sedang menyusun 3 pilihan ide…" : "Menyusun 3 pilihan ide (mode demo)…", 0, "indet");
    try {
      const data = await api("/api/ideas", { method: "POST", body: { topic: topic, language: state.language } });
      if (data.tokens) updateTokens(data.tokens);
      state.ideas = data.ideas || [];
      state.ideasTopic = topic;
      state.selectedIdea = state.ideas.length ? { type: "ai", index: 0 } : null;
      $("ownIdea").value = "";
      $("ownRadio").checked = false;
      renderIdeas();
      $("ideasArea").classList.remove("hidden");
      updateSelectedIdeaUI();
      if (data.demo) toast("Mode demo: 3 ide contoh dibuat lokal. Isi API key Gemini untuk ide AI asli.", "warn");
      else toast("3 pilihan ide siap. Pilih salah satu atau pakai ide sendiri.", "ok");
    } catch (err) {
      handleApiError(err);
    } finally {
      state.loadingIdeas = false;
      $("btnIdeas").textContent = "✦ BUAT 3 PILIHAN IDE";
      updateAiButtons();
      hideBottomBarSoon();
    }
  }

  function continueToSettings() {
    const ip = currentIdeaPayload();
    if (!ip) {
      toast("Pilih ide dulu (atau tulis ide sendiri).", "err");
      return;
    }
    $("step2IdeaChip").textContent = "IDE: " + clip(ip.idea_title || ip.idea, 70);
    $("step2").classList.remove("hidden");
    updateEstimate();
    checkStaleUI();
    $("step2").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // ------------------------------------------------------------ step 2: estimate & draft context

  function updateEstimate() {
    const v = voiceById(state.voice);
    const wpm = currentWpm();
    const totalSec = state.minutes * 60;
    const cover = 2.5;
    const gap = state.gap;
    const guessWords = Math.max(30, Math.round((Math.max(20, totalSec - cover) / 60) * wpm));
    const nEst = Math.max(1, Math.round(guessWords / Math.max(20, state.sceneWords * 0.78)));
    const narrSec = Math.max(20, totalSec - cover - gap * Math.max(0, nEst - 1));
    const words = Math.max(30, Math.round((narrSec / 60) * wpm));
    const sections = Math.max(3, Math.min(20, Math.floor(state.minutes / 1.2 + 0.5)));
    const scenes = Math.max(nEst, sections);
    const th = themeById(state.theme);
    const kartunT = themeIsKartun(th);
    const animV = themeHasAnim(th) && !isImageMode();
    let html = "Perkiraan: <b>~" + words + " kata</b> • <b>" + sections + " bagian</b> • <b>~" + scenes + (animV ? " adegan animasi</b>" : " slide</b>") +
      " • suara <b>" + v.name + "</b> (~" + Math.round(wpm) + " kata/menit)" +
      (state.charVoices ? " <b>+ karakter</b>" : "") + " • jeda <b>" + gap + " dtk</b> • " +
      (isImageMode() ? "gaya gambar " : "grafik ") + "<b>" + th.name + "</b>" +
      (animV ? (kartunT ? " (video kartun beranimasi)" : " (video beranimasi)") : (isImageMode() && kartunT ? " (kartun)" : ""));
    if (state.minutes >= 10) {
      const estMin = Math.round(1 + (state.minutes - 0.04) * 0.55 / 3 + state.minutes * 0.35 + (state.settings.has_key ? sections * 0.08 : 0.02));
      html += '<br><span class="est-warn">Durasi panjang: estimasi proses ± ' + estMin + " menit. Sebaiknya komputer tidak dipakai untuk hal berat.</span>";
    }
    $("estimate").innerHTML = html;
  }

  function currentContext() {
    const ip = currentIdeaPayload();
    return JSON.stringify({
      topic: $("topic").value.trim(),
      idea: ip ? ip.idea : "",
      idea_title: ip ? ip.idea_title : "",
      minutes: state.minutes,
      language: state.language,
      tone: state.tone,
      voice: state.voice,
      speed: state.speed,
      gap: state.gap,
      scene_words: state.sceneWords,
      char_voices: state.charVoices,
    });
  }

  function isDraftStale() {
    return !!state.draft && state.draftContext !== currentContext();
  }

  function checkStaleUI() {
    const stale = isDraftStale();
    const hasDraft = !!state.draft;
    if (hasDraft) {
      $("btnRegenerate").classList.toggle("hidden", !stale);
      if (stale) {
        $("generateNote").textContent = "Pengaturan atau ide berubah — klik SUSUN ULANG PRATINJAU agar naskah menyesuaikan, atau kembali dengan GANTI IDE.";
        $("generateNote").className = "generate-note warn";
      } else {
        $("generateNote").textContent = "Periksa naskah & tampilan. Jika sudah benar, tekan GENERATE " + modeWord() + ".";
        $("generateNote").className = "generate-note";
      }
      $("draftBadge").textContent = state.loadingDraft ? "MENYUSUN…" : state.draft.demo ? "DRAF DEMO" : "DRAF AI";
      $("draftBadge").className = "badge " + (state.draft.demo ? "demo" : "ai");
    }
    $("btnDraft").textContent = state.loadingDraft
      ? "MENYUSUN NASKAH…"
      : hasDraft
        ? "↻ SUSUN ULANG PRATINJAU NASKAH (1 TOKEN)"
        : "✦ SUSUN PRATINJAU NASKAH (1 TOKEN)";
    updateAiButtons();
    updateGenerateButton();
  }

  async function makeDraft() {
    const topic = $("topic").value.trim();
    const ip = currentIdeaPayload();
    if (topic.length < 3) {
      toast("Tema/ide masih kosong (minimal 3 karakter).", "err");
      $("topic").focus();
      return;
    }
    if (!ip) {
      toast("Pilih ide dulu di Langkah 1 (atau tulis ide sendiri).", "err");
      return;
    }
    if (state.loadingDraft || state.loadingIdeas) return;
    if (blockedByToken()) return;
    state.loadingDraft = true;
    checkStaleUI();
    $("btnDraft").disabled = true;
    $("btnRegenerate").disabled = true;
    const isAi = state.settings.has_key;
    showBottomBar(
      isAi ? "AI sedang menulis naskah lengkap… (bisa 1–2 menit untuk durasi panjang)" : "Menyusun naskah pratinjau (mode demo)…",
      0, "indet"
    );
    const payload = {
      mode: state.mode,
      topic: topic,
      idea: ip.idea,
      idea_title: ip.idea_title,
      minutes: state.minutes,
      language: state.language,
      tone: state.tone,
      voice: state.voice,
      speed: state.speed,
      gap: state.gap,
      scene_words: state.sceneWords,
      char_voices: state.charVoices,
    };
    try {
      const data = await api("/api/draft", { method: "POST", body: payload });
      if (data.tokens) updateTokens(data.tokens);
      applyDraft(data.draft);
      toast(
        data.draft.demo
          ? "Naskah pratinjau (demo) siap. Periksa & edit dulu sebelum GENERATE " + modeWord() + "."
          : "Naskah AI siap. Periksa, edit bila perlu, lalu GENERATE " + modeWord() + ".",
        "ok"
      );
      $("step3").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      handleApiError(err);
    } finally {
      state.loadingDraft = false;
      updateAiButtons();
      checkStaleUI();
      hideBottomBarSoon();
    }
  }

  // ------------------------------------------------------------ step 3: preview & edit

  function applyDraft(d) {
    const sections = (d.sections || []).map((s) => ({ heading: s.heading || "Bagian", text: s.text || "" })).filter((s) => s.text.trim().length > 0);
    state.draft = {
      title: d.title || "Judul Video",
      sections: sections.length ? sections : [{ heading: "Bagian 1", text: "" }],
      demo: !!d.demo,
    };
    state.draftContext = currentContext();
    state.cast = Array.isArray(d.cast) ? d.cast : [];
    state.draftCharacters = Array.isArray(d.characters) ? d.characters : [];
    state.previewSectionIndex = 0;
    state.previewTab = "slide";
    state.previewReady = false;
    $("step3").classList.remove("hidden");
    $("videoTitle").value = state.draft.title;
    renderScriptSections();
    updateCastInfo();
    updateDraftStats();
    $("previewEmpty").textContent = "Menyiapkan pratinjau…";
    $("previewStage").classList.remove("loading");
    showPreviewTab();
    updatePreviewMeta();
    checkStaleUI();
    schedulePreview(60);
  }

  function autoGrow(ta) {
    ta.style.height = "auto";
    const h = Math.min(540, Math.max(84, ta.scrollHeight + 2));
    ta.style.height = h + "px";
  }

  function renderScriptSections() {
    const wrap = $("scriptSections");
    wrap.innerHTML = "";
    state.draft.sections.forEach((sec, i) => {
      const card = document.createElement("div");
      card.className = "script-card" + (i === state.previewSectionIndex ? " active" : "");
      card.dataset.index = String(i);
      const head = document.createElement("div");
      head.className = "script-card-head";
      const num = document.createElement("span");
      num.className = "script-num";
      num.textContent = "BAGIAN " + (i + 1 < 10 ? "0" : "") + (i + 1);
      const hIn = document.createElement("input");
      hIn.type = "text";
      hIn.className = "script-heading";
      hIn.maxLength = 80;
      hIn.value = sec.heading;
      hIn.setAttribute("aria-label", "Judul bagian " + (i + 1));
      const wSpan = document.createElement("span");
      wSpan.className = "script-words";
      wSpan.textContent = wordCount(sec.text) + " kata";
      head.appendChild(num);
      head.appendChild(hIn);
      head.appendChild(wSpan);
      const ta = document.createElement("textarea");
      ta.className = "script-text";
      ta.value = sec.text;
      ta.setAttribute("aria-label", "Teks suara bagian " + (i + 1));
      ta.spellcheck = false;

      const activate = () => setActivePreviewSection(i);
      hIn.addEventListener("focus", activate);
      ta.addEventListener("focus", activate);
      hIn.addEventListener("input", () => {
        state.draft.sections[i].heading = hIn.value;
        schedulePreview(800);
      });
      ta.addEventListener("input", () => {
        state.draft.sections[i].text = ta.value;
        autoGrow(ta);
        wSpan.textContent = wordCount(ta.value) + " kata";
        updateDraftStats();
        schedulePreview(950);
      });
      card.appendChild(head);
      card.appendChild(ta);
      wrap.appendChild(card);
      requestAnimationFrame(() => autoGrow(ta));
    });
  }

  function setActivePreviewSection(i) {
    if (state.previewSectionIndex === i) return;
    state.previewSectionIndex = i;
    document.querySelectorAll(".script-card").forEach((el) => el.classList.toggle("active", Number(el.dataset.index) === i));
    schedulePreview(260);
  }

  function draftTotals() {
    const d = state.draft;
    let words = 0;
    let scenes = 0;
    d.sections.forEach((s) => {
      const w = wordCount(s.text);
      words += w;
      scenes += Math.max(1, Math.round(w / Math.max(12, state.sceneWords * 0.8)));
    });
    const wpm = Math.max(60, currentWpm());
    const secs = 2.5 + (words / wpm) * 60 + state.gap * Math.max(0, scenes - 1);
    return { words: words, scenes: scenes, secs: secs, wpm: wpm };
  }

  function updateDraftStats() {
    if (!state.draft) return;
    const t = draftTotals();
    $("scriptWords").textContent = state.draft.sections.length + " bagian • " + t.words + " kata";
    $("draftStats").innerHTML = "≈ <b>" + t.words + " kata</b> • <b>" + t.scenes + " slide</b><br>estimasi durasi <b>" + mmss(t.secs) + "</b>";
    document.querySelectorAll(".script-card").forEach((card) => {
      const i = Number(card.dataset.index);
      const s = state.draft.sections[i];
      if (!s) return;
      const sp = card.querySelector(".script-words");
      if (sp) sp.textContent = wordCount(s.text) + " kata";
    });
    updateGenerateButton();
  }

  function updatePreviewMeta() {
    const el = $("previewMeta");
    if (!el) return;
    const th = themeById(state.theme);
    const v = voiceById(state.voice);
    const parts = [state.aspect, th.name + (isImageMode() ? (themeIsKartun(th) ? " (kartun)" : "") : (themeIsKartun(th) ? " (kartun beranimasi)" : " (video beranimasi)")), v.name + " (" + v.traits + ")"];
    if (state.charVoices) {
      const n = (state.cast || []).length;
      parts.push(n ? "narator + " + n + " suara karakter" : "narator + suara karakter");
    }
    el.textContent = parts.join(" • ");
  }

  function showPreviewTab() {
    const ready = state.previewReady && !!state.draft;
    $("previewEmpty").classList.toggle("hidden", ready);
    $("previewCover").classList.toggle("hidden", !(ready && state.previewTab === "cover"));
    $("previewSlide").classList.toggle("hidden", !(ready && state.previewTab === "slide"));
    $("previewTabSlide").classList.toggle("active", state.previewTab === "slide");
    $("previewTabCover").classList.toggle("active", state.previewTab === "cover");
  }

  function schedulePreview(delay) {
    if (!state.draft) return;
    clearTimeout(state.previewTimer);
    state.previewTimer = setTimeout(refreshPreview, delay == null ? 600 : delay);
  }

  async function refreshPreview() {
    if (!state.draft) return;
    const sec = state.draft.sections[state.previewSectionIndex] || state.draft.sections[0];
    if (!sec) return;
    const payload = {
      title: $("videoTitle").value.trim() || state.draft.title || "Judul Video",
      topic: $("topic").value.trim() || state.draft.title || "Topik",
      heading: sec.heading,
      text: sec.text || sec.heading || "Contoh teks narasi",
      theme: state.theme,
      aspect: state.aspect,
      minutes: state.minutes,
      language: state.language,
      voice: state.voice,
      scene_words: state.sceneWords,
      char_voices: state.charVoices,
      cast: state.cast || [],
      characters: state.draftCharacters || [],
    };
    const seq = ++state.previewSeq;
    $("previewStage").classList.add("loading");
    $("previewStatus").textContent = "memperbarui tampilan…";
    try {
      const data = await api("/api/preview", { method: "POST", body: payload });
      if (seq !== state.previewSeq) return;
      $("previewCover").src = data.cover;
      $("previewSlide").src = data.slide;
      if (!(state.cast || []).length && Array.isArray(data.cast) && data.cast.length) {
        state.cast = data.cast;
        updateCastInfo();
      }
      state.previewReady = true;
      showPreviewTab();
      updatePreviewMeta();
      $("previewStatus").textContent = "";
    } catch (err) {
      if (seq !== state.previewSeq) return;
      $("previewStatus").textContent = "gagal memperbarui pratinjau";
      if (!state.previewReady) {
        $("previewEmpty").textContent = "Pratinjau gagal dibuat: " + err.message;
        $("previewEmpty").classList.remove("hidden");
      }
    } finally {
      if (seq === state.previewSeq) $("previewStage").classList.remove("loading");
    }
  }

  // ------------------------------------------------------------ generate job

  function resetOutputForRun() {
    $("outputIdle").classList.add("hidden");
    $("resultBox").classList.add("hidden");
    $("stageBox").classList.remove("hidden");
    $("stageText").textContent = "Menyiapkan…";
    $("stagePct").textContent = "0%";
    $("progressBar").style.width = "0%";
    $("logBox").innerHTML = "";
    $("logBox").dataset.count = "0";
    $("btnCancel").classList.remove("hidden");
    $("btnCancel").disabled = false;
    $("btnCancel").textContent = "■ BATALKAN PROYEK";
    $("finalPreviewBox").classList.add("hidden");
    const v = $("videoPlayer");
    try { v.pause(); } catch (e) {}
    v.removeAttribute("src");
    try { v.load(); } catch (e) {}
    const au = $("resultAudio");
    try { au.pause(); } catch (e) {}
    au.removeAttribute("src");
    try { au.load(); } catch (e) {}
    $("resultImageBox").classList.add("hidden");
  }

  async function startGenerate() {
    if (state.busyJob || state.loadingDraft) return;
    if (!state.draft) {
      toast("Susun pratinjau naskah dulu di Langkah 2.", "err");
      return;
    }
    if (isDraftStale()) {
      toast("Pengaturan atau ide berubah — susun ulang pratinjau dulu sebelum generate.", "warn");
      return;
    }
    const sections = state.draft.sections
      .map((s) => ({ heading: (s.heading || "").trim() || "Bagian", text: (s.text || "").trim() }))
      .filter((s) => s.text.length > 0);
    if (!sections.length) {
      toast("Naskah kosong. Tulis minimal satu bagian teks suara.", "err");
      return;
    }
    const topic = $("topic").value.trim() || state.draft.title;
    const title = $("videoTitle").value.trim() || state.draft.title || topic;
    const ip = currentIdeaPayload();
    const params = {
      mode: state.mode,
      topic: topic,
      idea: ip ? ip.idea : "",
      title: title,
      sections: sections,
      minutes: state.minutes,
      language: state.language,
      tone: state.tone,
      aspect: state.aspect,
      voice: state.voice,
      speed: state.speed,
      theme: state.theme,
      gap: state.gap,
      scene_words: state.sceneWords,
      char_voices: state.charVoices,
      characters: (state.draftCharacters || []).map((c) => ({ name: c.name, gender: c.gender || "", trait: c.trait || "" })),
    };
    state.busyJob = true;
    updateAiButtons();
    checkStaleUI();
    resetOutputForRun();
    $("outputPanel").scrollIntoView({ behavior: "smooth", block: "start" });
    showBottomBar("Mengirim proyek ke antrean…", 0, "run");
    try {
      const data = await api("/api/jobs", { method: "POST", body: { params: params } });
      startPolling(data.job.id);
    } catch (err) {
      state.busyJob = false;
      $("btnCancel").classList.add("hidden");
      handleApiError(err);
      showBottomBar("Gagal memulai: " + err.message, 0, "error");
      setTimeout(hideBottomBar, 6000);
      updateAiButtons();
      checkStaleUI();
    }
  }

  function startPolling(jobId) {
    state.currentJob = jobId;
    clearTimeout(state.pollTimer);
    const tick = async () => {
      if (state.currentJob !== jobId) return;
      try {
        const data = await api("/api/jobs/" + jobId);
        const job = data.job;
        renderJob(job);
        if (job.status === "done" || job.status === "error" || job.status === "cancelled") {
          state.currentJob = null;
          return;
        }
      } catch (err) {
        if (err.status === 404) {
          state.currentJob = null;
          state.busyJob = false;
          $("btnCancel").classList.add("hidden");
          showBottomBar("Job tidak ditemukan.", 0, "error");
          setTimeout(hideBottomBar, 5000);
          updateAiButtons();
          checkStaleUI();
          return;
        }
      }
      state.pollTimer = setTimeout(tick, 1100);
    };
    tick();
  }

  function renderJob(job) {
    $("stageBox").classList.remove("hidden");
    $("outputIdle").classList.add("hidden");
    $("stageText").textContent = job.stage || "Memproses…";
    $("stagePct").textContent = Math.round(job.progress || 0) + "%";
    $("progressBar").style.width = Math.max(0, Math.min(100, job.progress || 0)) + "%";
    const pctNow = Number(job.progress || 0);
    if (pctNow >= 92 && state.previewReady) {
      const source = state.previewTab === "cover" ? $("previewCover").src : $("previewSlide").src;
      if (source) {
        $("finalPreviewImg").src = source;
        $("finalPreviewBox").classList.remove("hidden");
      }
    }

    const logBox = $("logBox");
    const logs = job.logs || [];
    if (logBox.dataset.count !== String(logs.length)) {
      logBox.dataset.count = String(logs.length);
      logBox.innerHTML = "";
      logs.forEach((line) => {
        const div = document.createElement("div");
        div.className = "log-line" + (line.indexOf("GAGAL") >= 0 ? " err" : line.indexOf("SELESAI") >= 0 ? " ok" : "");
        div.textContent = line;
        logBox.appendChild(div);
      });
      logBox.scrollTop = logBox.scrollHeight;
    }

    if (job.status === "done") {
      state.busyJob = false;
      $("btnCancel").classList.add("hidden");
      const doneImg = !!(job.project && job.project.mode === "image");
      showBottomBar(doneImg ? "Selesai — slide gambar siap!" : "Selesai — video siap!", 100, "done");
      hideBottomBarSoon(2800);
      showResult(job.project);
      loadProjects();
      updateAiButtons();
      checkStaleUI();
      toast(doneImg ? "Konten gambar selesai dibuat." : "Video selesai dirender.", "ok");
    } else if (job.status === "error") {
      state.busyJob = false;
      $("btnCancel").classList.add("hidden");
      showBottomBar("Gagal: " + (job.error || "terjadi kesalahan"), job.progress || 0, "error");
      setTimeout(hideBottomBar, 8000);
      toast(job.error || "Proyek gagal.", "err");
      updateAiButtons();
      checkStaleUI();
    } else if (job.status === "cancelled") {
      state.busyJob = false;
      $("btnCancel").classList.add("hidden");
      showBottomBar("Proyek dibatalkan.", job.progress || 0, "error");
      hideBottomBarSoon(1600);
      toast("Proyek dibatalkan.", "warn");
      updateAiButtons();
      checkStaleUI();
    } else {
      const pct = job.progress || 0;
      showBottomBar((job.status === "queued" ? "Antrean: " : "") + (job.stage || "Memproses…"), pct, pct <= 0 ? "run" : "run");
    }
  }

  async function cancelJob() {
    if (!state.currentJob) return;
    const btn = $("btnCancel");
    btn.disabled = true;
    btn.textContent = "MEMBATALKAN…";
    try {
      await api("/api/jobs/" + state.currentJob + "/cancel", { method: "POST", body: {} });
      toast("Permintaan batal dikirim…", "warn");
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "■ BATALKAN PROYEK";
      handleApiError(err);
    }
  }

  // ------------------------------------------------------------ result & projects

  function showResult(p) {
    if (!p) return;
    const isImg = p.mode === "image";
    if (state.mode !== (isImg ? "image" : "video")) {
      state.mode = isImg ? "image" : "video";
      applyModeUI();
    }
    $("outputIdle").classList.add("hidden");
    $("stageBox").classList.add("hidden");
    $("resultBox").classList.remove("hidden");
    $("resultTitle").textContent = p.title || (isImg ? "Konten Gambar" : "Video");
    const parts = [];
    parts.push(isImg ? "KONTEN GAMBAR" : "KONTEN VIDEO");
    if (isImg && p.slide_count) parts.push(p.slide_count + " slide gambar");
    if (p.duration_label) parts.push(p.duration_label);
    if (p.aspect) parts.push(p.aspect);
    if (p.voice_name) parts.push("VO " + p.voice_name + (p.voice_traits ? " (" + p.voice_traits + ")" : ""));
    if (p.theme_name) parts.push((isImg ? "gaya " : "grafik ") + p.theme_name);
    if (p.animated) parts.push(themeIsKartun(p.theme) ? "video kartun beranimasi" : "video beranimasi");
    if (p.cast && p.cast.length) parts.push(p.cast.length + " suara karakter dicampur");
    if (p.word_count) parts.push(p.word_count + " kata");
    parts.push(p.demo ? "DEMO" : "GEMINI AI");
    if (p.edited_script) parts.push("naskah diedit");
    $("resultMeta").textContent = parts.join("  //  ");

    $("dlSrt").href = (p.srt_url || "#") + "?download=1";
    $("dlScript").href = (p.script_url || "#") + "?download=1";
    $("dlVideo").classList.toggle("hidden", isImg || !p.video_url);
    $("dlZip").classList.toggle("hidden", !isImg || !p.zip_url);
    $("dlAudio").classList.toggle("hidden", !isImg || !p.audio_url);
    $("resultVideoBox").classList.toggle("hidden", isImg);
    $("resultImageBox").classList.toggle("hidden", !isImg);

    const v = $("videoPlayer");
    const au = $("resultAudio");
    if (isImg) {
      try { v.pause(); } catch (e) {}
      v.removeAttribute("src");
      try { v.load(); } catch (e) {}
      $("dlZip").href = (p.zip_url || "#") + "?download=1";
      $("dlAudio").href = (p.audio_url || "#") + "?download=1";
      if (p.audio_url) {
        au.src = p.audio_url;
        $("resultAudioBox").classList.remove("hidden");
      } else {
        au.removeAttribute("src");
        try { au.load(); } catch (e) {}
        $("resultAudioBox").classList.add("hidden");
      }
      const slides = (p.slide_urls && p.slide_urls.length) ? p.slide_urls.slice() : (p.cover_url ? [p.cover_url] : []);
      renderResultSlides(slides);
    } else {
      try { au.pause(); } catch (e) {}
      au.removeAttribute("src");
      try { au.load(); } catch (e) {}
      v.src = (p.video_url || "") + "?t=" + Date.now();
      $("dlVideo").href = (p.video_url || "#") + "?download=1";
      state.resultSlides = [];
    }
  }

  function renderResultSlides(urls) {
    state.resultSlides = urls || [];
    state.resultSlideIdx = 0;
    const gallery = $("imageGallery");
    gallery.innerHTML = "";
    const has = state.resultSlides.length > 0;
    $("resultImageBox").classList.toggle("no-slides", !has);
    $("resultImgPrev").classList.toggle("hidden", state.resultSlides.length < 2);
    $("resultImgNext").classList.toggle("hidden", state.resultSlides.length < 2);
    if (!has) {
      $("resultImage").removeAttribute("src");
      $("resultImageCounter").textContent = "";
      return;
    }
    state.resultSlides.forEach((url, i) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "gallery-thumb" + (i === 0 ? " active" : "");
      b.title = "Slide " + (i + 1);
      const img = document.createElement("img");
      img.loading = "lazy";
      img.alt = "Slide " + (i + 1);
      img.src = url;
      b.appendChild(img);
      b.addEventListener("click", () => setResultSlide(i));
      gallery.appendChild(b);
    });
    setResultSlide(0);
  }

  function setResultSlide(i) {
    const n = state.resultSlides.length;
    if (!n) return;
    state.resultSlideIdx = ((i % n) + n) % n;
    $("resultImage").src = state.resultSlides[state.resultSlideIdx];
    $("resultImageCounter").textContent = "SLIDE " + (state.resultSlideIdx + 1) + " / " + n;
    document.querySelectorAll("#imageGallery .gallery-thumb").forEach((el, idx) => {
      el.classList.toggle("active", idx === state.resultSlideIdx);
    });
  }

  async function loadProjects() {
    try {
      const data = await api("/api/projects");
      state.projects = data.projects || [];
      renderProjects(state.projects);
    } catch (e) { /* ignore */ }
  }

  function fmtDate(ts) {
    if (!ts) return "";
    const d = new Date(ts * 1000);
    const p = (n) => (n < 10 ? "0" + n : "" + n);
    return p(d.getDate()) + "/" + p(d.getMonth() + 1) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
  }

  function renderProjects(projects) {
    const grid = $("projectsGrid");
    const empty = $("projectsEmpty");
    grid.innerHTML = "";
    $("projCount").textContent = String((projects || []).length);
    updateMenuCounts();
    if (!projects || !projects.length) {
      empty.classList.remove("hidden");
      return;
    }
    empty.classList.add("hidden");
    projects.forEach((p) => {
      const isImg = p.mode === "image";
      const card = document.createElement("div");
      card.className = "project-card" + (isImg ? " p-image" : " p-video");

      const thumb = document.createElement("div");
      thumb.className = "project-thumb";
      const img = document.createElement("img");
      img.loading = "lazy";
      img.alt = p.title || "Thumbnail";
      img.src = p.thumb_url || p.cover_url || "";
      const dur = document.createElement("span");
      dur.className = "project-dur";
      dur.textContent = isImg && p.slide_count ? p.slide_count + " slide • " + (p.duration_label || "") : (p.duration_label || "");
      const badge = document.createElement("span");
      badge.className = "project-badge" + (p.demo ? "" : " ai") + (isImg ? " img" : "");
      badge.textContent = (isImg ? "GAMBAR" : "VIDEO") + " • " + (p.demo ? "DEMO" : "AI");
      thumb.appendChild(img);
      thumb.appendChild(dur);
      thumb.appendChild(badge);
      thumb.style.cursor = "pointer";
      thumb.addEventListener("click", () => openProject(p));

      const body = document.createElement("div");
      body.className = "project-body";
      const title = document.createElement("div");
      title.className = "project-title";
      title.textContent = p.title || (isImg ? "Konten Gambar" : "Video");
      const meta = document.createElement("div");
      meta.className = "project-meta";
      const bits = [p.aspect || "", p.voice_name || p.voice_label || "", p.animated ? (themeIsKartun(p.theme) ? "kartun beranimasi" : "beranimasi") : "", (p.cast && p.cast.length) ? p.cast.length + " suara karakter" : "", p.theme_name || "", fmtDate(p.created_at)];
      meta.textContent = bits.filter(Boolean).join(" • ");
      const actions = document.createElement("div");
      actions.className = "project-actions";

      const bView = document.createElement("button");
      bView.type = "button";
      bView.className = "btn btn-primary";
      bView.textContent = "LIHAT";
      bView.addEventListener("click", () => openProject(p));

      const aMain = document.createElement("a");
      aMain.className = "btn btn-ghost";
      if (isImg) {
        aMain.textContent = "ZIP";
        aMain.href = (p.zip_url || "#") + "?download=1";
      } else {
        aMain.textContent = "MP4";
        aMain.href = (p.video_url || "#") + "?download=1";
      }

      const aSrt = document.createElement("a");
      aSrt.className = "btn btn-ghost";
      aSrt.textContent = "SRT";
      aSrt.href = (p.srt_url || "#") + "?download=1";

      const bDel = document.createElement("button");
      bDel.type = "button";
      bDel.className = "btn btn-danger";
      bDel.textContent = "HAPUS";
      bDel.addEventListener("click", () => removeProject(p));

      actions.appendChild(bView);
      actions.appendChild(aMain);
      actions.appendChild(aSrt);
      actions.appendChild(bDel);
      body.appendChild(title);
      body.appendChild(meta);
      body.appendChild(actions);
      card.appendChild(thumb);
      card.appendChild(body);
      grid.appendChild(card);
    });
  }

  function openProject(p) {
    state.mode = p.mode === "image" ? "image" : "video";
    showWorkspace();
    showResult(p);
    $("outputPanel").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function removeProject(p) {
    if (!confirm('Hapus proyek "' + (p.title || p.id) + '" beserta semua filenya?')) return;
    try {
      const data = await api("/api/projects/" + p.id, { method: "DELETE" });
      state.projects = data.projects || [];
      renderProjects(state.projects);
      if (state.resultSlides.length && !$("resultBox").classList.contains("hidden")) {
        const stillThere = state.projects.some((x) => x.id === p.id);
        if (!stillThere) {
          $("resultBox").classList.add("hidden");
          $("outputIdle").classList.remove("hidden");
        }
      }
      toast("Proyek dihapus.", "ok");
    } catch (err) {
      handleApiError(err);
    }
  }

  // ------------------------------------------------------------ settings modal

  function openSettings() {
    const s = state.settings;
    const keyIn = $("apiKey");
    keyIn.value = "";
    keyIn.placeholder = s.has_key ? "Tersimpan: " + (s.masked_key || "••••") + " (kosongkan jika tidak diganti)" : "Tempel API key Gemini di sini";
    $("keyHint").textContent = s.has_key ? "Key tersimpan: " + (s.masked_key || "••••") : "Belum ada key tersimpan (mode demo).";
    const modelSel = $("model");
    modelSel.innerHTML = "";
    (s.models || []).forEach((m) => {
      const o = document.createElement("option");
      o.value = m;
      o.textContent = m;
      modelSel.appendChild(o);
    });
    modelSel.value = s.model || (s.models && s.models[0]) || "";
    $("tokenLimit").value = s.token_limit || 20;
    $("watermarkEnabled").value = s.watermark_enabled === false ? "0" : "1";
    $("watermarkText").value = s.watermark_text || "Sovereign Studio";
    $("watermarkPosition").value = s.watermark_position || "bottom-right";
    $("watermarkOpacity").value = s.watermark_opacity != null ? s.watermark_opacity : 0.42;
    $("aiProvider").value = s.ai_provider || "auto";
    $("ollamaModel").value = s.ollama_model || "llama3.2";
    const ollama = s.ollama || {};
    $("ollamaHint").textContent = ollama.available
      ? "Ollama aktif — model tersedia: " + (ollama.models || []).slice(0, 5).join(", ")
      : "Ollama belum aktif. Jalankan Ollama gratis; aplikasi tetap bisa memakai demo bawaan.";
    updateSettingsTokenInfo();
    loadProductionInfo();
    $("settingsModal").classList.remove("hidden");
    setTimeout(() => keyIn.focus(), 30);
  }

  function closeSettings() {
    $("settingsModal").classList.add("hidden");
  }

  async function loadProductionInfo() {
    try {
      const [systemData, planData] = await Promise.all([
        api("/api/system"),
        api("/api/export-plan?duration=" + (state.minutes * 60) + "&width=1920&height=1080&fps=24"),
      ]);
      const s = systemData.system || {};
      const ram = s.memory_bytes ? (s.memory_bytes / 1024 / 1024 / 1024).toFixed(1) + " GB" : "tidak terdeteksi";
      const disk = s.disk_free_bytes ? (s.disk_free_bytes / 1024 / 1024 / 1024).toFixed(1) + " GB" : "tidak terdeteksi";
      $("systemInfo").textContent =
        "CPU " + (s.cpu_count || "?") + " core • RAM " + ram +
        " • GPU " + (s.gpu_detected ? (s.gpu_name || "terdeteksi") : "tidak terdeteksi") +
        " • Disk " + disk +
        " • Blender " + (s.blender ? "tersedia" : "belum terpasang") +
        " • FFmpeg " + (s.ffmpeg ? "tersedia" : "belum terpasang");
      const p = planData.plan || {};
      $("exportInfo").textContent =
        "Durasi " + state.minutes + " menit • 1920×1080 • 24 FPS • HEVC target " +
        (p.video_kbps || 0) + " kbps video + " + (p.audio_kbps || 128) + " kbps audio • batas 300 MB";
    } catch (err) {
      $("systemInfo").textContent = "Informasi perangkat belum tersedia.";
      $("exportInfo").textContent = "Perkiraan bitrate belum tersedia.";
    }
  }

  async function generateThemeAssets() {
    const button = $("btnThemeAssets");
    if (!button) return;
    button.disabled = true;
    button.textContent = "▦ MEMBUAT GAMBAR…";
    try {
      const data = await api("/api/theme-assets", { method: "POST", body: {} });
      renderThemes();
      toast(data.count + " gambar gaya visual berhasil dibuat.", "ok");
    } catch (err) {
      handleApiError(err);
    } finally {
      button.disabled = false;
      button.textContent = "▦ BUAT GAMBAR 32 GAYA";
    }
  }

  async function saveSettings(clearKey) {
    const payload = { gemini_model: $("model").value };
    const lim = parseInt($("tokenLimit").value, 10);
    if (isFinite(lim)) payload.token_limit = lim;
    payload.watermark_enabled = $("watermarkEnabled").value === "1";
    payload.watermark_text = $("watermarkText").value.trim() || "Sovereign Studio";
    payload.watermark_position = $("watermarkPosition").value;
    payload.ai_provider = $("aiProvider").value;
    payload.ollama_model = $("ollamaModel").value.trim() || "llama3.2";
    const opacity = parseFloat($("watermarkOpacity").value);
    payload.watermark_opacity = isFinite(opacity) ? opacity : 0.42;
    if (clearKey) {
      payload.clear_key = true;
      payload.gemini_api_key = "";
    } else {
      const k = $("apiKey").value.trim();
      if (k) payload.gemini_api_key = k;
    }
    try {
      const data = await api("/api/config", { method: "PUT", body: payload });
      state.settings = Object.assign({}, state.settings, data.settings || {});
      if (data.tokens) updateTokens(data.tokens);
      updateChip();
      updateSettingsTokenInfo();
      checkStaleUI();
      closeSettings();
      toast(clearKey ? "API key dihapus. Aplikasi kembali ke mode demo." : "Pengaturan disimpan.", "ok");
    } catch (err) {
      handleApiError(err);
    }
  }

  // ------------------------------------------------------------ events

  function bindEvents() {
    $("authForm").addEventListener("submit", submitAuth);
    $("authModeSwitch").addEventListener("click", toggleAuthMode);
    $("btnLogout").addEventListener("click", logout);

    // main menu
    $("modeVideo").addEventListener("click", () => openMode("video"));
    $("modeImage").addEventListener("click", () => openMode("image"));
    $("btnBackMenu").addEventListener("click", showMenu);
    $("menuHistoryBtn").addEventListener("click", () => {
      showWorkspace();
      const p = $("projectsPanel");
      if (p) p.scrollIntoView({ behavior: "smooth", block: "start" });
    });

    // image result gallery
    $("resultImgPrev").addEventListener("click", () => setResultSlide(state.resultSlideIdx - 1));
    $("resultImgNext").addEventListener("click", () => setResultSlide(state.resultSlideIdx + 1));

    $("btnIdeas").addEventListener("click", makeIdeas);
    $("topic").addEventListener("input", () => {
      const hasIdeas = state.ideas.length > 0;
      if (hasIdeas && state.ideasTopic && $("topic").value.trim() !== state.ideasTopic) {
        $("ideasHint").textContent = "Tema berubah. Klik BUAT 3 PILIHAN IDE lagi untuk ide baru, atau lanjut memakai ide yang sudah dipilih.";
        $("ideasHint").className = "hint warn";
      } else if (hasIdeas) {
        updateChip();
        $("ideasHint").className = "hint";
      }
      checkStaleUI();
    });
    $("language").addEventListener("change", () => {
      state.language = $("language").value;
      updateEstimate();
      updatePreviewMeta();
      schedulePreview(150);
      checkStaleUI();
    });

    // idea cards own
    $("ownCard").addEventListener("click", (e) => {
      if (e.target && e.target.id === "ownIdea") return;
      state.selectedIdea = { type: "own" };
      $("ownRadio").checked = true;
      updateSelectedIdeaUI();
      $("ownIdea").focus();
    });
    $("ownIdea").addEventListener("focus", () => {
      if (!state.selectedIdea || state.selectedIdea.type !== "own") {
        state.selectedIdea = { type: "own" };
        $("ownRadio").checked = true;
        updateSelectedIdeaUI();
      }
    });
    $("ownIdea").addEventListener("input", () => {
      state.selectedIdea = { type: "own" };
      $("ownRadio").checked = true;
      updateSelectedIdeaUI();
    });
    $("btnContinue").addEventListener("click", continueToSettings);

    // advanced settings
    $("minutes").addEventListener("change", () => { state.minutes = parseInt($("minutes").value, 10) || 3; updateEstimate(); checkStaleUI(); });
    $("tone").addEventListener("change", () => { state.tone = $("tone").value; checkStaleUI(); });
    $("aspect").addEventListener("change", () => { state.aspect = $("aspect").value; updatePreviewMeta(); schedulePreview(120); });
    $("speed").addEventListener("change", () => { state.speed = $("speed").value; updateEstimate(); updateDraftStats(); updatePreviewMeta(); checkStaleUI(); });
    $("gap").addEventListener("change", () => {
      state.gap = parseFloat($("gap").value);
      if (!isFinite(state.gap)) state.gap = 0.5;
      updateEstimate();
      updateDraftStats();
      checkStaleUI();
    });
    $("sceneWords").addEventListener("change", () => {
      state.sceneWords = parseInt($("sceneWords").value, 10) || 42;
      updateEstimate();
      updateDraftStats();
      schedulePreview(150);
      checkStaleUI();
    });
    $("charVoices").addEventListener("change", () => {
      state.charVoices = $("charVoices").value === "1";
      state.charTouched = true;
      updateCastInfo();
      updateEstimate();
      updatePreviewMeta();
      checkStaleUI();
      schedulePreview(150);
    });

    $("btnDraft").addEventListener("click", makeDraft);
    $("btnRegenerate").addEventListener("click", makeDraft);

    // step 3
    $("btnChangeIdea").addEventListener("click", () => {
      $("step1").scrollIntoView({ behavior: "smooth", block: "start" });
      toast("Pilih ide lain di Langkah 1, lalu klik LANJUT untuk menyesuaikan.", "warn");
    });
    $("previewTabSlide").addEventListener("click", () => { state.previewTab = "slide"; showPreviewTab(); });
    $("previewTabCover").addEventListener("click", () => { state.previewTab = "cover"; showPreviewTab(); });
    $("videoTitle").addEventListener("input", () => schedulePreview(750));
    $("btnGenerate").addEventListener("click", startGenerate);
    $("btnCancel").addEventListener("click", cancelJob);
    $("btnNew").addEventListener("click", () => {
      $("outputIdle").classList.remove("hidden");
      $("stageBox").classList.add("hidden");
      $("resultBox").classList.add("hidden");
      $("step1").scrollIntoView({ behavior: "smooth", block: "start" });
      $("topic").focus();
    });

    // settings
    $("btnSettings").addEventListener("click", openSettings);
    $("btnCloseSettings").addEventListener("click", closeSettings);
    $("btnSaveSettings").addEventListener("click", () => saveSettings(false));
    $("btnThemeAssets").addEventListener("click", generateThemeAssets);
    $("btnClearKey").addEventListener("click", () => {
      if (!state.settings.has_key) {
        toast("Tidak ada API key tersimpan.", "warn");
        return;
      }
      if (confirm("Hapus API key Gemini tersimpan? Aplikasi akan kembali ke mode demo.")) saveSettings(true);
    });
    $("settingsModal").addEventListener("click", (e) => {
      if (e.target && e.target.id === "settingsModal") closeSettings();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !$("settingsModal").classList.contains("hidden")) closeSettings();
    });
  }

  function runIntro() {
    const ov = $("introOverlay");
    if (!ov) return;
    const music = $("introMusic");
    const voice = $("introAudio");
    const hint = $("introHint");
    const skip = $("introSkip");
    let done = false;
    let needGesture = false;
    let musicEnded = false;
    let voiceEnded = false;
    let musicFailed = false;
    const timers = [];
    const later = (fn, ms) => { timers.push(setTimeout(fn, ms)); };

    document.body.classList.add("intro-open");

    function stopAll() {
      [music, voice].forEach((a) => {
        if (!a) return;
        try { a.pause(); } catch (e) { /* ignore */ }
      });
    }

    function dismiss() {
      if (done) return;
      done = true;
      timers.forEach(clearTimeout);
      stopAll();
      document.body.classList.remove("intro-open");
      ov.classList.add("intro-hide");
      setTimeout(() => { if (ov.parentNode) ov.parentNode.removeChild(ov); }, 700);
    }

    function playAll() {
      if (done) return;
      musicEnded = false;
      voiceEnded = false;
      const attempts = [];
      if (music && !musicFailed) {
        try { music.currentTime = 0; } catch (e) { /* ignore */ }
        music.volume = 0.62;
        attempts.push(music.play());
      }
      if (voice) {
        try { voice.currentTime = 0; } catch (e) { /* ignore */ }
        voice.volume = 0.95;
        attempts.push(voice.play());
      }
      let blocked = false;
      attempts.forEach((p) => {
        if (p && typeof p.catch === "function") {
          p.catch(() => { blocked = true; });
        }
      });
      if (attempts.length) {
        // give the browser a tick to reject the play() promises
        Promise.all(attempts.map((p) => Promise.resolve(p).catch(() => null))).then(() => {
          if (done) return;
          if (blocked && !musicFailed) {
            needGesture = true;
            hint.textContent = "KLIK / TEKAN TOMBOL APA SAJA UNTUK MENYALAKAN SUARA";
            hint.classList.add("pulse");
          }
        });
      }
    }

    function unlockAudio() {
      needGesture = false;
      hint.textContent = "INTI SOVEREIGN ONLINE";
      hint.classList.remove("pulse");
      playAll();
    }

    if (music) {
      music.addEventListener("ended", () => { musicEnded = true; later(dismiss, 900); });
      music.addEventListener("error", () => {
        musicFailed = true;
        if (voiceEnded) later(dismiss, 700);
        else later(dismiss, 3600);
      });
    }
    if (voice) {
      voice.addEventListener("ended", () => {
        voiceEnded = true;
        if (!musicFailed) return;
        later(dismiss, 800);
      });
      voice.addEventListener("error", () => { /* music still drives the intro */ });
    }

    playAll();
    later(playAll, 600);
    later(() => { if (needGesture) dismiss(); }, 9000);
    later(() => {
      // audio may start late on slow machines; if music is still playing, give it a grace period
      if (music && !music.paused && !music.ended && music.currentTime > 0) later(dismiss, 5000);
      else dismiss();
    }, 14000);

    skip.addEventListener("click", (e) => { e.stopPropagation(); dismiss(); });
    ov.addEventListener("pointerdown", (e) => {
      if (e.target === skip) return;
      if (needGesture) { unlockAudio(); return; }
      dismiss();
    });
    document.addEventListener("keydown", (e) => {
      if (done) return;
      if (e.key === "Escape") { dismiss(); return; }
      if (needGesture) { unlockAudio(); return; }
      if (e.key === "Enter" || e.key === " ") dismiss();
    }, true);
  }

  function showAuthModal() {
    $("authModal").classList.remove("hidden");
    $("authEmail").focus();
  }

  function toggleAuthMode() {
    state.auth.registering = !state.auth.registering;
    $("authTitle").textContent = state.auth.registering ? "BUAT AKUN SOVEREIGN STUDIO" : "MASUK KE SOVEREIGN STUDIO";
    $("authSubmit").textContent = state.auth.registering ? "BUAT AKUN" : "MASUK";
    $("authModeSwitch").textContent = state.auth.registering ? "SUDAH PUNYA AKUN?" : "BUAT AKUN";
    $("authPassword").setAttribute("autocomplete", state.auth.registering ? "new-password" : "current-password");
    $("authError").classList.add("hidden");
  }

  async function submitAuth(event) {
    event.preventDefault();
    const button = $("authSubmit");
    button.disabled = true;
    $("authError").classList.add("hidden");
    try {
      const endpoint = state.auth.registering ? "/api/auth/register" : "/api/auth/login";
      const data = await api(endpoint, {
        method: "POST",
        body: { email: $("authEmail").value.trim(), password: $("authPassword").value },
      });
      state.auth.user = data.user;
      state.auth.csrf = data.csrf || "";
      $("authPassword").value = "";
      $("authModal").classList.add("hidden");
      $("authUser").textContent = data.user.email;
      $("authUser").classList.remove("hidden");
      $("btnLogout").classList.remove("hidden");
      await loadStudio();
    } catch (err) {
      $("authError").textContent = err.message || "Tidak dapat masuk.";
      $("authError").classList.remove("hidden");
    } finally {
      button.disabled = false;
    }
  }

  async function logout() {
    try {
      await api("/api/auth/logout", { method: "POST", body: {} });
      window.location.reload();
    } catch (err) {
      handleApiError(err);
    }
  }

  async function loadStudio() {
    if (state.tokenTicker) clearInterval(state.tokenTicker);
    try {
      const data = await api("/api/bootstrap");
      applyBootstrap(data);
      loadProductionInfo();
    } catch (err) {
      toast("Gagal memuat aplikasi: " + err.message, "err");
    }
    state.tokenTicker = setInterval(updateTokenCountdown, 10000);
  }

  async function init() {
    runIntro();
    bindEvents();
    try {
      const authData = await api("/api/auth/me");
      state.auth.enabled = !!authData.enabled;
      state.auth.user = authData.user || null;
      state.auth.csrf = authData.csrf || "";
      if (state.auth.enabled && !state.auth.user) {
        showAuthModal();
        return;
      }
      if (state.auth.user) {
        $("authUser").textContent = state.auth.user.email;
        $("authUser").classList.remove("hidden");
        $("btnLogout").classList.remove("hidden");
      }
      await loadStudio();
    } catch (err) {
      toast("Gagal memuat aplikasi: " + err.message, "err");
    }
  }

  init();
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/static/sw.js").catch(() => {});
    });
  }
})();
