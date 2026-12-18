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
    mediaType: "photo",      // "photo" | "video" | "i2v"
    videoFrames: 49,         // valid LTX-Video 8n+1 frame count
    hrNotice: "If any model is not working or you face a problem, please reach out to HR.",
    sharpVideoPrompt: "Cinematic smooth tracking shot of glowing neon reflections on rain-slicked city streets at night, crisp textures, dynamic lighting",
    autoVideoPromptApplied: false,
    selectedFaqId: null,
    galleryFilter: "all",    // "all" | "photo" | "video"
    theme: localStorage.getItem("studio_theme") === "white" ? "white" : "black",
    history: [],
    prompts: [],
    referenceFile: null,
    referencePreviewUrl: "",
    sourceImageId: "",
    sourceImageUrl: "",
    sourceImageDesc: "",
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
    navGallery: document.getElementById("nav-gallery"),
    navAssistant: document.getElementById("nav-assistant"),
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
    pageGallery: document.getElementById("page-gallery"),

    preflightWrap: document.getElementById("preflight-wrap"),
    preflightBanner: document.getElementById("preflight-banner"),
    preflightHrNote: document.getElementById("preflight-hr-note"),
    createFeed: document.getElementById("create-feed"),
    emptyStage: document.getElementById("empty-stage"),
    starterPrompts: document.getElementById("starter-prompts"),

    queueStrip: document.getElementById("queue-strip"),
    queueTitle: document.getElementById("queue-title"),
    queueList: document.getElementById("queue-list"),
    generateError: document.getElementById("generate-error"),
    errorHrNote: document.getElementById("error-hr-note"),
    generateForm: document.getElementById("generate-form"),
    refPreviewRow: document.getElementById("ref-preview-row"),
    refThumb: document.getElementById("ref-thumb"),
    refName: document.getElementById("ref-name"),
    refHint: document.getElementById("ref-hint"),
    refClearBtn: document.getElementById("ref-clear-btn"),
    refFileInput: document.getElementById("ref-file-input"),
    attachBtn: document.getElementById("attach-btn"),
    mediaToggle: document.getElementById("media-toggle"),
    mediaPhotoBtn: document.getElementById("media-photo-btn"),
    mediaI2iBtn: document.getElementById("media-i2i-btn"),
    mediaVideoBtn: document.getElementById("media-video-btn"),
    mediaI2vBtn: document.getElementById("media-i2v-btn"),
    imageOptionsControls: document.getElementById("image-options-controls"),
    imageRatioSelect: document.getElementById("image-ratio-select"),
    imageStepsSelect: document.getElementById("image-steps-select"),
    videoLengthControls: document.getElementById("video-length-controls"),
    durationToggle: document.getElementById("duration-toggle"),
    durationButtons: document.querySelectorAll(".duration-btn"),
    videoResSelect: document.getElementById("video-res-select"),
    videoStepsSelect: document.getElementById("video-steps-select"),
    videoStyleSelect: document.getElementById("video-style-select"),
    videoCameraSelect: document.getElementById("video-camera-select"),
    videoFitSelect: document.getElementById("video-fit-select"),
    videoEnhancerToggle: document.getElementById("video-enhancer-toggle"),
    sharpVideoPromptBtn: document.getElementById("sharp-video-prompt-btn"),
    i2vExtraPanel: document.getElementById("i2v-extra-panel"),
    i2vDescRow: document.getElementById("i2v-desc-row"),
    i2vImageDesc: document.getElementById("i2v-image-desc"),
    motionPresets: document.getElementById("motion-presets"),
    promptInput: document.getElementById("prompt-input"),
    clearPromptBtn: document.getElementById("clear-prompt-btn"),
    generateBtn: document.getElementById("generate-btn"),

    gallerySearch: document.getElementById("gallery-search"),
    galleryFilters: document.querySelectorAll(".filter-pill"),
    galleryCount: document.getElementById("gallery-count"),
    galleryError: document.getElementById("gallery-error"),
    galleryEmpty: document.getElementById("gallery-empty"),
    galleryGrid: document.getElementById("gallery-grid"),

    imageModal: document.getElementById("image-modal"),
    modalTitle: document.getElementById("modal-title"),
    modalPrompt: document.getElementById("modal-prompt"),
    modalCopyBtn: document.getElementById("modal-copy-btn"),
    modalImage: document.getElementById("modal-image"),
    modalVideo: document.getElementById("modal-video"),
    modalNoMedia: document.getElementById("modal-no-media"),
    modalClose: document.getElementById("modal-close"),
    modalMakeVideoBtn: document.getElementById("modal-make-video-btn"),
    modalRefBtn: document.getElementById("modal-ref-btn"),
    modalReuseBtn: document.getElementById("modal-reuse-btn"),
    modalDownloadBtn: document.getElementById("modal-download-btn"),
    modalDeleteBtn: document.getElementById("modal-delete-btn"),

    assistantModal: document.getElementById("assistant-modal"),
    assistantClose: document.getElementById("assistant-close"),
    assistantSelectedLabel: document.getElementById("assistant-selected-label"),
    assistantSelectedQ: document.getElementById("assistant-selected-q"),
    assistantAskBtn: document.getElementById("assistant-ask-btn"),
    assistantFaqList: document.getElementById("assistant-faq-list"),
    assistantAnswerCat: document.getElementById("assistant-answer-cat"),
    assistantAnswerQ: document.getElementById("assistant-answer-q"),
    assistantAnswerText: document.getElementById("assistant-answer-text"),
    assistantHrText: document.getElementById("assistant-hr-text")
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
      if (el === els.generateError && els.errorHrNote) {
        els.errorHrNote.hidden = true;
        els.errorHrNote.textContent = "";
      }
      return;
    }
    el.textContent = message;
    el.hidden = false;
    if (el === els.generateError && els.errorHrNote) {
      els.errorHrNote.textContent = state.hrNotice;
      els.errorHrNote.hidden = false;
    }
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
    const f = String(item && item.file || "").toLowerCase();
    return item.media_type === "video" || item.type === "video" || f.endsWith(".mp4") || f.endsWith(".webm");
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
    state.autoVideoPromptApplied = false;
    state.selectedFaqId = null;
    setMediaType("photo");
    setVideoFrames(49);
    localStorage.removeItem("auth_token");
    stopStatusPolling();
    stopJobPolling();
    closeModal();
    closeAssistantModal();
    renderAuthView();
  }

  function applySharpVideoPrompt(selectDefaultFrames) {
    if (!els.promptInput) return;
    if (state.mediaType !== "video" && state.mediaType !== "i2v") {
      setMediaType("video");
    }
    if (selectDefaultFrames) {
      setVideoFrames(49);
    }
    els.promptInput.value = state.sharpVideoPrompt;
    state.autoVideoPromptApplied = true;
    autoResizeTextarea();
    updateGenerateAvailability();
    els.promptInput.focus();
  }

  function setVideoFrames(frames) {
    const parsed = parseInt(frames, 10);
    const allowed = [25, 49, 65, 81, 97];
    const next = allowed.indexOf(parsed) !== -1 ? parsed : 49;
    state.videoFrames = next;
    els.durationButtons.forEach(function (btn) {
      const active = parseInt(btn.dataset.frames, 10) === next;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }

  function setMediaType(type) {
    const nextType = (type === "video" || type === "i2v" || type === "i2i") ? type : "photo";
    const prevType = state.mediaType;
    state.mediaType = nextType;
    els.mediaPhotoBtn.classList.toggle("active", nextType === "photo");
    if (els.mediaI2iBtn) {
      els.mediaI2iBtn.classList.toggle("active", nextType === "i2i");
      els.mediaI2iBtn.setAttribute("aria-pressed", String(nextType === "i2i"));
    }
    els.mediaVideoBtn.classList.toggle("active", nextType === "video");
    if (els.mediaI2vBtn) {
      els.mediaI2vBtn.classList.toggle("active", nextType === "i2v");
      els.mediaI2vBtn.setAttribute("aria-pressed", String(nextType === "i2v"));
    }
    els.mediaPhotoBtn.setAttribute("aria-pressed", String(nextType === "photo"));
    els.mediaVideoBtn.setAttribute("aria-pressed", String(nextType === "video"));

    const isAnyVideo = nextType === "video" || nextType === "i2v";
    if (els.imageOptionsControls) {
      els.imageOptionsControls.hidden = isAnyVideo;
    }
    if (els.videoLengthControls) {
      els.videoLengthControls.hidden = !isAnyVideo;
    }
    if (els.videoFitSelect) {
      els.videoFitSelect.hidden = nextType !== "i2v";
    }
    if (els.i2vExtraPanel) {
      els.i2vExtraPanel.hidden = !isAnyVideo;
    }
    if (els.i2vDescRow) {
      els.i2vDescRow.hidden = !(nextType === "i2v" && state.sourceImageDesc);
      if (els.i2vImageDesc) {
        els.i2vImageDesc.textContent = state.sourceImageDesc || "";
      }
    }

    els.mediaToggle.classList.remove("attention");
    els.promptInput.placeholder = nextType === "i2v"
      ? "Describe what should move in the image (e.g., waves and smiles)..."
      : (nextType === "i2i"
        ? "Attach an image (+ button) and describe the edit or style change..."
        : (nextType === "video"
          ? "Describe the video scene, motion, and lighting..."
          : "Describe the photo you want to create..."));

    if (els.promptInput) {
      const curVal = els.promptInput.value.trim();
      if (nextType === "video" && !curVal) {
        els.promptInput.value = state.sharpVideoPrompt;
        state.autoVideoPromptApplied = true;
        autoResizeTextarea();
      } else if (
        nextType !== "video" &&
        prevType === "video" &&
        state.autoVideoPromptApplied &&
        curVal === state.sharpVideoPrompt.trim()
      ) {
        els.promptInput.value = "";
        state.autoVideoPromptApplied = false;
        autoResizeTextarea();
      }
    }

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

  function setReferenceImage(file) {
    if (!file || !file.type || !file.type.startsWith("image/")) {
      showNotice(els.generateError, "Please select a valid image file.");
      return;
    }
    clearReferenceImage();
    state.referenceFile = file;
    state.referencePreviewUrl = URL.createObjectURL(file);

    els.refThumb.src = state.referencePreviewUrl;
    els.refName.textContent = file.name || "Reference photo";
    els.refHint.textContent = state.mediaType === "i2v"
      ? "Source photo attached — describe motion and generate video"
      : "Reference photo attached — describe your prompt or generate";
    els.refPreviewRow.hidden = false;
    showNotice(els.generateError, "");
    updateGenerateAvailability();
  }

  function makeVideoFromImage(item) {
    if (!item || !item.file) return;
    closeModal();
    clearReferenceImage();
    state.sourceImageId = item.id || item.image_id || item.file;
    state.sourceImageUrl = "/outputs/" + encodeURIComponent(item.file);
    state.sourceImageDesc = item.user_prompt || item.prompt || "";
    state.autoVideoPromptApplied = false;

    els.refThumb.src = state.sourceImageUrl;
    els.refName.textContent = item.file;
    els.refHint.textContent = "Generated image selected for Image-to-Video (no re-upload needed)";
    els.refPreviewRow.hidden = false;

    setRoute("create");
    setMediaType("i2v");
    if (!els.promptInput.value.trim()) {
      els.promptInput.value = "";
    }
    autoResizeTextarea();
    updateGenerateAvailability();
    els.promptInput.focus();
  }

  function clearReferenceImage() {
    if (state.referencePreviewUrl) {
      URL.revokeObjectURL(state.referencePreviewUrl);
    }
    state.referenceFile = null;
    state.referencePreviewUrl = "";
    state.sourceImageId = "";
    state.sourceImageUrl = "";
    state.sourceImageDesc = "";
    els.refThumb.src = "";
    els.refFileInput.value = "";
    els.refPreviewRow.hidden = true;
    if (els.i2vDescRow) {
      els.i2vDescRow.hidden = true;
    }
    if (els.i2vImageDesc) {
      els.i2vImageDesc.textContent = "";
    }
    updateGenerateAvailability();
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

    if (!window.location.hash || window.location.hash === "#/") {
      window.location.hash = "#/create";
    }

    syncRoute();
    startStatusPolling();
    loadWorkspaceData();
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
      window.location.hash = "#/create";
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
    const target = route === "gallery" ? "gallery" : "create";
    window.location.hash = "#/" + target;
  }

  function syncRoute() {
    if (!state.loggedIn) return;
    const raw = window.location.hash.replace(/^#\/?/, "");
    const route = raw === "gallery" ? "gallery" : "create";
    state.route = route;

    els.pageCreate.hidden = route !== "create";
    els.pageGallery.hidden = route !== "gallery";

    els.navCreate.classList.toggle("active", route === "create");
    els.navGallery.classList.toggle("active", route === "gallery");

    if (els.pageHeading) {
      els.pageHeading.textContent = "";
      els.pageHeading.hidden = true;
    }

    if (route === "gallery") {
      showNotice(els.galleryError, "");
      renderGallery();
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
    const hasImage = Boolean(state.referenceFile || state.sourceImageId);
    if (els.clearPromptBtn) {
      els.clearPromptBtn.hidden = !rawVal.length;
    }
    if (state.referenceFile) {
      els.refHint.textContent = state.mediaType === "i2v"
        ? "Source photo attached — describe motion and generate video"
        : (state.mediaType === "i2i"
          ? "Input image attached — describe the Image-to-Image edit"
          : "Reference photo attached — describe your prompt or generate");
    }
    if (state.mediaType === "i2v") {
      els.generateBtn.disabled = !(hasImage && (hasText || Boolean(state.sourceImageDesc)));
    } else if (state.mediaType === "i2i") {
      els.generateBtn.disabled = !(hasImage && hasText);
    } else {
      els.generateBtn.disabled = (!hasText && !hasImage);
    }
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
      if (data.hr_notice) {
        state.hrNotice = data.hr_notice;
        if (els.assistantHrText) {
          els.assistantHrText.textContent = data.hr_notice;
        }
      }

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
        if (els.preflightHrNote) {
          els.preflightHrNote.textContent = state.hrNotice;
          els.preflightHrNote.hidden = false;
        }
      } else {
        els.preflightWrap.hidden = true;
        els.preflightBanner.textContent = "";
        if (els.preflightHrNote) {
          els.preflightHrNote.textContent = "";
          els.preflightHrNote.hidden = true;
        }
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
    mediaBadge.textContent = vidFlag
      ? (item.source_image_id ? "Video · From image" : "Video")
      : "Photo";

    const topRight = document.createElement("div");
    topRight.className = "feed-card-topright";

    const metaSpan = document.createElement("span");
    metaSpan.className = "feed-time-label";
    const timeStr = item.time ? new Date(item.time * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "Ready";
    const dimPart = item.width && item.height ? item.width + "×" + item.height + " · " : "";
    const durPart = vidFlag && item.duration_sec ? item.duration_sec + "s · " : "";
    const vramPart = item.peak_vram_mb ? Math.round(item.peak_vram_mb) + "MB · " : "";
    metaSpan.textContent = dimPart + durPart + vramPart + timeStr;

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

    if (!vidFlag) {
      const makeVidBtn = document.createElement("button");
      makeVidBtn.type = "button";
      makeVidBtn.className = "btn btn-outline btn-sm";
      makeVidBtn.textContent = "Make Video from this Image";
      makeVidBtn.addEventListener("click", function () {
        makeVideoFromImage(item);
      });
      right.appendChild(makeVidBtn);
    }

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

  function isJobActive(job) {
    if (!job) return false;
    return ["queued", "loading_model", "generating", "saving", "running"].indexOf(job.status) !== -1;
  }

  function isJobDone(job) {
    return job && (job.status === "done" || job.status === "completed");
  }

  function isJobFailed(job) {
    return job && (job.status === "failed" || job.status === "error");
  }

  function isJobCancelled(job) {
    return job && (job.status === "cancelled" || job.status === "stopped");
  }

  function formatJobStatusText(job) {
    if (!job) return "";
    if (job.cancel_note) return job.cancel_note;
    if (job.status_text) {
      return job.elapsed_sec ? job.status_text + " (" + job.elapsed_sec + "s)" : job.status_text;
    }
    if (job.status === "queued") {
      return "Queued #" + (job.queue_position || 1) + " — waiting...";
    }
    return "Generating... (" + (job.elapsed_sec || 0) + "s)";
  }

  async function stopJobById(jobId, editMode, overrideMediaType) {
    try {
      const res = await fetch("/api/jobs/" + encodeURIComponent(jobId) + "/cancel", {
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
        const jtype = job.job_type || "";
        const nextType = overrideMediaType || (
          jtype === "image-to-video" ? "i2v" : ((jtype === "text-to-video" || job.media_type === "video") ? "video" : "photo")
        );
        state.autoVideoPromptApplied = false;
        els.promptInput.value = (job.prompt === "Reference photo" || job.prompt === "Reference image") ? "" : (job.prompt || "");
        setMediaType(nextType);
        autoResizeTextarea();
        updateGenerateAvailability();
        els.promptInput.focus();
      }
      await pollJobsOnce();
    } catch (_err) {
      showNotice(els.generateError, "Could not cancel generation job.");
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
    const activeJobs = state.jobs.filter(isJobActive);

    // Keep a single Cancel button on the inline pending card when only 1 job is active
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
      const typeLabel = (job.job_type && job.job_type.indexOf("video") !== -1) || job.media_type === "video" ? "Video" : "Image";
      badge.textContent = job.status === "queued"
        ? "Queued #" + (job.queue_position || 1) + " · " + typeLabel
        : (job.progress || 0) + "% · " + typeLabel;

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
      stopBtn.textContent = "Cancel";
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
    const activeIds = new Set(state.jobs.filter(isJobActive).map(function (j) { return j.id; }));

    Array.from(els.createFeed.querySelectorAll(".pending-job-card")).forEach(function (card) {
      const jid = card.dataset.jobId;
      if (!activeIds.has(jid)) {
        card.remove();
        return;
      }
      const job = state.jobs.find(function (j) { return j.id === jid; });
      const statusEl = card.querySelector(".pending-status-text");
      const barEl = card.querySelector(".job-progress-bar");
      if (job && statusEl) {
        statusEl.textContent = formatJobStatusText(job);
      }
      if (job && barEl) {
        barEl.style.width = Math.max(0, Math.min(100, Number(job.progress || 0))) + "%";
      }
    });

    let finishedAny = false;
    state.jobs.forEach(function (job) {
      if (state.completedJobIds.has(job.id)) return;
      if (isJobDone(job) && job.result) {
        state.completedJobIds.add(job.id);
        finishedAny = true;
        appendFeedItem(job.result, job._refDataUrl || "");
      } else if (isJobFailed(job)) {
        state.completedJobIds.add(job.id);
        showNotice(els.generateError, job.error || "Generation failed.");
        appendStatusFeedCard("Generation failed", job.error || "Model did not return an output.", job);
      } else if (isJobCancelled(job)) {
        state.completedJobIds.add(job.id);
        appendStatusFeedCard("Generation cancelled", "Cancelled \"" + (job.prompt || "prompt") + "\".", job);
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
      const activeTracked = state.jobs.filter(isJobActive);
      const prevRefs = {};
      state.jobs.forEach(function (j) {
        if (j._refDataUrl) prevRefs[j.id] = j._refDataUrl;
      });

      if (activeTracked.length > 0) {
        const updated = await Promise.all(activeTracked.map(async function (tracked) {
          const r = await fetch("/api/jobs/" + encodeURIComponent(tracked.id), {
            headers: authHeaders(),
            credentials: "same-origin"
          });
          if (r.status === 401) return { _unauth: true };
          if (!r.ok) return tracked;
          const j = await r.json();
          if (prevRefs[j.id]) j._refDataUrl = prevRefs[j.id];
          return j;
        }));
        if (updated.some(function (u) { return u && u._unauth; })) {
          clearSession();
          return;
        }
        const byId = {};
        updated.forEach(function (u) { if (u && u.id) byId[u.id] = u; });
        state.jobs = state.jobs.map(function (j) { return byId[j.id] || j; });
      } else {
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
        state.jobs = (Array.isArray(serverJobs) ? serverJobs : []).map(function (j) {
          if (prevRefs[j.id]) j._refDataUrl = prevRefs[j.id];
          return j;
        });
      }

      renderQueueStrip();
      syncPendingFeedItems();

      if (!state.jobs.some(isJobActive)) {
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

    const isAnyVid = (job.job_type && job.job_type.indexOf("video") !== -1) || job.media_type === "video";
    const statusText = document.createElement("div");
    statusText.className = "ai-loader-label pending-status-text";
    statusText.textContent = formatJobStatusText(job);

    const progressWrap = document.createElement("div");
    progressWrap.className = "job-progress-wrap";
    const progressBar = document.createElement("div");
    progressBar.className = "job-progress-bar";
    progressBar.style.width = Math.max(0, Math.min(100, Number(job.progress || 0))) + "%";
    progressWrap.appendChild(progressBar);

    const subText = document.createElement("div");
    subText.className = "ai-loader-sub";
    subText.textContent = isAnyVid
      ? "Generating real video with Lightricks/LTX-Video"
      : "Crafting image with FLUX.2 Klein";

    loaderStage.appendChild(orbWrap);
    loaderStage.appendChild(statusText);
    loaderStage.appendChild(progressWrap);
    loaderStage.appendChild(subText);
    card.appendChild(loaderStage);

    const genBox = document.createElement("div");
    genBox.className = "generating-box";

    const right = document.createElement("div");
    right.className = "generating-actions";

    const switchTarget = isAnyVid ? "photo" : "video";
    const switchBtn = document.createElement("button");
    switchBtn.type = "button";
    switchBtn.className = "btn btn-outline btn-sm";
    switchBtn.textContent = switchTarget === "photo" ? "Switch to Image" : "Switch to Video";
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
    stopBtn.textContent = "Cancel";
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
      showNotice(els.generateError, "Choose a mode first before generating.");
      els.mediaToggle.classList.add("attention");
      return;
    }

    const prompt = els.promptInput.value.trim();
    const refFile = state.referenceFile;
    const sourceImageId = state.sourceImageId;
    const sourceImageUrl = state.sourceImageUrl;
    const sourceImageDesc = state.sourceImageDesc;
    const chosenMedia = state.mediaType;

    if (chosenMedia === "i2v" && !refFile && !sourceImageId) {
      showNotice(els.generateError, "Upload a photo or click 'Make Video from this Image' on an existing image first.");
      return;
    }
    if (chosenMedia === "i2i" && !refFile && !sourceImageId) {
      showNotice(els.generateError, "Attach an input photo (+ button) for Image-to-Image generation.");
      return;
    }
    if (!prompt && !refFile && !(chosenMedia === "i2v" && sourceImageId)) {
      showNotice(els.generateError, "Write a prompt or attach a reference photo first.");
      return;
    }

    if ((chosenMedia === "photo" || chosenMedia === "i2i") && !state.canRunFlux && state.preflightError) {
      showNotice(els.generateError, state.preflightError);
      return;
    }

    const refDataUrl = refFile ? await fileToDataUrl(refFile) : sourceImageUrl;

    const resVal = (els.videoResSelect && els.videoResSelect.value) || "512x320";
    const resParts = resVal.split("x");
    const vidW = parseInt(resParts[0], 10) || 512;
    const vidH = parseInt(resParts[1], 10) || 320;
    const vidFrames = state.videoFrames || 49;
    const vidSteps = parseInt((els.videoStepsSelect && els.videoStepsSelect.value) || "8", 10) || 8;
    const vidStyle = (els.videoStyleSelect && els.videoStyleSelect.value) || "Realistic";
    const vidCamera = (els.videoCameraSelect && els.videoCameraSelect.value) || "static";
    const vidFit = (els.videoFitSelect && els.videoFitSelect.value) || "center_crop";
    const vidEnhancer = els.videoEnhancerToggle ? els.videoEnhancerToggle.checked : true;
    const imgRatioRaw = (els.imageRatioSelect && els.imageRatioSelect.value) || "auto";
    const imgFixedPx = (imgRatioRaw === "512" || imgRatioRaw === "768") ? parseInt(imgRatioRaw, 10) : null;
    const imgRatio = imgFixedPx ? "1:1" : imgRatioRaw;
    const imgSteps = parseInt((els.imageStepsSelect && els.imageStepsSelect.value) || "4", 10) || 4;

    showNotice(els.generateError, "");
    els.promptInput.value = "";
    autoResizeTextarea();
    clearReferenceImage();
    updateGenerateAvailability();

    try {
      let res;
      if (chosenMedia === "i2v") {
        if (refFile) {
          const formData = new FormData();
          formData.append("image", refFile, refFile.name || "reference.png");
          formData.append("prompt", prompt);
          formData.append("width", String(vidW));
          formData.append("height", String(vidH));
          formData.append("num_frames", String(vidFrames));
          formData.append("steps", String(vidSteps));
          formData.append("round_dims", "1");
          formData.append("style", vidStyle);
          formData.append("camera", vidCamera);
          formData.append("fit_mode", vidFit);
          formData.append("use_enhancer", vidEnhancer ? "1" : "0");
          res = await fetch("/api/generate/image-to-video", {
            method: "POST",
            headers: authHeaders(),
            credentials: "same-origin",
            body: formData
          });
        } else {
          res = await fetch("/api/generate/image-to-video", {
            method: "POST",
            headers: authHeaders({ "Content-Type": "application/json" }),
            credentials: "same-origin",
            body: JSON.stringify({
              source_image_id: sourceImageId,
              image_description: sourceImageDesc,
              prompt: prompt,
              width: vidW,
              height: vidH,
              num_frames: vidFrames,
              steps: vidSteps,
              round_dims: true,
              style: vidStyle,
              camera: vidCamera,
              fit_mode: vidFit,
              use_enhancer: vidEnhancer
            })
          });
        }
      } else if (chosenMedia === "video") {
        res = await fetch("/api/generate/text-to-video", {
          method: "POST",
          headers: authHeaders({ "Content-Type": "application/json" }),
          credentials: "same-origin",
          body: JSON.stringify({
            prompt: prompt,
            width: vidW,
            height: vidH,
            num_frames: vidFrames,
            steps: vidSteps,
            round_dims: true,
            style: vidStyle,
            camera: vidCamera,
            use_enhancer: vidEnhancer
          })
        });
      } else if (chosenMedia === "i2i" || refFile) {
        if (refFile) {
          const formData = new FormData();
          formData.append("image", refFile, refFile.name || "reference.png");
          formData.append("prompt", prompt);
          formData.append("aspect_ratio", imgRatio);
          if (imgFixedPx) {
            formData.append("width", String(imgFixedPx));
            formData.append("height", String(imgFixedPx));
          }
          formData.append("steps", String(imgSteps));
          res = await fetch("/api/generate/image-to-image", {
            method: "POST",
            headers: authHeaders(),
            credentials: "same-origin",
            body: formData
          });
        } else {
          res = await fetch("/api/generate/image-to-image", {
            method: "POST",
            headers: authHeaders({ "Content-Type": "application/json" }),
            credentials: "same-origin",
            body: JSON.stringify({
              source_image_id: sourceImageId,
              prompt: prompt,
              aspect_ratio: imgRatio,
              width: imgFixedPx || undefined,
              height: imgFixedPx || undefined,
              steps: imgSteps
            })
          });
        }
      } else {
        res = await fetch("/api/generate/text-to-image", {
          method: "POST",
          headers: authHeaders({ "Content-Type": "application/json" }),
          credentials: "same-origin",
          body: JSON.stringify({
            prompt: prompt,
            aspect_ratio: imgRatio,
            width: imgFixedPx || undefined,
            height: imgFixedPx || undefined,
            steps: imgSteps
          })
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
      typeBadge.textContent = vid ? (item.source_image_id ? "Video · From image" : "Video") : "Photo";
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

      if (!vid) {
        const makeVidBtn = document.createElement("button");
        makeVidBtn.type = "button";
        makeVidBtn.className = "btn btn-outline btn-sm";
        makeVidBtn.textContent = "Make Video from this Image";
        makeVidBtn.addEventListener("click", function () {
          makeVideoFromImage(item);
        });
        actions.appendChild(makeVidBtn);
      }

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

    if (els.modalMakeVideoBtn) {
      els.modalMakeVideoBtn.hidden = !hasFile || vid;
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

  // ---------------- HELP AGENT (STATIC PREDEFINED Q&A, NO MODEL) ----------------
  const HELP_QA = [
    {
      id: 1,
      category: "STUDIO",
      question: "What is HK DigiVerse AI Studio?",
      answer: "HK DigiVerse AI Studio is a free, unlimited AI creation platform. You can generate high-quality images from sharp, detailed prompts at no cost and with no generation limits. It also lets you create short videos from your prompts, all in one place."
    },
    {
      id: 2,
      category: "IMAGE",
      question: "How can I create a photo?",
      answer: "Enter a clear, detailed, high-quality prompt describing what you want (subject, style, lighting, mood, background). The better your prompt, the better your picture. You can also use tools like ChatGPT or Claude to help write a strong prompt, then paste it here and generate."
    },
    {
      id: 3,
      category: "VIDEO",
      question: "How can I create a video?",
      answer: "Enter your prompt in the video section and generate. A video can be up to approximately 10 seconds long. If you don't select any specific option or setting, the studio automatically uses default settings and generates the video based on your prompt."
    },
    {
      id: 4,
      category: "SUPPORT",
      question: "What if I face a problem while using the application?",
      answer: "If any model is not working or you face any issue while using the application, please contact HR for help."
    }
  ];

  function resetAssistantView() {
    state.selectedFaqId = null;
    if (els.assistantSelectedLabel) {
      els.assistantSelectedLabel.textContent = "SELECTED QUESTION";
    }
    if (els.assistantSelectedQ) {
      els.assistantSelectedQ.textContent = "Pick a question to get started.";
    }
    if (els.assistantAskBtn) {
      els.assistantAskBtn.disabled = true;
    }
    if (els.assistantAnswerCat) {
      els.assistantAnswerCat.textContent = "ANSWER";
    }
    if (els.assistantAnswerQ) {
      els.assistantAnswerQ.textContent = "Pick a question to get started.";
    }
    if (els.assistantAnswerText) {
      els.assistantAnswerText.textContent = "Select a question below and click Send to view the answer.";
    }
    renderAssistantFaqs();
  }

  function selectAssistantQuestion(faqId) {
    const item = HELP_QA.find(function (q) { return q.id === faqId; });
    if (!item) return;
    state.selectedFaqId = item.id;
    if (els.assistantSelectedLabel) {
      els.assistantSelectedLabel.textContent = "QUESTION " + item.id + " · " + item.category;
    }
    if (els.assistantSelectedQ) {
      els.assistantSelectedQ.textContent = item.question;
    }
    if (els.assistantAskBtn) {
      els.assistantAskBtn.disabled = false;
    }
    renderAssistantFaqs();
  }

  function sendSelectedAssistantQuestion() {
    if (state.selectedFaqId === null) return;
    const item = HELP_QA.find(function (q) { return q.id === state.selectedFaqId; });
    if (!item) return;
    if (els.assistantAnswerCat) {
      els.assistantAnswerCat.textContent = "QUESTION " + item.id + " · " + item.category;
    }
    if (els.assistantAnswerQ) {
      els.assistantAnswerQ.textContent = item.question;
    }
    if (els.assistantAnswerText) {
      els.assistantAnswerText.textContent = item.answer;
    }
  }

  function renderAssistantFaqs() {
    if (!els.assistantFaqList) return;
    els.assistantFaqList.textContent = "";
    HELP_QA.forEach(function (faq) {
      const btn = document.createElement("button");
      btn.type = "button";
      const active = faq.id === state.selectedFaqId;
      btn.className = "assistant-faq-btn" + (active ? " active" : "");
      btn.dataset.faqId = String(faq.id);
      btn.setAttribute("aria-pressed", String(active));

      const cat = document.createElement("span");
      cat.className = "assistant-faq-cat";
      cat.textContent = "QUESTION " + faq.id + " · " + faq.category;

      const q = document.createElement("span");
      q.textContent = faq.question;

      btn.appendChild(cat);
      btn.appendChild(q);
      btn.addEventListener("click", function () {
        selectAssistantQuestion(faq.id);
      });
      els.assistantFaqList.appendChild(btn);
    });
  }

  function openAssistantModal() {
    if (!els.assistantModal) return;
    if (els.assistantHrText) {
      els.assistantHrText.textContent = state.hrNotice;
    }
    resetAssistantView();
    els.assistantModal.hidden = false;
  }

  function closeAssistantModal() {
    if (els.assistantModal) {
      els.assistantModal.hidden = true;
    }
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
    els.navGallery.addEventListener("click", function () { setRoute("gallery"); });
    if (els.navAssistant) {
      els.navAssistant.addEventListener("click", function () {
        closeMobileSidebar();
        openAssistantModal();
      });
    }

    els.mediaPhotoBtn.addEventListener("click", function () { setMediaType("photo"); });
    if (els.mediaI2iBtn) {
      els.mediaI2iBtn.addEventListener("click", function () { setMediaType("i2i"); });
    }
    els.mediaVideoBtn.addEventListener("click", function () { setMediaType("video"); });
    if (els.mediaI2vBtn) {
      els.mediaI2vBtn.addEventListener("click", function () { setMediaType("i2v"); });
    }
    els.durationButtons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        setVideoFrames(btn.dataset.frames || 49);
      });
    });
    if (els.motionPresets) {
      els.motionPresets.addEventListener("click", function (e) {
        const chip = e.target.closest(".motion-chip");
        if (!chip) return;
        const motion = chip.dataset.motion || "";
        if (!motion) return;
        els.promptInput.value = motion;
        state.autoVideoPromptApplied = false;
        autoResizeTextarea();
        updateGenerateAvailability();
        els.promptInput.focus();
      });
    }
    if (els.sharpVideoPromptBtn) {
      els.sharpVideoPromptBtn.addEventListener("click", function () {
        applySharpVideoPrompt(true);
      });
    }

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
      if (els.promptInput.value.trim() !== state.sharpVideoPrompt.trim()) {
        state.autoVideoPromptApplied = false;
      }
      autoResizeTextarea();
      updateGenerateAvailability();
    });

    if (els.clearPromptBtn) {
      els.clearPromptBtn.addEventListener("click", function () {
        els.promptInput.value = "";
        state.autoVideoPromptApplied = false;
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

    els.refClearBtn.addEventListener("click", clearReferenceImage);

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

    if (els.modalMakeVideoBtn) {
      els.modalMakeVideoBtn.addEventListener("click", function () {
        if (!state.modalItem || isVideoItem(state.modalItem)) return;
        makeVideoFromImage(state.modalItem);
      });
    }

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

    if (els.assistantClose) {
      els.assistantClose.addEventListener("click", closeAssistantModal);
    }
    if (els.assistantModal) {
      els.assistantModal.addEventListener("click", function (e) {
        if (e.target === els.assistantModal) {
          closeAssistantModal();
        }
      });
    }
    if (els.assistantAskBtn) {
      els.assistantAskBtn.addEventListener("click", sendSelectedAssistantQuestion);
    }

    window.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        if (els.assistantModal && !els.assistantModal.hidden) {
          closeAssistantModal();
        } else if (!els.imageModal.hidden) {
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
  resetAssistantView();
  bindEvents();
  checkSession();
})();
