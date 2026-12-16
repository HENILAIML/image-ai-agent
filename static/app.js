(function () {
  "use strict";

  const state = {
    token: localStorage.getItem("auth_token") || "",
    username: "",
    role: "user",
    loggedIn: false,
    authMode: "login",
    route: "create",
    serverReady: false,
    canRunFlux: true,
    preflightError: "",
    statusTimer: null,
    jobPollTimer: null,
    jobs: [],
    completedJobIds: new Set(),
    mediaType: "photo",      // "photo" | "video" (defaults to photo)
    galleryFilter: "all",    // "all" | "photo" | "video"
    theme: localStorage.getItem("studio_theme") === "white" ? "white" : "black",
    history: [],
    prompts: [],
    referenceFile: null,
    referencePreviewUrl: "",
    analyzedPrompt: "",
    analyzeSeq: 0,
    analyzerFiles: [],       // [{ file, previewUrl }]
    analyzerSubmitting: false,
    ragSelectedFile: null,
    sidebarCollapsed: false,
    modalItem: null,
    modalDeleteConfirm: false
  };

  const els = {
    authScreen: document.getElementById("auth-screen"),
    authSubtitle: document.getElementById("auth-subtitle"),
    authForm: document.getElementById("auth-form"),
    authUsername: document.getElementById("auth-username"),
    authPassword: document.getElementById("auth-password"),
    togglePasswordBtn: document.getElementById("toggle-password-btn"),
    authError: document.getElementById("auth-error"),
    authSubmit: document.getElementById("auth-submit"),
    authSwitchHint: document.getElementById("auth-switch-hint"),
    authToggle: document.getElementById("auth-toggle"),

    workspaceShell: document.getElementById("workspace-shell"),
    sidebar: document.getElementById("sidebar"),
    sidebarBackdrop: document.getElementById("sidebar-backdrop"),
    sidebarOpen: document.getElementById("sidebar-open"),
    sidebarClose: document.getElementById("sidebar-close"),
    sidebarToggleBtn: document.getElementById("sidebar-toggle-btn"),

    navCreate: document.getElementById("nav-create"),
    navAnalyzer: document.getElementById("nav-analyzer"),
    navGallery: document.getElementById("nav-gallery"),
    navHelp: document.getElementById("nav-help"),
    navAdmin: document.getElementById("nav-admin"),
    galleryBadge: document.getElementById("gallery-badge"),

    promptsCount: document.getElementById("prompts-count"),
    promptsList: document.getElementById("prompts-list"),
    promptsEmpty: document.getElementById("prompts-empty"),

    userAvatar: document.getElementById("user-avatar"),
    userName: document.getElementById("user-name"),
    userRole: document.getElementById("user-role"),
    logoutBtn: document.getElementById("logout-btn"),

    pageHeading: document.getElementById("page-heading"),
    themeToggleBtn: document.getElementById("theme-toggle-btn"),
    authThemeBtn: document.getElementById("auth-theme-btn"),

    pageCreate: document.getElementById("page-create"),
    pageAnalyzer: document.getElementById("page-analyzer"),
    pageGallery: document.getElementById("page-gallery"),
    pageHelp: document.getElementById("page-help"),
    pageAdmin: document.getElementById("page-admin"),

    analyzerFeed: document.getElementById("analyzer-feed"),
    analyzerEmpty: document.getElementById("analyzer-empty"),
    analyzerStatusBar: document.getElementById("analyzer-status-bar"),
    analyzerStatusText: document.getElementById("analyzer-status-text"),
    analyzerLoadBtn: document.getElementById("analyzer-load-btn"),
    analyzerError: document.getElementById("analyzer-error"),
    analyzerForm: document.getElementById("analyzer-form"),
    analyzerPreviewRow: document.getElementById("analyzer-preview-row"),
    analyzerThumbList: document.getElementById("analyzer-thumb-list"),
    analyzerClearBtn: document.getElementById("analyzer-clear-btn"),
    analyzerFileInput: document.getElementById("analyzer-file-input"),
    analyzerAttachBtn: document.getElementById("analyzer-attach-btn"),
    analyzerNoteInput: document.getElementById("analyzer-note-input"),
    analyzerSendBtn: document.getElementById("analyzer-send-btn"),

    preflightWrap: document.getElementById("preflight-wrap"),
    preflightBanner: document.getElementById("preflight-banner"),
    createFeed: document.getElementById("create-feed"),
    emptyStage: document.getElementById("empty-stage"),
    starterPrompts: document.getElementById("starter-prompts"),

    queueStrip: document.getElementById("queue-strip"),
    queueTitle: document.getElementById("queue-title"),
    queueList: document.getElementById("queue-list"),
    generateError: document.getElementById("generate-error"),
    generateForm: document.getElementById("generate-form"),
    refPreviewRow: document.getElementById("ref-preview-row"),
    refThumb: document.getElementById("ref-thumb"),
    refName: document.getElementById("ref-name"),
    refHint: document.getElementById("ref-hint"),
    refCopyPromptBtn: document.getElementById("ref-copy-prompt-btn"),
    refUsePromptBtn: document.getElementById("ref-use-prompt-btn"),
    refClearBtn: document.getElementById("ref-clear-btn"),
    refFileInput: document.getElementById("ref-file-input"),
    attachBtn: document.getElementById("attach-btn"),
    mediaToggle: document.getElementById("media-toggle"),
    mediaPhotoBtn: document.getElementById("media-photo-btn"),
    mediaVideoBtn: document.getElementById("media-video-btn"),
    promptInput: document.getElementById("prompt-input"),
    clearPromptBtn: document.getElementById("clear-prompt-btn"),
    generateBtn: document.getElementById("generate-btn"),

    gallerySearch: document.getElementById("gallery-search"),
    galleryFilters: document.querySelectorAll(".filter-pill"),
    galleryCount: document.getElementById("gallery-count"),
    galleryError: document.getElementById("gallery-error"),
    galleryEmpty: document.getElementById("gallery-empty"),
    galleryGrid: document.getElementById("gallery-grid"),

    helpMessages: document.getElementById("help-messages"),
    helpStatusBar: document.getElementById("help-status-bar"),
    helpStatusText: document.getElementById("help-status-text"),
    helpLoadBtn: document.getElementById("help-load-btn"),
    helpQuickBtns: document.getElementById("help-quick-btns"),
    helpForm: document.getElementById("help-form"),
    helpInput: document.getElementById("help-input"),
    helpSendBtn: document.getElementById("help-send-btn"),

    adminDocCount: document.getElementById("admin-doc-count"),
    adminChunkCount: document.getElementById("admin-chunk-count"),
    adminRagForm: document.getElementById("admin-rag-form"),
    ragDropzone: document.getElementById("rag-dropzone"),
    ragDocFile: document.getElementById("rag-doc-file"),
    ragFilePill: document.getElementById("rag-file-pill"),
    ragFileName: document.getElementById("rag-file-name"),
    ragFileClear: document.getElementById("rag-file-clear"),
    ragBrowseBtn: document.getElementById("rag-browse-btn"),
    adminRagStatus: document.getElementById("admin-rag-status"),
    adminRagSubmit: document.getElementById("admin-rag-submit"),
    adminDocsEmpty: document.getElementById("admin-docs-empty"),
    adminDocsList: document.getElementById("admin-docs-list"),

    imageModal: document.getElementById("image-modal"),
    modalTitle: document.getElementById("modal-title"),
    modalPrompt: document.getElementById("modal-prompt"),
    modalCopyBtn: document.getElementById("modal-copy-btn"),
    modalImage: document.getElementById("modal-image"),
    modalVideo: document.getElementById("modal-video"),
    modalNoMedia: document.getElementById("modal-no-media"),
    modalClose: document.getElementById("modal-close"),
    modalRefBtn: document.getElementById("modal-ref-btn"),
    modalReuseBtn: document.getElementById("modal-reuse-btn"),
    modalDownloadBtn: document.getElementById("modal-download-btn"),
    modalDeleteBtn: document.getElementById("modal-delete-btn")
  };

  function authHeaders(extra) {
    const headers = Object.assign({}, extra || {});
    if (state.token) {
      headers["Authorization"] = "Bearer " + state.token;
    }
    return headers;
  }

  function showNotice(el, message) {
    if (!el) return;
    if (!message) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.textContent = message;
    el.hidden = false;
  }

  function closeMobileSidebar() {
    els.sidebar.classList.remove("open");
    els.sidebarBackdrop.hidden = true;
  }

  function openMobileSidebar() {
    els.sidebar.classList.add("open");
    els.sidebarBackdrop.hidden = false;
  }

  function isVideoItem(item) {
    return item.media_type === "video" || String(item.file || "").toLowerCase().endsWith(".webm");
  }

  function clearSession() {
    state.token = "";
    state.username = "";
    state.role = "user";
    state.loggedIn = false;
    state.history = [];
    state.prompts = [];
    state.jobs = [];
    state.completedJobIds.clear();
    state.serverReady = false;
    clearReferenceImage();
    setMediaType("photo");
    localStorage.removeItem("auth_token");
    stopStatusPolling();
    stopJobPolling();
    closeModal();
    renderAuthView();
  }

  function setMediaType(type) {
    state.mediaType = type === "video" ? "video" : "photo";
    els.mediaPhotoBtn.classList.toggle("active", state.mediaType === "photo");
    els.mediaVideoBtn.classList.toggle("active", state.mediaType === "video");
    els.mediaPhotoBtn.setAttribute("aria-pressed", String(state.mediaType === "photo"));
    els.mediaVideoBtn.setAttribute("aria-pressed", String(state.mediaType === "video"));
    els.mediaToggle.classList.remove("attention");
    els.promptInput.placeholder = state.mediaType === "video"
      ? "Describe the video you want to create..."
      : "Describe the photo you want to create...";
    updateGenerateAvailability();
  }

  async function downloadMediaFile(filename, triggerEl) {
    if (!filename) return;
    const prevText = triggerEl ? triggerEl.textContent : "";
    if (triggerEl) {
      triggerEl.textContent = "Downloading...";
      triggerEl.setAttribute("aria-disabled", "true");
    }
    try {
      const url = "/outputs/" + encodeURIComponent(filename) + "?download=1";
      const res = await fetch(url, {
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (!res.ok) {
        const errData = await res.json().catch(function () { return {}; });
        const msg = errData.error || "Could not download file.";
        showNotice(state.route === "gallery" ? els.galleryError : els.generateError, msg);
        return;
      }
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = filename;
      a.style.display = "none";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      window.setTimeout(function () {
        URL.revokeObjectURL(objUrl);
      }, 1500);
    } catch (_err) {
      showNotice(state.route === "gallery" ? els.galleryError : els.generateError, "Network error while downloading file.");
    } finally {
      if (triggerEl) {
        triggerEl.textContent = prevText || "Download";
        triggerEl.removeAttribute("aria-disabled");
      }
    }
  }

  function copyPromptText(text, btn, defaultLabel) {
    const clean = (text || "").trim();
    if (!clean) return;

    function markCopied() {
      if (!btn) return;
      const prev = defaultLabel || btn.dataset.defaultLabel || btn.textContent;
      btn.dataset.defaultLabel = prev;
      btn.textContent = "Copied!";
      window.setTimeout(function () {
        btn.textContent = prev;
      }, 1500);
    }

    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(clean).then(markCopied).catch(function () {
        fallbackCopy(clean);
        markCopied();
      });
    } else {
      fallbackCopy(clean);
      markCopied();
    }
  }

  function fallbackCopy(text) {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try {
      document.execCommand("copy");
    } catch (_err) {
      // ignore if browser blocks programmatic copy
    }
    document.body.removeChild(area);
  }

  function pastePromptToCreate(text) {
    const clean = (text || "").trim();
    if (!clean) return;
    setRoute("create");
    els.promptInput.value = clean;
    autoResizeTextarea();
    updateGenerateAvailability();
    els.promptInput.focus();
  }

  async function analyzeReferenceImage(file, seq) {
    try {
      const fd = new FormData();
      fd.append("image", file, file.name || "reference.png");
      const res = await fetch("/api/analyze-image", {
        method: "POST",
        headers: authHeaders(),
        credentials: "same-origin",
        body: fd
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (seq !== state.analyzeSeq || state.referenceFile !== file) return;
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok || !data.image_prompt) {
        els.refHint.textContent = "Reference attached — will analyze when generating";
        return;
      }
      state.analyzedPrompt = data.image_prompt;
      if (els.refCopyPromptBtn) els.refCopyPromptBtn.hidden = false;
      if (!els.promptInput.value.trim()) {
        els.promptInput.value = data.image_prompt;
        autoResizeTextarea();
        updateGenerateAvailability();
        els.refHint.textContent = "Analyzed prompt inserted — edit or generate";
        if (els.refUsePromptBtn) els.refUsePromptBtn.hidden = true;
      } else {
        els.refHint.textContent = "Analyzed: " + data.image_prompt;
        if (els.refUsePromptBtn) els.refUsePromptBtn.hidden = false;
      }
    } catch (_err) {
      if (seq === state.analyzeSeq && state.referenceFile === file) {
        els.refHint.textContent = "Reference attached — will analyze when generating";
      }
    }
  }

  function setReferenceImage(file) {
    if (!file || !file.type || !file.type.startsWith("image/")) {
      showNotice(els.generateError, "Please select a valid image file.");
      return;
    }
    clearReferenceImage();
    state.referenceFile = file;
    state.referencePreviewUrl = URL.createObjectURL(file);
    state.analyzedPrompt = "";
    state.analyzeSeq += 1;
    const seq = state.analyzeSeq;

    els.refThumb.src = state.referencePreviewUrl;
    els.refName.textContent = file.name || "Reference photo";
    els.refHint.textContent = "Analyzing image into prompt...";
    if (els.refCopyPromptBtn) els.refCopyPromptBtn.hidden = true;
    if (els.refUsePromptBtn) els.refUsePromptBtn.hidden = true;
    els.refPreviewRow.hidden = false;
    showNotice(els.generateError, "");
    updateGenerateAvailability();
    analyzeReferenceImage(file, seq);
  }

  function clearReferenceImage() {
    if (state.referencePreviewUrl) {
      URL.revokeObjectURL(state.referencePreviewUrl);
    }
    state.referenceFile = null;
    state.referencePreviewUrl = "";
    state.analyzedPrompt = "";
    state.analyzeSeq += 1;
    els.refThumb.src = "";
    els.refFileInput.value = "";
    if (els.refCopyPromptBtn) els.refCopyPromptBtn.hidden = true;
    if (els.refUsePromptBtn) els.refUsePromptBtn.hidden = true;
    els.refPreviewRow.hidden = true;
    updateGenerateAvailability();
  }

  // ---------------- IMAGE ANALYZER PAGE ----------------
  function updateAnalyzerAvailability() {
    const count = state.analyzerFiles.length;
    els.analyzerPreviewRow.hidden = count === 0;
    els.analyzerSendBtn.disabled = state.analyzerSubmitting || count === 0;
  }

  function renderAnalyzerPreviews() {
    els.analyzerThumbList.innerHTML = "";
    state.analyzerFiles.forEach(function (entry, idx) {
      const chip = document.createElement("div");
      chip.className = "analyzer-thumb-chip";
      chip.title = entry.file.name || "Photo " + (idx + 1);

      const img = document.createElement("img");
      img.src = entry.previewUrl;
      img.alt = entry.file.name || "Selected photo";

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "analyzer-thumb-remove";
      removeBtn.setAttribute("aria-label", "Remove photo");
      removeBtn.textContent = "×";
      removeBtn.addEventListener("click", function () {
        URL.revokeObjectURL(entry.previewUrl);
        state.analyzerFiles.splice(idx, 1);
        renderAnalyzerPreviews();
        updateAnalyzerAvailability();
      });

      chip.appendChild(img);
      chip.appendChild(removeBtn);
      els.analyzerThumbList.appendChild(chip);
    });
    updateAnalyzerAvailability();
  }

  function addAnalyzerFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    let added = 0;
    files.forEach(function (file) {
      if (!file.type || !file.type.startsWith("image/")) return;
      if (state.analyzerFiles.length >= 8) return;
      state.analyzerFiles.push({
        file: file,
        previewUrl: URL.createObjectURL(file)
      });
      added += 1;
    });
    if (added === 0) {
      showNotice(els.analyzerError, "Please drop or select valid image files (max 8 photos).");
      return;
    }
    showNotice(els.analyzerError, "");
    renderAnalyzerPreviews();
  }

  function clearAnalyzerFiles(revoke) {
    if (revoke) {
      state.analyzerFiles.forEach(function (entry) {
        URL.revokeObjectURL(entry.previewUrl);
      });
    }
    state.analyzerFiles = [];
    if (els.analyzerFileInput) els.analyzerFileInput.value = "";
    renderAnalyzerPreviews();
  }

  async function pastePhotoFromClipboard() {
    showNotice(els.analyzerError, "");
    if (!navigator.clipboard || !navigator.clipboard.read) {
      showNotice(els.analyzerError, "Press Ctrl+V to paste an image from your clipboard, or click + to upload photos.");
      if (els.analyzerNoteInput) els.analyzerNoteInput.focus();
      return;
    }
    try {
      const items = await navigator.clipboard.read();
      const pastedFiles = [];
      for (let i = 0; i < items.length; i += 1) {
        const imgType = items[i].types.find(function (t) { return t.startsWith("image/"); });
        if (imgType) {
          const blob = await items[i].getType(imgType);
          const ext = imgType.split("/")[1] || "png";
          pastedFiles.push(new File([blob], "pasted_" + Date.now() + "." + ext, { type: imgType }));
        }
      }
      if (!pastedFiles.length) {
        showNotice(els.analyzerError, "No image found in clipboard. Copy an image first or select files with +.");
        return;
      }
      addAnalyzerFiles(pastedFiles);
    } catch (_err) {
      showNotice(els.analyzerError, "Press Ctrl+V to paste an image from your clipboard, or click + to upload photos.");
      if (els.analyzerNoteInput) els.analyzerNoteInput.focus();
    }
  }

  function renderAnalyzerStatus(data) {
    if (!els.analyzerStatusBar || !els.analyzerStatusText) return;
    els.analyzerStatusBar.classList.remove("ready", "loading", "error");
    const status = (data && data.status) || "idle";
    const modelName = (data && data.model) || "BLIP";

    if (status === "ready") {
      els.analyzerStatusBar.classList.add("ready");
      els.analyzerStatusText.textContent = "Vision model ready (" + modelName + ")";
      if (els.analyzerLoadBtn) els.analyzerLoadBtn.hidden = true;
    } else if (status === "loading") {
      els.analyzerStatusBar.classList.add("loading");
      els.analyzerStatusText.textContent = "Loading vision model (" + modelName + ")...";
      if (els.analyzerLoadBtn) {
        els.analyzerLoadBtn.hidden = false;
        els.analyzerLoadBtn.disabled = true;
      }
    } else if (status === "error") {
      els.analyzerStatusBar.classList.add("error");
      els.analyzerStatusText.textContent = "Vision model failed to load — using pixel analysis" + (data.error ? " (" + data.error + ")" : "");
      if (els.analyzerLoadBtn) {
        els.analyzerLoadBtn.hidden = false;
        els.analyzerLoadBtn.disabled = false;
        els.analyzerLoadBtn.textContent = "Retry Load";
      }
    } else if (status === "mock") {
      els.analyzerStatusBar.classList.add("ready");
      els.analyzerStatusText.textContent = "Preview pixel analyzer active (mock mode)";
      if (els.analyzerLoadBtn) els.analyzerLoadBtn.hidden = true;
    } else if (status === "disabled") {
      els.analyzerStatusText.textContent = "Pixel analyzer active (vision model disabled)";
      if (els.analyzerLoadBtn) els.analyzerLoadBtn.hidden = true;
    } else {
      els.analyzerStatusText.textContent = "Vision model not loaded yet (" + modelName + ") — loads on analyze or click Load";
      if (els.analyzerLoadBtn) {
        els.analyzerLoadBtn.hidden = false;
        els.analyzerLoadBtn.disabled = false;
        els.analyzerLoadBtn.textContent = "Load Vision Model";
      }
    }
  }

  async function checkAnalyzerStatus() {
    if (!state.loggedIn) return;
    try {
      const res = await fetch("/api/analyzer/status", {
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (!res.ok) return;
      const data = await res.json().catch(function () { return {}; });
      renderAnalyzerStatus(data);
      if (data.status === "loading" && state.loggedIn) {
        window.setTimeout(checkAnalyzerStatus, 2000);
      }
    } catch (_err) {
      // Ignore transient status error
    }
  }

  async function loadAnalyzerModel() {
    if (!els.analyzerLoadBtn) return;
    renderAnalyzerStatus({ status: "loading", model: "vision captioner" });
    showNotice(els.analyzerError, "");
    try {
      const res = await fetch("/api/analyzer/load", {
        method: "POST",
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json().catch(function () { return {}; });
      renderAnalyzerStatus(data);
      if (!res.ok && data.error) {
        showNotice(els.analyzerError, "Could not load vision model: " + data.error);
      }
    } catch (_err) {
      showNotice(els.analyzerError, "Network error while loading vision model.");
      checkAnalyzerStatus();
    }
  }

  function buildPromptBar(initialText, rows) {
    const bar = document.createElement("div");
    bar.className = "analyzer-prompt-bar";

    const promptBox = document.createElement("textarea");
    promptBox.className = "analyzer-prompt-text";
    promptBox.rows = rows || 2;
    promptBox.value = initialText || "";

    const useBtn = document.createElement("button");
    useBtn.type = "button";
    useBtn.className = "btn btn-outline btn-sm analyzer-copy-btn";
    useBtn.textContent = "Use in Photo";
    useBtn.addEventListener("click", function () {
      setMediaType("photo");
      pastePromptToCreate(promptBox.value);
    });

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn btn-primary btn-sm analyzer-copy-btn";
    copyBtn.textContent = "Copy";
    copyBtn.addEventListener("click", function () {
      copyPromptText(promptBox.value, copyBtn, "Copy");
    });

    bar.appendChild(promptBox);
    bar.appendChild(useBtn);
    bar.appendChild(copyBtn);
    return bar;
  }

  function appendAnalyzerCard(stagedEntries, data, note) {
    if (els.analyzerEmpty) {
      els.analyzerEmpty.hidden = true;
    }
    const card = document.createElement("article");
    card.className = "analyzer-card";

    const header = document.createElement("div");
    header.className = "analyzer-card-header";
    const title = document.createElement("span");
    title.className = "analyzer-card-title";
    const results = data.results || [];
    title.textContent = results.length === 1
      ? "Analyzed Photo Prompt"
      : "Analyzed " + results.length + " Photos";
    header.appendChild(title);
    const modeLabel = document.createElement("span");
    modeLabel.className = "muted";
    modeLabel.textContent = data.caption_loaded
      ? "Vision model"
      : (data.model_error ? "Pixel fallback (model load failed)" : "Pixel analysis");
    header.appendChild(modeLabel);
    if (note) {
      const noteBadge = document.createElement("span");
      noteBadge.className = "muted";
      noteBadge.textContent = "Note: " + note;
      header.appendChild(noteBadge);
    }
    card.appendChild(header);

    const list = document.createElement("div");
    list.className = "analyzer-item-list";

    results.forEach(function (resItem, idx) {
      const row = document.createElement("div");
      row.className = "analyzer-item";

      const media = document.createElement("div");
      media.className = "analyzer-item-media";

      const img = document.createElement("img");
      img.className = "analyzer-item-thumb";
      img.alt = resItem.filename || "Analyzed photo";
      if (stagedEntries[idx]) {
        img.src = stagedEntries[idx].previewUrl;
      }

      const nameEl = document.createElement("div");
      nameEl.className = "analyzer-item-name";
      nameEl.textContent = resItem.filename || ("Photo " + (idx + 1));

      media.appendChild(img);
      media.appendChild(nameEl);

      const promptBar = buildPromptBar(resItem.image_prompt || resItem.organized_prompt || "", 2);

      row.appendChild(media);
      row.appendChild(promptBar);
      list.appendChild(row);
    });
    card.appendChild(list);

    if (results.length > 1 || (note && data.combined_prompt)) {
      const combinedBox = document.createElement("div");
      combinedBox.className = "analyzer-combined-box";

      const label = document.createElement("strong");
      label.textContent = results.length > 1 ? "Combined Prompt (All Photos)" : "Final Prompt (With Note)";

      combinedBox.appendChild(label);
      combinedBox.appendChild(buildPromptBar(data.combined_prompt || "", 2));
      card.appendChild(combinedBox);
    }

    els.analyzerFeed.appendChild(card);
    els.analyzerFeed.scrollTop = els.analyzerFeed.scrollHeight;
  }

  async function submitAnalyzer(e) {
    e.preventDefault();
    if (state.analyzerSubmitting) return;
    if (!state.analyzerFiles.length) {
      showNotice(els.analyzerError, "Attach, drop, or paste at least one photo first.");
      return;
    }

    showNotice(els.analyzerError, "");
    state.analyzerSubmitting = true;
    updateAnalyzerAvailability();

    const stagedSnapshot = state.analyzerFiles.slice();
    const note = (els.analyzerNoteInput.value || "").trim();

    try {
      const fd = new FormData();
      stagedSnapshot.forEach(function (entry) {
        fd.append("images", entry.file, entry.file.name || "photo.png");
      });
      if (note) {
        fd.append("note", note);
      }

      const res = await fetch("/api/analyze-images", {
        method: "POST",
        headers: authHeaders(),
        credentials: "same-origin",
        body: fd
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        showNotice(els.analyzerError, data.error || "Could not analyze photos.");
        return;
      }

      appendAnalyzerCard(stagedSnapshot, data, note);
      checkAnalyzerStatus();
      // Keep previewUrls alive on the rendered cards; just reset staged input list.
      clearAnalyzerFiles(false);
      els.analyzerNoteInput.value = "";
    } catch (_err) {
      showNotice(els.analyzerError, "Network error while analyzing photos.");
    } finally {
      state.analyzerSubmitting = false;
      updateAnalyzerAvailability();
    }
  }

  // ---------------- AUTH & PASSWORD EYE ----------------
  function togglePasswordVisibility() {
    const isHidden = els.authPassword.type === "password";
    els.authPassword.type = isHidden ? "text" : "password";
    els.togglePasswordBtn.setAttribute("aria-pressed", String(isHidden));
    els.togglePasswordBtn.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
    els.togglePasswordBtn.title = isHidden ? "Hide password" : "Show password";
    const openIcon = els.togglePasswordBtn.querySelector(".eye-open");
    const closedIcon = els.togglePasswordBtn.querySelector(".eye-closed");
    if (openIcon && closedIcon) {
      openIcon.hidden = isHidden;
      closedIcon.hidden = !isHidden;
    }
  }

  function renderAuthMode() {
    const isLogin = state.authMode === "login";
    els.authSubtitle.textContent = isLogin
      ? "Sign in to HK DigiVerse AI Studio"
      : "Create an account to save prompts and media";
    els.authSubmit.textContent = isLogin ? "Log in" : "Create account";
    els.authSwitchHint.textContent = isLogin ? "New here?" : "Already have an account?";
    els.authToggle.textContent = isLogin ? "Create account" : "Sign in";
    els.authPassword.setAttribute("autocomplete", isLogin ? "current-password" : "new-password");
    showNotice(els.authError, "");
  }

  function renderAuthView() {
    els.authScreen.hidden = false;
    els.workspaceShell.hidden = true;
    els.authPassword.type = "password";
    renderAuthMode();
    const params = new URLSearchParams(window.location.search);
    const oauthErr = params.get("auth_error");
    if (oauthErr) {
      showNotice(els.authError, oauthErr);
      params.delete("auth_error");
      const cleanQuery = params.toString();
      const nextUrl = window.location.pathname + (cleanQuery ? "?" + cleanQuery : "") + window.location.hash;
      window.history.replaceState({}, "", nextUrl);
    }
    els.authUsername.focus();
  }

  function renderWorkspaceView() {
    els.authScreen.hidden = true;
    els.workspaceShell.hidden = false;

    const name = state.username || "User";
    const isAdmin = state.role === "admin";
    els.userName.textContent = name;
    els.userRole.textContent = isAdmin ? "Administrator" : "User";
    els.userAvatar.textContent = name.charAt(0).toUpperCase();

    // Strict separation between Admin UI and User UI
    els.navAdmin.hidden = !isAdmin;
    if (!isAdmin && window.location.hash === "#/admin") {
      window.location.hash = "#/create";
    } else if (isAdmin && (!window.location.hash || window.location.hash === "#/")) {
      window.location.hash = "#/admin";
    }

    syncRoute();
    startStatusPolling();
    checkAnalyzerStatus();
    checkHelpStatus();
    loadWorkspaceData();
    if (isAdmin) {
      loadAdminDocs();
    }
  }

  async function checkSession() {
    try {
      const res = await fetch("/api/me", {
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (!res.ok) {
        clearSession();
        return;
      }
      const data = await res.json();
      state.username = data.username || "User";
      state.role = data.role || "user";
      state.loggedIn = true;
      renderWorkspaceView();
    } catch (_err) {
      clearSession();
    }
  }

  async function submitAuth(e) {
    e.preventDefault();
    const username = els.authUsername.value.trim();
    const password = els.authPassword.value;

    if (!username || !password) {
      showNotice(els.authError, "Enter both a username and password.");
      return;
    }

    showNotice(els.authError, "");
    els.authSubmit.disabled = true;

    const endpoint = state.authMode === "login" ? "/api/login" : "/api/register";
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ username: username, password: password })
      });
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        showNotice(els.authError, data.error || "Authentication failed.");
        return;
      }
      if (data.token) {
        state.token = data.token;
        localStorage.setItem("auth_token", data.token);
      }
      state.username = data.username || username;
      state.role = data.role || "user";
      state.loggedIn = true;
      els.authForm.reset();
      window.location.hash = state.role === "admin" ? "#/admin" : "#/create";
      renderWorkspaceView();
    } catch (_err) {
      showNotice(els.authError, "Network error. Could not reach server.");
    } finally {
      els.authSubmit.disabled = false;
    }
  }

  async function logout() {
    try {
      await fetch("/api/logout", {
        method: "POST",
        headers: authHeaders(),
        credentials: "same-origin"
      });
    } catch (_err) {
      // Ignore network errors during logout
    }
    clearSession();
  }

  // ---------------- ROUTING ----------------
  function setRoute(route) {
    if (route === "admin" && state.role !== "admin") {
      route = "create";
    }
    window.location.hash = "#/" + route;
  }

  function syncRoute() {
    if (!state.loggedIn) return;
    const raw = window.location.hash.replace(/^#\/?/, "");
    let route = ["create", "analyzer", "gallery", "help", "admin"].includes(raw) ? raw : "create";
    if (route === "admin" && state.role !== "admin") {
      route = "create";
      window.location.hash = "#/create";
    }
    state.route = route;

    els.pageCreate.hidden = route !== "create";
    els.pageAnalyzer.hidden = route !== "analyzer";
    els.pageGallery.hidden = route !== "gallery";
    els.pageHelp.hidden = route !== "help";
    els.pageAdmin.hidden = route !== "admin";

    els.navCreate.classList.toggle("active", route === "create");
    els.navAnalyzer.classList.toggle("active", route === "analyzer");
    els.navGallery.classList.toggle("active", route === "gallery");
    els.navHelp.classList.toggle("active", route === "help");
    els.navAdmin.classList.toggle("active", route === "admin");

    if (els.pageHeading) {
      els.pageHeading.textContent = "";
      els.pageHeading.hidden = true;
    }

    if (route === "gallery") {
      showNotice(els.galleryError, "");
      renderGallery();
    } else if (route === "analyzer") {
      updateAnalyzerAvailability();
      checkAnalyzerStatus();
    } else if (route === "admin" && state.role === "admin") {
      loadAdminDocs();
    } else if (route === "help") {
      checkHelpStatus();
      els.helpInput.focus();
    } else {
      els.promptInput.focus();
    }
    closeMobileSidebar();
  }

  function startNewGeneration() {
    setRoute("create");
    resetCreateFeed();
    clearReferenceImage();
    setMediaType("photo");
    els.promptInput.value = "";
    autoResizeTextarea();
    updateGenerateAvailability();
    showNotice(els.generateError, "");
    els.promptInput.focus();
    closeMobileSidebar();
  }

  // ---------------- MODEL STATUS & PREFLIGHT ----------------
  function updateGenerateAvailability() {
    const rawVal = els.promptInput.value;
    const hasText = Boolean(rawVal.trim());
    const hasImage = Boolean(state.referenceFile);
    if (els.clearPromptBtn) {
      els.clearPromptBtn.hidden = !rawVal.length;
    }
    if (hasImage && state.analyzedPrompt) {
      els.refHint.textContent = els.promptInput.value.trim() === state.analyzedPrompt
        ? "Analyzed prompt inserted — edit or generate"
        : "Analyzed: " + state.analyzedPrompt;
      if (els.refCopyPromptBtn) els.refCopyPromptBtn.hidden = false;
      if (els.refUsePromptBtn) {
        els.refUsePromptBtn.hidden = els.promptInput.value.trim() === state.analyzedPrompt;
      }
    } else if (hasImage) {
      els.refHint.textContent = hasText
        ? "Analyzing image (will combine with your prompt)..."
        : "Analyzing image into prompt...";
    }
    els.generateBtn.disabled = (!hasText && !hasImage);
  }

  async function checkStatus() {
    try {
      const res = await fetch("/api/status", {
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json();

      state.canRunFlux = data.can_run_flux !== false;
      state.preflightError = data.preflight_error || "";

      if (data.status === "ready") {
        state.serverReady = true;
        stopStatusPolling();
      } else if (data.status === "error") {
        state.serverReady = false;
        stopStatusPolling();
      } else {
        state.serverReady = false;
      }

      // Show pre-generation RAM/CPU warning immediately if PC cannot run FLUX
      const preflightMsg = data.preflight_error || (data.status === "error" ? data.error : "");
      if (preflightMsg) {
        els.preflightWrap.hidden = false;
        els.preflightBanner.textContent = preflightMsg;
      } else {
        els.preflightWrap.hidden = true;
        els.preflightBanner.textContent = "";
      }
    } catch (_err) {
      state.serverReady = false;
    }
    updateGenerateAvailability();
  }

  function startStatusPolling() {
    if (state.statusTimer) return;
    checkStatus();
    state.statusTimer = setInterval(checkStatus, 3000);
  }

  function stopStatusPolling() {
    if (state.statusTimer) {
      clearInterval(state.statusTimer);
      state.statusTimer = null;
    }
  }

  // ---------------- DATA LOADING ----------------
  async function loadWorkspaceData() {
    await Promise.all([loadHistory(), loadPrompts(), pollJobsOnce()]);
  }

  async function loadHistory() {
    try {
      const res = await fetch("/api/history", {
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (!res.ok) return;
      const items = await res.json();
      state.history = Array.isArray(items) ? items : [];
      els.galleryBadge.textContent = String(state.history.length);
      renderGallery();
    } catch (_err) {
      // Ignore transient history error
    }
  }

  async function loadPrompts() {
    try {
      const res = await fetch("/api/prompts", {
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (!res.ok) return;
      const items = await res.json();
      state.prompts = Array.isArray(items) ? items.slice(0, 20) : [];
      renderPromptsSidebar();
    } catch (_err) {
      // Ignore transient prompt list error
    }
  }

  function createEyeSvg() {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("width", "14");
    svg.setAttribute("height", "14");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", "M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z");
    const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    circle.setAttribute("cx", "12");
    circle.setAttribute("cy", "12");
    circle.setAttribute("r", "3");
    svg.appendChild(path);
    svg.appendChild(circle);
    return svg;
  }

  function renderPromptsSidebar() {
    const total = state.prompts.length;
    els.promptsCount.textContent = total + " / 20";
    els.promptsList.textContent = "";

    if (!total) {
      els.promptsEmpty.hidden = false;
      els.promptsList.appendChild(els.promptsEmpty);
      return;
    }

    els.promptsEmpty.hidden = true;
    state.prompts.forEach(function (entry) {
      const row = document.createElement("div");
      row.className = "prompt-row";
      row.setAttribute("role", "listitem");

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "prompt-item";
      btn.title = entry.prompt || "";

      const tag = document.createElement("span");
      tag.className = "prompt-type-tag";
      tag.textContent = isVideoItem(entry) ? "VID" : "IMG";

      const span = document.createElement("span");
      span.className = "prompt-item-text";
      span.textContent = entry.prompt || "";

      btn.appendChild(tag);
      btn.appendChild(span);
      btn.addEventListener("click", function () {
        openPromptFromHistory(entry);
      });

      const eyeBtn = document.createElement("button");
      eyeBtn.type = "button";
      eyeBtn.className = "prompt-eye-btn";
      eyeBtn.title = "View image & prompt";
      eyeBtn.setAttribute("aria-label", "View image and prompt");
      eyeBtn.appendChild(createEyeSvg());
      eyeBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        openModal(entry);
      });

      row.appendChild(btn);
      row.appendChild(eyeBtn);
      els.promptsList.appendChild(row);
    });
  }

  function openPromptFromHistory(entry) {
    setRoute("create");
    setMediaType(isVideoItem(entry) ? "video" : "photo");
    els.promptInput.value = entry.prompt || "";
    autoResizeTextarea();
    updateGenerateAvailability();

    if (entry.image_exists && entry.file) {
      resetCreateFeed();
      appendFeedItem({
        prompt: entry.prompt,
        file: entry.file,
        media_type: entry.media_type,
        time: entry.time
      });
    }
    els.promptInput.focus();
    closeMobileSidebar();
  }

  // ---------------- CREATE PAGE & RUN QUEUE ----------------
  function autoResizeTextarea() {
    const ta = els.promptInput;
    const minH = 36;
    const maxH = 168;
    if (!ta.value) {
      ta.style.height = minH + "px";
      ta.style.overflowY = "hidden";
      return;
    }
    ta.style.height = minH + "px";
    const needed = ta.scrollHeight;
    if (needed > maxH) {
      ta.style.height = maxH + "px";
      ta.style.overflowY = "auto";
    } else {
      ta.style.height = Math.max(minH, needed) + "px";
      ta.style.overflowY = "hidden";
    }
  }

  function resetCreateFeed() {
    Array.from(els.createFeed.querySelectorAll(".feed-item")).forEach(function (node) {
      node.remove();
    });
    els.emptyStage.hidden = false;
  }

  function buildCardHeader(mediaLabel, promptText, refThumbDataUrl, organizedText) {
    const head = document.createElement("div");
    head.className = "feed-card-head";

    const wrap = document.createElement("div");
    wrap.className = "feed-card-prompt-wrap";

    const badge = document.createElement("span");
    badge.className = "feed-type-badge";
    badge.textContent = mediaLabel;
    wrap.appendChild(badge);

    if (refThumbDataUrl) {
      const refImg = document.createElement("img");
      refImg.className = "feed-ref-thumb";
      refImg.src = refThumbDataUrl;
      refImg.alt = "Reference photo";
      wrap.appendChild(refImg);
    }

    const textCol = document.createElement("div");
    textCol.className = "feed-card-text-col";

    const txt = document.createElement("div");
    txt.className = "feed-prompt-text";
    txt.textContent = promptText || "Reference photo";
    textCol.appendChild(txt);

    if (organizedText) {
      const orgNote = document.createElement("div");
      orgNote.className = "organized-note";
      orgNote.textContent = "Enhanced prompt: " + organizedText;
      textCol.appendChild(orgNote);
    }

    wrap.appendChild(textCol);
    head.appendChild(wrap);
    return head;
  }

  function appendFeedItem(item, _refThumbDataUrl) {
    els.emptyStage.hidden = true;

    const article = document.createElement("article");
    article.className = "feed-item";

    const resultCard = document.createElement("div");
    resultCard.className = "feed-result-card";
    const vidFlag = isVideoItem(item);

    // Clean top bar: text-only Photo/Video label on top-left, time + Eye preview on top-right
    const topBar = document.createElement("div");
    topBar.className = "feed-card-topbar";

    const mediaBadge = document.createElement("span");
    mediaBadge.className = "feed-media-badge" + (vidFlag ? " is-video" : "");
    mediaBadge.textContent = vidFlag ? "Video" : "Photo";

    const topRight = document.createElement("div");
    topRight.className = "feed-card-topright";

    const metaSpan = document.createElement("span");
    metaSpan.className = "feed-time-label";
    const timeStr = item.time ? new Date(item.time * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "Ready";
    metaSpan.textContent = vidFlag && item.duration_sec
      ? item.duration_sec + "s · " + timeStr
      : timeStr;

    const eyeBtn = document.createElement("button");
    eyeBtn.type = "button";
    eyeBtn.className = "feed-eye-icon-btn";
    eyeBtn.title = "View full photo & prompt";
    eyeBtn.setAttribute("aria-label", "View full photo and prompt");
    eyeBtn.appendChild(createEyeSvg());
    eyeBtn.addEventListener("click", function () {
      openModal(item);
    });

    topRight.appendChild(metaSpan);
    topRight.appendChild(eyeBtn);
    topBar.appendChild(mediaBadge);
    topBar.appendChild(topRight);
    resultCard.appendChild(topBar);

    const mediaStage = document.createElement("div");
    mediaStage.className = "feed-card-media";

    const srcUrl = "/outputs/" + encodeURIComponent(item.file);
    if (vidFlag) {
      const vid = document.createElement("video");
      vid.className = "feed-video";
      vid.src = srcUrl;
      vid.controls = true;
      vid.loop = true;
      vid.autoplay = true;
      vid.muted = true;
      vid.playsInline = true;
      mediaStage.appendChild(vid);
    } else {
      const img = document.createElement("img");
      img.className = "feed-image";
      img.src = srcUrl;
      img.alt = item.prompt || "Generated photo";
      img.title = "Click to view full photo & prompt";
      img.addEventListener("click", function () {
        openModal(item);
      });
      mediaStage.appendChild(img);
    }
    resultCard.appendChild(mediaStage);

    const actions = document.createElement("div");
    actions.className = "feed-actions";

    const right = document.createElement("div");
    right.className = "feed-actions-right";

    const reuseBtn = document.createElement("button");
    reuseBtn.type = "button";
    reuseBtn.className = "btn btn-outline btn-sm";
    reuseBtn.textContent = "Use prompt";
    reuseBtn.addEventListener("click", function () {
      setMediaType(vidFlag ? "video" : "photo");
      els.promptInput.value = item.prompt || "";
      autoResizeTextarea();
      updateGenerateAvailability();
      els.promptInput.focus();
    });

    const dlLink = document.createElement("a");
    dlLink.className = "btn btn-primary btn-sm";
    dlLink.href = srcUrl + "?download=1";
    dlLink.download = item.file;
    dlLink.textContent = "Download";
    dlLink.addEventListener("click", function (e) {
      e.preventDefault();
      downloadMediaFile(item.file, dlLink);
    });

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-outline btn-sm";
    delBtn.textContent = "Delete";
    let armed = false;
    let armTimer = null;
    delBtn.addEventListener("click", async function () {
      if (!armed) {
        armed = true;
        delBtn.textContent = "Confirm";
        delBtn.classList.add("btn-confirm");
        armTimer = setTimeout(function () {
          armed = false;
          delBtn.textContent = "Delete";
          delBtn.classList.remove("btn-confirm");
        }, 3500);
        return;
      }
      clearTimeout(armTimer);
      delBtn.disabled = true;
      const ok = await deleteImageByFile(item.file);
      if (ok) {
        article.remove();
        if (!els.createFeed.querySelector(".feed-item")) {
          els.emptyStage.hidden = false;
        }
      } else {
        delBtn.disabled = false;
      }
    });

    right.appendChild(reuseBtn);
    right.appendChild(dlLink);
    right.appendChild(delBtn);

    actions.appendChild(right);
    resultCard.appendChild(actions);

    article.appendChild(resultCard);
    els.createFeed.appendChild(article);
    els.createFeed.scrollTop = els.createFeed.scrollHeight;
  }

  function appendStatusFeedCard(titleText, detailText, job) {
    els.emptyStage.hidden = true;
    const article = document.createElement("article");
    article.className = "feed-item feed-status-item";

    const card = document.createElement("div");
    card.className = "feed-result-card";

    if (job) {
      card.appendChild(buildCardHeader(job.media_type === "video" ? "Video" : "Photo", job.prompt || "", "", ""));
    }

    const head = document.createElement("strong");
    head.textContent = titleText;

    const body = document.createElement("p");
    body.className = "notice-banner";
    body.textContent = detailText;

    const actions = document.createElement("div");
    actions.className = "feed-actions";
    const left = document.createElement("span");
    left.className = "muted";
    left.textContent = "Stopped / cancelled";
    const right = document.createElement("div");
    right.className = "feed-actions-right";

    if (job && job.prompt) {
      const reuseBtn = document.createElement("button");
      reuseBtn.type = "button";
      reuseBtn.className = "btn btn-outline btn-sm";
      reuseBtn.textContent = "Use in Photo";
      reuseBtn.addEventListener("click", function () {
        setMediaType("photo");
        els.promptInput.value = job.prompt === "Reference image" ? "" : job.prompt;
        autoResizeTextarea();
        updateGenerateAvailability();
        els.promptInput.focus();
      });
      right.appendChild(reuseBtn);
    }

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-outline btn-sm";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", async function () {
      if (job && job.id) {
        await deleteJobById(job.id, article);
      } else {
        article.remove();
        if (!els.createFeed.querySelector(".feed-item")) {
          els.emptyStage.hidden = false;
        }
      }
    });
    right.appendChild(delBtn);

    actions.appendChild(left);
    actions.appendChild(right);

    card.appendChild(head);
    card.appendChild(body);
    card.appendChild(actions);
    article.appendChild(card);
    els.createFeed.appendChild(article);
    els.createFeed.scrollTop = els.createFeed.scrollHeight;
  }

  function fileToDataUrl(file) {
    return new Promise(function (resolve) {
      if (!file) {
        resolve("");
        return;
      }
      const reader = new FileReader();
      reader.onload = function () { resolve(typeof reader.result === "string" ? reader.result : ""); };
      reader.onerror = function () { resolve(""); };
      reader.readAsDataURL(file);
    });
  }

  async function stopJobById(jobId, editMode, overrideMediaType) {
    try {
      const res = await fetch("/api/jobs/" + encodeURIComponent(jobId) + "/stop", {
        method: "POST",
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      const job = await res.json().catch(function () { return null; });
      if (editMode && job) {
        const nextType = overrideMediaType || (job.media_type === "video" ? "video" : "photo");
        setMediaType(nextType);
        els.promptInput.value = (job.prompt === "Reference photo" || job.prompt === "Reference image") ? "" : (job.prompt || "");
        autoResizeTextarea();
        updateGenerateAvailability();
        els.promptInput.focus();
      }
      await pollJobsOnce();
    } catch (_err) {
      showNotice(els.generateError, "Could not stop generation job.");
    }
  }

  async function deleteJobById(jobId, articleEl) {
    state.completedJobIds.add(jobId);
    try {
      const res = await fetch("/api/jobs/" + encodeURIComponent(jobId), {
        method: "DELETE",
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (articleEl && articleEl.parentNode) {
        articleEl.remove();
      }
      state.jobs = state.jobs.filter(function (j) { return j.id !== jobId; });
      renderQueueStrip();
      if (!els.createFeed.querySelector(".feed-item")) {
        els.emptyStage.hidden = false;
      }
      await pollJobsOnce();
    } catch (_err) {
      showNotice(els.generateError, "Could not delete prompt job.");
    }
  }

  function renderQueueStrip() {
    const activeJobs = state.jobs.filter(function (j) {
      return j.status === "running" || j.status === "queued";
    });

    // Keep a single Stop button on the inline pending card when only 1 job is active
    if (activeJobs.length <= 1) {
      els.queueStrip.hidden = true;
      els.queueList.textContent = "";
      return;
    }

    els.queueStrip.hidden = false;
    els.queueTitle.textContent = "Run Queue (" + activeJobs.length + " active)";
    els.queueList.textContent = "";

    activeJobs.forEach(function (job) {
      const row = document.createElement("div");
      row.className = "queue-item";

      const info = document.createElement("div");
      info.className = "queue-item-info";

      const badge = document.createElement("span");
      badge.className = "queue-badge";
      const typeLabel = job.media_type === "video" ? "Video" : "Photo";
      badge.textContent = job.status === "running"
        ? "Running " + typeLabel + " · " + (job.elapsed_sec || 0) + "s"
        : "Queued #" + (job.queue_position || 1) + " · " + typeLabel;

      const text = document.createElement("span");
      text.className = "queue-text";
      text.textContent = job.prompt || "";

      info.appendChild(badge);
      info.appendChild(text);

      const actions = document.createElement("div");
      actions.className = "queue-item-actions";

      const stopBtn = document.createElement("button");
      stopBtn.type = "button";
      stopBtn.className = "btn btn-outline btn-sm";
      stopBtn.textContent = "Stop";
      stopBtn.addEventListener("click", function () {
        stopJobById(job.id, false);
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-outline btn-sm";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", function () {
        const card = els.createFeed.querySelector('.pending-job-card[data-job-id="' + job.id + '"]');
        deleteJobById(job.id, card);
      });

      actions.appendChild(stopBtn);
      actions.appendChild(delBtn);

      row.appendChild(info);
      row.appendChild(actions);
      els.queueList.appendChild(row);
    });
  }

  function syncPendingFeedItems() {
    // Update or remove inline pending cards for running/queued jobs
    const activeIds = new Set(
      state.jobs
        .filter(function (j) { return j.status === "running" || j.status === "queued"; })
        .map(function (j) { return j.id; })
    );

    Array.from(els.createFeed.querySelectorAll(".pending-job-card")).forEach(function (card) {
      const jid = card.dataset.jobId;
      if (!activeIds.has(jid)) {
        card.remove();
        return;
      }
      const job = state.jobs.find(function (j) { return j.id === jid; });
      const statusEl = card.querySelector(".pending-status-text");
      if (job && statusEl) {
        statusEl.textContent = job.status === "running"
          ? "Synthesizing " + job.media_type + "... (" + (job.elapsed_sec || 0) + "s)"
          : "Queued #" + (job.queue_position || 1) + " — preparing canvas...";
      }
    });

    let finishedAny = false;
    state.jobs.forEach(function (job) {
      if (state.completedJobIds.has(job.id)) return;
      if (job.status === "completed" && job.result) {
        state.completedJobIds.add(job.id);
        finishedAny = true;
        appendFeedItem(job.result, job._refDataUrl || "");
      } else if (job.status === "error") {
        state.completedJobIds.add(job.id);
        showNotice(els.generateError, job.error || "FLUX failed to generate output.");
        appendStatusFeedCard("Generation failed", job.error || "FLUX did not return an image.", job);
      } else if (job.status === "stopped") {
        state.completedJobIds.add(job.id);
        appendStatusFeedCard("Generation stopped", "Stopped \"" + (job.prompt || "prompt") + "\".", job);
      }
    });

    if (finishedAny) {
      loadHistory();
      loadPrompts();
    }
  }

  async function pollJobsOnce() {
    if (!state.loggedIn) return;
    try {
      const res = await fetch("/api/jobs", {
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (!res.ok) return;
      const serverJobs = await res.json();
      const prevRefs = {};
      state.jobs.forEach(function (j) {
        if (j._refDataUrl) prevRefs[j.id] = j._refDataUrl;
      });
      state.jobs = (Array.isArray(serverJobs) ? serverJobs : []).map(function (j) {
        if (prevRefs[j.id]) j._refDataUrl = prevRefs[j.id];
        return j;
      });

      renderQueueStrip();
      syncPendingFeedItems();

      const hasActive = state.jobs.some(function (j) {
        return j.status === "running" || j.status === "queued";
      });
      if (!hasActive) {
        stopJobPolling();
      }
    } catch (_err) {
      // Quietly retry on next poll if active
    }
  }

  function startJobPolling() {
    if (state.jobPollTimer) return;
    state.jobPollTimer = setInterval(pollJobsOnce, 900);
  }

  function stopJobPolling() {
    if (state.jobPollTimer) {
      clearInterval(state.jobPollTimer);
      state.jobPollTimer = null;
    }
  }

  function appendPendingJobCard(job, refDataUrl) {
    els.emptyStage.hidden = true;
    const article = document.createElement("article");
    article.className = "feed-item pending-job-card";
    article.dataset.jobId = job.id;

    const card = document.createElement("div");
    card.className = "feed-result-card";
    card.appendChild(buildCardHeader(job.media_type === "video" ? "Video" : "Photo", job.prompt || "Reference photo", refDataUrl, ""));

    const loaderStage = document.createElement("div");
    loaderStage.className = "ai-loader-stage";

    const orbWrap = document.createElement("div");
    orbWrap.className = "ai-orb-wrap";
    const ringOuter = document.createElement("div");
    ringOuter.className = "ai-orb-ring";
    const ringInner = document.createElement("div");
    ringInner.className = "ai-orb-ring-inner";
    const core = document.createElement("div");
    core.className = "ai-orb-core";
    orbWrap.appendChild(ringOuter);
    orbWrap.appendChild(ringInner);
    orbWrap.appendChild(core);

    const statusText = document.createElement("div");
    statusText.className = "ai-loader-label pending-status-text";
    statusText.textContent = job.status === "running"
      ? "Synthesizing " + job.media_type + "... (0s)"
      : "Queued #" + (job.queue_position || 1) + " — preparing canvas...";

    const subText = document.createElement("div");
    subText.className = "ai-loader-sub";
    subText.textContent = job.media_type === "video"
      ? "Rendering motion frames with HK DigiVerse AI"
      : "Crafting pixels with HK DigiVerse AI";

    loaderStage.appendChild(orbWrap);
    loaderStage.appendChild(statusText);
    loaderStage.appendChild(subText);
    card.appendChild(loaderStage);

    const genBox = document.createElement("div");
    genBox.className = "generating-box";

    const right = document.createElement("div");
    right.className = "generating-actions";

    const switchTarget = job.media_type === "video" ? "photo" : "video";
    const switchBtn = document.createElement("button");
    switchBtn.type = "button";
    switchBtn.className = "btn btn-outline btn-sm";
    switchBtn.textContent = switchTarget === "photo" ? "Switch to Photo" : "Switch to Video";
    switchBtn.addEventListener("click", function () {
      stopJobById(job.id, true, switchTarget);
    });

    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "btn btn-outline btn-sm";
    editBtn.textContent = "Edit";
    editBtn.addEventListener("click", function () {
      stopJobById(job.id, true);
    });

    const stopBtn = document.createElement("button");
    stopBtn.type = "button";
    stopBtn.className = "btn btn-primary btn-sm";
    stopBtn.textContent = "Stop";
    stopBtn.addEventListener("click", function () {
      stopJobById(job.id, false);
    });

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-outline btn-sm";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", function () {
      deleteJobById(job.id, article);
    });

    right.appendChild(switchBtn);
    right.appendChild(editBtn);
    right.appendChild(stopBtn);
    right.appendChild(delBtn);

    genBox.appendChild(right);
    card.appendChild(genBox);
    article.appendChild(card);
    els.createFeed.appendChild(article);
    els.createFeed.scrollTop = els.createFeed.scrollHeight;
  }

  async function submitGenerate(e) {
    e.preventDefault();

    if (!state.mediaType) {
      showNotice(els.generateError, "Choose Photo or Video first before generating.");
      els.mediaToggle.classList.add("attention");
      return;
    }

    const prompt = els.promptInput.value.trim();
    const refFile = state.referenceFile;
    if (!prompt && !refFile) {
      showNotice(els.generateError, "Write a prompt or attach a reference photo first.");
      return;
    }

    if (!state.canRunFlux && state.preflightError) {
      showNotice(els.generateError, state.preflightError);
      return;
    }

    const refDataUrl = await fileToDataUrl(refFile);
    const chosenMedia = state.mediaType;

    showNotice(els.generateError, "");
    els.promptInput.value = "";
    autoResizeTextarea();
    clearReferenceImage();
    updateGenerateAvailability();

    try {
      let res;
      if (refFile) {
        const formData = new FormData();
        formData.append("image", refFile, refFile.name || "reference.png");
        formData.append("prompt", prompt);
        formData.append("media_type", chosenMedia);
        res = await fetch("/api/jobs", {
          method: "POST",
          headers: authHeaders(),
          credentials: "same-origin",
          body: formData
        });
      } else {
        res = await fetch("/api/jobs", {
          method: "POST",
          headers: authHeaders({ "Content-Type": "application/json" }),
          credentials: "same-origin",
          body: JSON.stringify({ prompt: prompt, media_type: chosenMedia })
        });
      }

      if (res.status === 401) {
        clearSession();
        return;
      }

      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        els.promptInput.value = prompt;
        autoResizeTextarea();
        if (refFile) setReferenceImage(refFile);
        showNotice(els.generateError, data.error || "Failed to queue generation.");
        return;
      }

      data._refDataUrl = refDataUrl;
      state.jobs.unshift(data);
      appendPendingJobCard(data, refDataUrl);
      renderQueueStrip();
      startJobPolling();
    } catch (_err) {
      els.promptInput.value = prompt;
      autoResizeTextarea();
      if (refFile) setReferenceImage(refFile);
      showNotice(els.generateError, "Network error while starting generation.");
    }
  }

  // ---------------- GALLERY PAGE ----------------
  function renderGallery() {
    const query = els.gallerySearch.value.trim().toLowerCase();
    const filtered = state.history.filter(function (item) {
      const matchesText = !query || (item.prompt || "").toLowerCase().includes(query);
      const vid = isVideoItem(item);
      const matchesType = state.galleryFilter === "all" ||
        (state.galleryFilter === "video" && vid) ||
        (state.galleryFilter === "photo" && !vid);
      return matchesText && matchesType;
    });

    els.galleryCount.textContent =
      filtered.length + (filtered.length === 1 ? " item" : " items");
    els.galleryGrid.textContent = "";
    els.galleryEmpty.hidden = filtered.length > 0;

    filtered.forEach(function (item) {
      const vid = isVideoItem(item);
      const srcUrl = "/outputs/" + encodeURIComponent(item.file);
      const card = document.createElement("article");
      card.className = "gallery-card";

      const thumbBtn = document.createElement("button");
      thumbBtn.type = "button";
      thumbBtn.className = "gallery-thumb-btn";
      thumbBtn.title = vid ? "Play recorded video" : "View full photo";

      if (vid) {
        const video = document.createElement("video");
        video.src = srcUrl;
        video.muted = true;
        video.loop = true;
        video.playsInline = true;
        video.preload = "metadata";
        thumbBtn.appendChild(video);
      } else {
        const img = document.createElement("img");
        img.src = srcUrl;
        img.alt = item.prompt || "Generated photo";
        img.loading = "lazy";
        thumbBtn.appendChild(img);
      }

      const typeBadge = document.createElement("span");
      typeBadge.className = "gallery-media-badge";
      typeBadge.textContent = vid ? "Video" : "Photo";
      thumbBtn.appendChild(typeBadge);

      thumbBtn.addEventListener("click", function () {
        openModal(item);
      });

      const body = document.createElement("div");
      body.className = "gallery-card-body";

      const caption = document.createElement("p");
      caption.className = "gallery-card-prompt";
      caption.textContent = item.prompt || "";

      const actions = document.createElement("div");
      actions.className = "gallery-card-actions";

      const dlBtn = document.createElement("a");
      dlBtn.className = "btn btn-primary btn-sm";
      dlBtn.href = srcUrl + "?download=1";
      dlBtn.download = item.file;
      dlBtn.textContent = "Download";
      dlBtn.addEventListener("click", function (e) {
        e.preventDefault();
        downloadMediaFile(item.file, dlBtn);
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-outline btn-sm";
      delBtn.textContent = "Delete";

      let armed = false;
      let armTimer = null;
      delBtn.addEventListener("click", async function () {
        if (!armed) {
          armed = true;
          delBtn.textContent = "Confirm";
          delBtn.classList.add("btn-confirm");
          armTimer = setTimeout(function () {
            armed = false;
            delBtn.textContent = "Delete";
            delBtn.classList.remove("btn-confirm");
          }, 3500);
          return;
        }
        clearTimeout(armTimer);
        delBtn.disabled = true;
        await deleteImageByFile(item.file);
      });

      actions.appendChild(dlBtn);
      actions.appendChild(delBtn);
      body.appendChild(caption);
      body.appendChild(actions);

      card.appendChild(thumbBtn);
      card.appendChild(body);
      els.galleryGrid.appendChild(card);
    });
  }

  async function deleteImageByFile(filename) {
    showNotice(els.galleryError, "");
    try {
      const res = await fetch("/api/image/" + encodeURIComponent(filename), {
        method: "DELETE",
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return false;
      }
      if (!res.ok) {
        const data = await res.json().catch(function () { return {}; });
        showNotice(els.galleryError, data.error || "Failed to delete file.");
        return false;
      }
      await loadWorkspaceData();
      if (state.modalItem && state.modalItem.file === filename) {
        closeModal();
      }
      return true;
    } catch (_err) {
      showNotice(els.galleryError, "Network error while deleting file.");
      return false;
    }
  }

  // ---------------- HELP AGENT (GROUNDED RAG) ----------------
  function renderHelpStatus(data) {
    if (!els.helpStatusBar || !els.helpStatusText) return;
    els.helpStatusBar.classList.remove("ready", "loading", "error");
    const status = (data && data.status) || "idle";
    const modelName = (data && data.model) || "all-MiniLM-L6-v2";

    if (status === "ready") {
      els.helpStatusBar.classList.add("ready");
      els.helpStatusText.textContent = "Help Agent model ready (" + modelName + ")";
      if (els.helpLoadBtn) els.helpLoadBtn.hidden = true;
    } else if (status === "loading") {
      els.helpStatusBar.classList.add("loading");
      els.helpStatusText.textContent = "Loading Help Agent model (" + modelName + ")...";
      if (els.helpLoadBtn) {
        els.helpLoadBtn.hidden = false;
        els.helpLoadBtn.disabled = true;
      }
    } else if (status === "error") {
      els.helpStatusBar.classList.add("error");
      els.helpStatusText.textContent = "Help model failed to load — using keyword retrieval" + (data.error ? " (" + data.error + ")" : "");
      if (els.helpLoadBtn) {
        els.helpLoadBtn.hidden = false;
        els.helpLoadBtn.disabled = false;
        els.helpLoadBtn.textContent = "Retry Load";
      }
    } else if (status === "mock") {
      els.helpStatusBar.classList.add("ready");
      els.helpStatusText.textContent = "Help Agent ready (keyword retrieval mode)";
      if (els.helpLoadBtn) els.helpLoadBtn.hidden = true;
    } else if (status === "disabled") {
      els.helpStatusText.textContent = "Help Agent keyword retrieval active";
      if (els.helpLoadBtn) els.helpLoadBtn.hidden = true;
    } else {
      els.helpStatusText.textContent = "Help Agent model not loaded yet (" + modelName + ")";
      if (els.helpLoadBtn) {
        els.helpLoadBtn.hidden = false;
        els.helpLoadBtn.disabled = false;
        els.helpLoadBtn.textContent = "Load Help Model";
      }
    }
  }

  async function checkHelpStatus() {
    if (!state.loggedIn) return;
    try {
      const res = await fetch("/api/help/status", {
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (!res.ok) return;
      const data = await res.json().catch(function () { return {}; });
      renderHelpStatus(data);
      if (data.status === "loading" && state.loggedIn) {
        window.setTimeout(checkHelpStatus, 2000);
      }
    } catch (_err) {
      // Ignore transient status error
    }
  }

  async function loadHelpModel() {
    if (!els.helpLoadBtn) return;
    renderHelpStatus({ status: "loading", model: "Help Agent embeddings" });
    try {
      const res = await fetch("/api/help/load", {
        method: "POST",
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json().catch(function () { return {}; });
      renderHelpStatus(data);
    } catch (_err) {
      checkHelpStatus();
    }
  }

  function appendHelpBubble(role, text, sources) {
    const bubble = document.createElement("div");
    bubble.className = "help-bubble " + role;
    bubble.textContent = text;
    if (Array.isArray(sources) && sources.length) {
      const srcDiv = document.createElement("div");
      srcDiv.className = "help-sources";
      srcDiv.textContent = "Sources: " + sources.join(", ");
      bubble.appendChild(srcDiv);
    }
    els.helpMessages.appendChild(bubble);
    els.helpMessages.scrollTop = els.helpMessages.scrollHeight;
  }

  async function submitHelpQuestion(e) {
    e.preventDefault();
    const question = els.helpInput.value.trim();
    if (!question) return;

    els.helpInput.value = "";
    els.helpSendBtn.disabled = true;
    appendHelpBubble("user", question, []);

    try {
      const res = await fetch("/api/help", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        credentials: "same-origin",
        body: JSON.stringify({ question: question })
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        appendHelpBubble("assistant", data.error || "Could not query documentation.", []);
        return;
      }
      appendHelpBubble("assistant", data.answer || "", data.sources || []);
    } catch (_err) {
      appendHelpBubble("assistant", "Network error reaching Help Agent.", []);
    } finally {
      els.helpSendBtn.disabled = false;
      els.helpInput.focus();
    }
  }

  // ---------------- ADMIN RAG DASHBOARD ----------------
  async function loadAdminDocs() {
    if (state.role !== "admin") return;
    try {
      const res = await fetch("/api/admin/rag/documents", {
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (!res.ok) return;
      const data = await res.json();
      els.adminDocCount.textContent = String(data.total_documents || 0);
      els.adminChunkCount.textContent = String(data.total_chunks || 0);

      const docs = Array.isArray(data.documents) ? data.documents : [];
      els.adminDocsList.textContent = "";
      els.adminDocsEmpty.hidden = docs.length > 0;

      docs.forEach(function (doc) {
        const row = document.createElement("div");
        row.className = "admin-doc-row";

        const meta = document.createElement("div");
        meta.className = "admin-doc-meta";

        const title = document.createElement("span");
        title.className = "admin-doc-title";
        title.textContent = doc.title;

        const sub = document.createElement("span");
        sub.className = "admin-doc-sub";
        sub.textContent = (doc.filename ? doc.filename + " · " : "") +
          doc.chunk_count + " chunks · " + doc.char_count + " chars · by " + doc.uploaded_by;

        meta.appendChild(title);
        meta.appendChild(sub);

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn btn-outline btn-sm";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async function () {
          delBtn.disabled = true;
          await deleteAdminDoc(doc.doc_id);
        });

        row.appendChild(meta);
        row.appendChild(delBtn);
        els.adminDocsList.appendChild(row);
      });
    } catch (_err) {
      // Quiet ignore
    }
  }

  function setRagSelectedFile(file) {
    if (!file) {
      clearRagSelectedFile();
      return;
    }
    state.ragSelectedFile = file;
    if (els.ragFileName) els.ragFileName.textContent = file.name;
    if (els.ragFilePill) els.ragFilePill.hidden = false;
    showNotice(els.adminRagStatus, "");
  }

  function clearRagSelectedFile() {
    state.ragSelectedFile = null;
    if (els.ragDocFile) els.ragDocFile.value = "";
    if (els.ragFileName) els.ragFileName.textContent = "";
    if (els.ragFilePill) els.ragFilePill.hidden = true;
  }

  async function submitAdminDoc(e) {
    e.preventDefault();
    if (state.role !== "admin") return;

    const file = state.ragSelectedFile || (els.ragDocFile && els.ragDocFile.files && els.ragDocFile.files[0]);
    if (!file) {
      showNotice(els.adminRagStatus, "Choose or drop a documentation file first.");
      return;
    }

    els.adminRagSubmit.disabled = true;
    showNotice(els.adminRagStatus, "Uploading & indexing documentation...");

    try {
      const fd = new FormData();
      fd.append("file", file, file.name);
      const res = await fetch("/api/admin/rag/documents", {
        method: "POST",
        headers: authHeaders(),
        credentials: "same-origin",
        body: fd
      });

      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        showNotice(els.adminRagStatus, data.error || "Upload failed.");
        return;
      }

      clearRagSelectedFile();
      showNotice(els.adminRagStatus, "Indexed \"" + data.title + "\" (" + data.chunk_count + " chunks).");
      await loadAdminDocs();
    } catch (_err) {
      showNotice(els.adminRagStatus, "Network error uploading documentation.");
    } finally {
      els.adminRagSubmit.disabled = false;
    }
  }

  async function deleteAdminDoc(docId) {
    try {
      const res = await fetch("/api/admin/rag/documents/" + encodeURIComponent(docId), {
        method: "DELETE",
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      await loadAdminDocs();
    } catch (_err) {
      showNotice(els.adminRagStatus, "Could not delete document.");
    }
  }

  // ---------------- MODAL ----------------
  function openModal(item) {
    const vid = isVideoItem(item);
    const hasFile = Boolean(item && item.file);
    const srcUrl = hasFile ? "/outputs/" + encodeURIComponent(item.file) : "";

    state.modalItem = item;
    state.modalDeleteConfirm = false;
    els.modalDeleteBtn.textContent = "Delete";
    els.modalDeleteBtn.classList.remove("btn-confirm");
    els.modalDeleteBtn.disabled = false;

    if (els.modalTitle) {
      els.modalTitle.textContent = hasFile
        ? (vid ? "Video Preview" : "Photo Preview")
        : "Prompt Preview";
    }
    els.modalPrompt.textContent = item.prompt || "";
    if (els.modalCopyBtn) {
      els.modalCopyBtn.textContent = "Copy prompt";
      els.modalCopyBtn.hidden = !(item.prompt || "").trim();
    }

    els.modalRefBtn.hidden = !hasFile || vid;
    els.modalDownloadBtn.hidden = !hasFile;
    els.modalDeleteBtn.hidden = !hasFile;

    if (!hasFile) {
      els.modalImage.hidden = true;
      els.modalImage.src = "";
      els.modalVideo.hidden = true;
      els.modalVideo.pause();
      els.modalVideo.src = "";
      if (els.modalNoMedia) els.modalNoMedia.hidden = false;
    } else if (vid) {
      if (els.modalNoMedia) els.modalNoMedia.hidden = true;
      els.modalImage.hidden = true;
      els.modalImage.src = "";
      els.modalVideo.hidden = false;
      els.modalVideo.src = srcUrl;
    } else {
      if (els.modalNoMedia) els.modalNoMedia.hidden = true;
      els.modalVideo.hidden = true;
      els.modalVideo.pause();
      els.modalVideo.src = "";
      els.modalImage.hidden = false;
      els.modalImage.src = srcUrl;
      els.modalImage.alt = item.prompt || "Generated photo";
    }

    if (hasFile) {
      els.modalDownloadBtn.href = srcUrl + "?download=1";
      els.modalDownloadBtn.download = item.file;
      els.modalDownloadBtn.onclick = function (e) {
        e.preventDefault();
        downloadMediaFile(item.file, els.modalDownloadBtn);
      };
    } else {
      els.modalDownloadBtn.href = "#";
      els.modalDownloadBtn.onclick = null;
    }
    els.imageModal.hidden = false;
  }

  function closeModal() {
    els.imageModal.hidden = true;
    state.modalItem = null;
    state.modalDeleteConfirm = false;
    els.modalImage.src = "";
    els.modalVideo.pause();
    els.modalVideo.src = "";
    if (els.modalNoMedia) els.modalNoMedia.hidden = true;
  }

  // ---------------- EVENTS ----------------
  function bindEvents() {
    window.addEventListener("hashchange", syncRoute);

    if (els.togglePasswordBtn) {
      els.togglePasswordBtn.addEventListener("click", togglePasswordVisibility);
    }
    if (els.themeToggleBtn) {
      els.themeToggleBtn.addEventListener("click", toggleTheme);
    }
    if (els.authThemeBtn) {
      els.authThemeBtn.addEventListener("click", toggleTheme);
    }
    els.authToggle.addEventListener("click", function () {
      state.authMode = state.authMode === "login" ? "register" : "login";
      renderAuthMode();
    });
    els.authForm.addEventListener("submit", submitAuth);
    els.logoutBtn.addEventListener("click", logout);

    els.sidebarOpen.addEventListener("click", openMobileSidebar);
    els.sidebarClose.addEventListener("click", closeMobileSidebar);
    els.sidebarBackdrop.addEventListener("click", closeMobileSidebar);
    if (els.sidebarToggleBtn) {
      els.sidebarToggleBtn.addEventListener("click", toggleSidebar);
    }

    els.navCreate.addEventListener("click", startNewGeneration);
    els.navAnalyzer.addEventListener("click", function () { setRoute("analyzer"); });
    els.navGallery.addEventListener("click", function () { setRoute("gallery"); });
    els.navHelp.addEventListener("click", function () { setRoute("help"); });
    els.navAdmin.addEventListener("click", function () { setRoute("admin"); });

    els.mediaPhotoBtn.addEventListener("click", function () { setMediaType("photo"); });
    els.mediaVideoBtn.addEventListener("click", function () { setMediaType("video"); });

    if (els.starterPrompts) {
      els.starterPrompts.addEventListener("click", function (e) {
        const chip = e.target.closest(".starter-chip");
        if (!chip) return;
        els.promptInput.value = chip.dataset.prompt || "";
        autoResizeTextarea();
        updateGenerateAvailability();
        els.promptInput.focus();
      });
    }

    els.promptInput.addEventListener("input", function () {
      autoResizeTextarea();
      updateGenerateAvailability();
    });

    if (els.clearPromptBtn) {
      els.clearPromptBtn.addEventListener("click", function () {
        els.promptInput.value = "";
        autoResizeTextarea();
        updateGenerateAvailability();
        els.promptInput.focus();
      });
    }

    els.promptInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        if (!els.generateBtn.disabled) {
          els.generateForm.requestSubmit();
        }
      }
    });

    els.attachBtn.addEventListener("click", function () {
      els.refFileInput.click();
    });

    els.refFileInput.addEventListener("change", function () {
      if (els.refFileInput.files && els.refFileInput.files[0]) {
        setReferenceImage(els.refFileInput.files[0]);
      }
    });

    if (els.refCopyPromptBtn) {
      els.refCopyPromptBtn.addEventListener("click", function () {
        copyPromptText(state.analyzedPrompt, els.refCopyPromptBtn, "Copy");
      });
    }

    if (els.refUsePromptBtn) {
      els.refUsePromptBtn.addEventListener("click", function () {
        if (!state.analyzedPrompt) return;
        const current = els.promptInput.value.trim();
        els.promptInput.value = current ? current + ", " + state.analyzedPrompt : state.analyzedPrompt;
        autoResizeTextarea();
        updateGenerateAvailability();
        els.promptInput.focus();
      });
    }

    els.refClearBtn.addEventListener("click", clearReferenceImage);

    // Image Analyzer listeners
    if (els.analyzerLoadBtn) {
      els.analyzerLoadBtn.addEventListener("click", loadAnalyzerModel);
    }
    if (els.analyzerAttachBtn) {
      els.analyzerAttachBtn.addEventListener("click", function () {
        els.analyzerFileInput.click();
      });
    }

    if (els.analyzerFileInput) {
      els.analyzerFileInput.addEventListener("change", function () {
        if (els.analyzerFileInput.files && els.analyzerFileInput.files.length) {
          addAnalyzerFiles(els.analyzerFileInput.files);
          els.analyzerFileInput.value = "";
        }
      });
    }

    if (els.analyzerClearBtn) {
      els.analyzerClearBtn.addEventListener("click", function () {
        clearAnalyzerFiles(true);
      });
    }

    [els.analyzerForm, els.pageAnalyzer].forEach(function (dropTarget) {
      if (!dropTarget) return;
      dropTarget.addEventListener("dragover", function (e) {
        e.preventDefault();
        if (els.analyzerForm) els.analyzerForm.classList.add("drag-over");
      });
      dropTarget.addEventListener("dragleave", function (e) {
        if (e.target === dropTarget && els.analyzerForm) {
          els.analyzerForm.classList.remove("drag-over");
        }
      });
      dropTarget.addEventListener("drop", function (e) {
        e.preventDefault();
        if (els.analyzerForm) els.analyzerForm.classList.remove("drag-over");
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
          addAnalyzerFiles(e.dataTransfer.files);
        }
      });
    });

    window.addEventListener("paste", function (e) {
      if (!state.loggedIn || state.route !== "analyzer") return;
      const items = (e.clipboardData && e.clipboardData.items) || [];
      const files = [];
      for (let i = 0; i < items.length; i += 1) {
        if (items[i].type && items[i].type.startsWith("image/")) {
          const file = items[i].getAsFile();
          if (file) files.push(file);
        }
      }
      if (files.length) {
        e.preventDefault();
        addAnalyzerFiles(files);
      }
    });

    if (els.analyzerForm) {
      els.analyzerForm.addEventListener("submit", submitAnalyzer);
    }

    els.promptInput.addEventListener("paste", function (e) {
      const items = (e.clipboardData && e.clipboardData.items) || [];
      for (let i = 0; i < items.length; i += 1) {
        if (items[i].type && items[i].type.startsWith("image/")) {
          const file = items[i].getAsFile();
          if (file) {
            e.preventDefault();
            setReferenceImage(file);
            return;
          }
        }
      }
    });

    [els.generateForm, els.pageCreate].forEach(function (dropTarget) {
      if (!dropTarget) return;
      dropTarget.addEventListener("dragover", function (e) {
        e.preventDefault();
        els.generateForm.classList.add("drag-over");
      });

      dropTarget.addEventListener("dragleave", function (e) {
        if (e.target === dropTarget) {
          els.generateForm.classList.remove("drag-over");
        }
      });

      dropTarget.addEventListener("drop", function (e) {
        e.preventDefault();
        els.generateForm.classList.remove("drag-over");
        const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (file) {
          setReferenceImage(file);
        }
      });
    });

    els.generateForm.addEventListener("submit", submitGenerate);

    els.gallerySearch.addEventListener("input", renderGallery);
    els.galleryFilters.forEach(function (pill) {
      pill.addEventListener("click", function () {
        state.galleryFilter = pill.dataset.filter || "all";
        els.galleryFilters.forEach(function (p) {
          p.classList.toggle("active", p === pill);
        });
        renderGallery();
      });
    });

    if (els.helpQuickBtns) {
      els.helpQuickBtns.addEventListener("click", function (e) {
        const btn = e.target.closest(".help-quick-btn");
        if (!btn) return;
        const q = (btn.dataset.question || btn.textContent || "").trim();
        if (!q) return;
        els.helpInput.value = q;
        els.helpForm.requestSubmit();
      });
    }

    if (els.helpLoadBtn) {
      els.helpLoadBtn.addEventListener("click", loadHelpModel);
    }
    els.helpForm.addEventListener("submit", submitHelpQuestion);

    if (els.ragBrowseBtn && els.ragDocFile) {
      els.ragBrowseBtn.addEventListener("click", function () {
        els.ragDocFile.click();
      });
    }
    if (els.ragDropzone && els.ragDocFile) {
      els.ragDropzone.addEventListener("click", function () {
        els.ragDocFile.click();
      });
      els.ragDropzone.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          els.ragDocFile.click();
        }
      });
      els.ragDropzone.addEventListener("dragover", function (e) {
        e.preventDefault();
        els.ragDropzone.classList.add("drag-over");
      });
      els.ragDropzone.addEventListener("dragleave", function (e) {
        if (e.target === els.ragDropzone) {
          els.ragDropzone.classList.remove("drag-over");
        }
      });
      els.ragDropzone.addEventListener("drop", function (e) {
        e.preventDefault();
        els.ragDropzone.classList.remove("drag-over");
        const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (file) {
          setRagSelectedFile(file);
        }
      });
    }
    if (els.ragDocFile) {
      els.ragDocFile.addEventListener("change", function () {
        const file = els.ragDocFile.files && els.ragDocFile.files[0];
        setRagSelectedFile(file || null);
      });
    }
    if (els.ragFileClear) {
      els.ragFileClear.addEventListener("click", clearRagSelectedFile);
    }

    els.adminRagForm.addEventListener("submit", submitAdminDoc);

    els.modalClose.addEventListener("click", closeModal);
    if (els.modalCopyBtn) {
      els.modalCopyBtn.addEventListener("click", function () {
        copyPromptText(els.modalPrompt.textContent || "", els.modalCopyBtn, "Copy prompt");
      });
    }
    els.imageModal.addEventListener("click", function (e) {
      if (e.target === els.imageModal) {
        closeModal();
      }
    });

    els.modalRefBtn.addEventListener("click", async function () {
      if (!state.modalItem || isVideoItem(state.modalItem)) return;
      const item = state.modalItem;
      try {
        const res = await fetch("/outputs/" + encodeURIComponent(item.file), {
          headers: authHeaders(),
          credentials: "same-origin"
        });
        if (!res.ok) return;
        const blob = await res.blob();
        const file = new File([blob], item.file || "reference.png", { type: blob.type || "image/png" });
        closeModal();
        setRoute("create");
        setReferenceImage(file);
        els.promptInput.focus();
      } catch (_err) {
        showNotice(els.galleryError, "Could not load image as reference.");
      }
    });

    els.modalReuseBtn.addEventListener("click", function () {
      if (!state.modalItem) return;
      const p = state.modalItem.prompt || "";
      const m = isVideoItem(state.modalItem) ? "video" : "photo";
      closeModal();
      setRoute("create");
      setMediaType(m);
      els.promptInput.value = p;
      autoResizeTextarea();
      updateGenerateAvailability();
      els.promptInput.focus();
    });

    els.modalDeleteBtn.addEventListener("click", async function () {
      if (!state.modalItem) return;
      if (!state.modalDeleteConfirm) {
        state.modalDeleteConfirm = true;
        els.modalDeleteBtn.textContent = "Confirm delete";
        els.modalDeleteBtn.classList.add("btn-confirm");
        return;
      }
      els.modalDeleteBtn.disabled = true;
      await deleteImageByFile(state.modalItem.file);
    });

    window.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        if (!els.imageModal.hidden) {
          closeModal();
        } else {
          closeMobileSidebar();
        }
      }
    });
  }

  function applyTheme(theme) {
    const next = theme === "white" ? "white" : "black";
    state.theme = next;
    document.documentElement.dataset.theme = next;
    localStorage.setItem("studio_theme", next);
    const label = next === "white" ? "Black theme" : "White theme";
    [els.themeToggleBtn, els.authThemeBtn].forEach(function (btn) {
      if (!btn) return;
      const span = btn.querySelector(".theme-label");
      if (span) span.textContent = label;
      btn.setAttribute("aria-pressed", String(next === "white"));
    });
  }

  function toggleTheme() {
    applyTheme(state.theme === "white" ? "black" : "white");
  }

  function applySidebarCollapsed(collapsed) {
    state.sidebarCollapsed = Boolean(collapsed);
    if (els.workspaceShell) {
      els.workspaceShell.classList.toggle("sidebar-collapsed", state.sidebarCollapsed);
    }
    if (els.sidebarToggleBtn) {
      els.sidebarToggleBtn.setAttribute("aria-expanded", String(!state.sidebarCollapsed));
      els.sidebarToggleBtn.setAttribute("aria-label", state.sidebarCollapsed ? "Show sidebar" : "Hide sidebar");
      els.sidebarToggleBtn.title = state.sidebarCollapsed ? "Show sidebar" : "Hide sidebar (full screen)";
    }
  }

  function toggleSidebar() {
    applySidebarCollapsed(!state.sidebarCollapsed);
  }

  applyTheme(state.theme);
  applySidebarCollapsed(false);
  setMediaType("photo");
  bindEvents();
  checkSession();
})();
