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
    videoDuration: "auto",   // "auto" | "3" | "5" | "8" | "10" (max 10s)
    hrNotice: "If any model is not working or you face a problem, please reach out to HR.",
    sharpVideoPrompt: "Cinematic 10-second smooth tracking shot of glowing neon reflections on rain-slicked city streets at night, crisp textures, dynamic lighting, 16:9",
    autoVideoPromptApplied: false,
    faqs: [],
    activeFaqId: "",
    activeQuickAction: null,
    assistantInputLocked: true,
    assistantTypeTimer: null,
    galleryFilter: "all",    // "all" | "photo" | "video"
    theme: localStorage.getItem("studio_theme") === "white" ? "white" : "black",
    history: [],
    prompts: [],
    referenceFile: null,
    referencePreviewUrl: "",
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
    mediaVideoBtn: document.getElementById("media-video-btn"),
    videoLengthControls: document.getElementById("video-length-controls"),
    durationToggle: document.getElementById("duration-toggle"),
    durationButtons: document.querySelectorAll(".duration-btn"),
    sharpVideoPromptBtn: document.getElementById("sharp-video-prompt-btn"),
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
    modalRefBtn: document.getElementById("modal-ref-btn"),
    modalReuseBtn: document.getElementById("modal-reuse-btn"),
    modalDownloadBtn: document.getElementById("modal-download-btn"),
    modalDeleteBtn: document.getElementById("modal-delete-btn"),

    assistantOpenBtn: document.getElementById("assistant-open-btn"),
    assistantModal: document.getElementById("assistant-modal"),
    assistantClose: document.getElementById("assistant-close"),
    assistantAskForm: document.getElementById("assistant-ask-form"),
    assistantQueryInput: document.getElementById("assistant-query-input"),
    assistantUnlockBtn: document.getElementById("assistant-unlock-btn"),
    assistantFaqList: document.getElementById("assistant-faq-list"),
    assistantAnswerCat: document.getElementById("assistant-answer-cat"),
    assistantAnswerQ: document.getElementById("assistant-answer-q"),
    assistantAnswerText: document.getElementById("assistant-answer-text"),
    assistantAnswerActions: document.getElementById("assistant-answer-actions"),
    assistantQuickActionBtn: document.getElementById("assistant-quick-action-btn"),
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
    state.autoVideoPromptApplied = false;
    state.faqs = [];
    state.activeFaqId = "";
    state.activeQuickAction = null;
    setMediaType("photo");
    setVideoDuration("auto");
    localStorage.removeItem("auth_token");
    stopStatusPolling();
    stopJobPolling();
    closeModal();
    closeAssistantModal();
    renderAuthView();
  }

  function applySharpVideoPrompt(selectDuration10) {
    if (!els.promptInput) return;
    if (state.mediaType !== "video") {
      setMediaType("video");
    }
    if (selectDuration10) {
      setVideoDuration("10");
    }
    els.promptInput.value = state.sharpVideoPrompt;
    state.autoVideoPromptApplied = true;
    autoResizeTextarea();
    updateGenerateAvailability();
    els.promptInput.focus();
  }

  function setVideoDuration(val) {
    const allowed = new Set(["auto", "3", "5", "8", "10"]);
    const next = allowed.has(String(val || "").toLowerCase()) ? String(val).toLowerCase() : "auto";
    state.videoDuration = next;
    els.durationButtons.forEach(function (btn) {
      const active = btn.dataset.duration === next;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }

  function setMediaType(type) {
    const nextType = type === "video" ? "video" : "photo";
    const prevType = state.mediaType;
    state.mediaType = nextType;
    els.mediaPhotoBtn.classList.toggle("active", state.mediaType === "photo");
    els.mediaVideoBtn.classList.toggle("active", state.mediaType === "video");
    els.mediaPhotoBtn.setAttribute("aria-pressed", String(state.mediaType === "photo"));
    els.mediaVideoBtn.setAttribute("aria-pressed", String(state.mediaType === "video"));
    if (els.videoLengthControls) {
      els.videoLengthControls.hidden = state.mediaType !== "video";
    }
    els.mediaToggle.classList.remove("attention");
    els.promptInput.placeholder = state.mediaType === "video"
      ? "Describe the video scene, motion, and lighting (max 10s)..."
      : "Describe the photo you want to create...";

    if (els.promptInput) {
      const curVal = els.promptInput.value.trim();
      if (state.mediaType === "video" && !curVal) {
        els.promptInput.value = state.sharpVideoPrompt;
        state.autoVideoPromptApplied = true;
        autoResizeTextarea();
      } else if (
        state.mediaType === "photo" &&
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
    els.refHint.textContent = "Reference photo attached — describe your prompt or generate";
    els.refPreviewRow.hidden = false;
    showNotice(els.generateError, "");
    updateGenerateAvailability();
  }

  function clearReferenceImage() {
    if (state.referencePreviewUrl) {
      URL.revokeObjectURL(state.referencePreviewUrl);
    }
    state.referenceFile = null;
    state.referencePreviewUrl = "";
    els.refThumb.src = "";
    els.refFileInput.value = "";
    els.refPreviewRow.hidden = true;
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
    const hasImage = Boolean(state.referenceFile);
    if (els.clearPromptBtn) {
      els.clearPromptBtn.hidden = !rawVal.length;
    }
    if (hasImage) {
      els.refHint.textContent = "Reference photo attached — describe your prompt or generate";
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
        state.autoVideoPromptApplied = false;
        els.promptInput.value = (job.prompt === "Reference photo" || job.prompt === "Reference image") ? "" : (job.prompt || "");
        setMediaType(nextType);
        if (nextType === "video" && job.duration_sec) {
          const rounded = String(Math.round(Number(job.duration_sec)));
          if (["3", "5", "8", "10"].indexOf(rounded) !== -1) {
            setVideoDuration(rounded);
          }
        }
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
    const chosenDuration = chosenMedia === "video" ? state.videoDuration : "";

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
        if (chosenMedia === "video" && chosenDuration && chosenDuration !== "auto") {
          formData.append("duration_sec", chosenDuration);
        }
        res = await fetch("/api/jobs", {
          method: "POST",
          headers: authHeaders(),
          credentials: "same-origin",
          body: formData
        });
      } else {
        const payload = { prompt: prompt, media_type: chosenMedia };
        if (chosenMedia === "video" && chosenDuration && chosenDuration !== "auto") {
          payload.duration_sec = Number(chosenDuration);
        }
        res = await fetch("/api/jobs", {
          method: "POST",
          headers: authHeaders({ "Content-Type": "application/json" }),
          credentials: "same-origin",
          body: JSON.stringify(payload)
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

  // ---------------- HELP AGENT (PREDEFINED, NO MODEL) ----------------
  function stopAssistantTyping() {
    if (state.assistantTypeTimer) {
      clearInterval(state.assistantTypeTimer);
      state.assistantTypeTimer = null;
    }
  }

  function setAssistantInputLocked(locked) {
    state.assistantInputLocked = Boolean(locked);
    if (els.assistantQueryInput) {
      els.assistantQueryInput.disabled = state.assistantInputLocked;
      els.assistantQueryInput.placeholder = state.assistantInputLocked
        ? "Select a question below..."
        : "Enter a question to check our database...";
    }
    if (els.assistantUnlockBtn) {
      els.assistantUnlockBtn.textContent = state.assistantInputLocked ? "Type custom" : "Lock input";
      els.assistantUnlockBtn.setAttribute("aria-pressed", String(!state.assistantInputLocked));
    }
  }

  function renderAssistantAnswer(item, animate) {
    if (!item || !els.assistantAnswerText) return;
    stopAssistantTyping();
    state.activeFaqId = item.id || "";
    state.activeQuickAction = item.quick_action || null;

    if (els.assistantAnswerCat) {
      els.assistantAnswerCat.textContent = item.category || "Help";
    }
    if (els.assistantAnswerQ) {
      els.assistantAnswerQ.textContent = item.question || "Help";
    }

    const fullText = item.answer || "";
    if (animate && fullText) {
      const tokens = fullText.split(/(\s+)/);
      let idx = 0;
      els.assistantAnswerText.textContent = "";
      state.assistantTypeTimer = setInterval(function () {
        idx = Math.min(tokens.length, idx + 4);
        els.assistantAnswerText.textContent = tokens.slice(0, idx).join("");
        if (idx >= tokens.length) {
          stopAssistantTyping();
        }
      }, 18);
    } else {
      els.assistantAnswerText.textContent = fullText;
    }

    if (els.assistantAnswerActions && els.assistantQuickActionBtn) {
      if (state.activeQuickAction && state.activeQuickAction.prompt) {
        els.assistantQuickActionBtn.textContent = state.activeQuickAction.label || "Try prompt";
        els.assistantAnswerActions.hidden = false;
      } else {
        els.assistantAnswerActions.hidden = true;
      }
    }

    if (els.assistantFaqList) {
      els.assistantFaqList.querySelectorAll(".assistant-faq-btn").forEach(function (btn) {
        const active = btn.dataset.faqId === state.activeFaqId;
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-current", active ? "true" : "false");
      });
    }
  }

  function renderAssistantFaqs() {
    if (!els.assistantFaqList) return;
    els.assistantFaqList.textContent = "";
    state.faqs.forEach(function (faq) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "assistant-faq-btn" + (faq.id === state.activeFaqId ? " active" : "");
      btn.dataset.faqId = faq.id;

      const cat = document.createElement("span");
      cat.className = "assistant-faq-cat";
      cat.textContent = faq.category || "Help";

      const q = document.createElement("span");
      q.textContent = faq.question || "";

      btn.appendChild(cat);
      btn.appendChild(q);
      btn.addEventListener("click", function () {
        setAssistantInputLocked(true);
        if (els.assistantQueryInput) {
          els.assistantQueryInput.value = faq.question || "";
        }
        askAssistant({ id: faq.id }, true);
      });
      els.assistantFaqList.appendChild(btn);
    });
  }

  async function loadAssistantFaqs() {
    if (!state.loggedIn) return;
    try {
      const res = await fetch("/api/assistant/faqs", {
        headers: authHeaders(),
        credentials: "same-origin"
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (!res.ok) return;
      const data = await res.json();
      state.faqs = Array.isArray(data.faqs) ? data.faqs : [];
      if (data.sharp_video_prompt) {
        state.sharpVideoPrompt = data.sharp_video_prompt;
      }
      if (data.hr_notice) {
        state.hrNotice = data.hr_notice;
      }
      if (els.assistantHrText) {
        els.assistantHrText.textContent = state.hrNotice;
      }
      renderAssistantFaqs();
      if (state.faqs.length > 0 && !state.activeFaqId) {
        if (els.assistantQueryInput) {
          els.assistantQueryInput.value = state.faqs[0].question || "";
        }
        renderAssistantAnswer(state.faqs[0], false);
      }
    } catch (_err) {
      if (els.assistantAnswerText) {
        els.assistantAnswerText.textContent = state.hrNotice;
      }
    }
  }

  async function askAssistant(payload, animate) {
    const req = payload || {};
    if (req.id) {
      const localMatch = state.faqs.find(function (f) { return f.id === req.id; });
      if (localMatch) {
        renderAssistantAnswer(localMatch, Boolean(animate));
        return;
      }
    }
    try {
      const res = await fetch("/api/assistant/ask", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        credentials: "same-origin",
        body: JSON.stringify(req)
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      if (!res.ok) return;
      const answer = await res.json();
      if (answer.hr_notice) {
        state.hrNotice = answer.hr_notice;
        if (els.assistantHrText) els.assistantHrText.textContent = state.hrNotice;
      }
      renderAssistantAnswer(answer, Boolean(animate));
    } catch (_err) {
      // Keep local predefined answer if already rendered
    }
  }

  function openAssistantModal(initialFaqId) {
    if (!els.assistantModal) return;
    els.assistantModal.hidden = false;
    setAssistantInputLocked(true);
    if (els.assistantHrText) {
      els.assistantHrText.textContent = state.hrNotice;
    }
    if (!state.faqs.length) {
      loadAssistantFaqs().then(function () {
        if (initialFaqId) askAssistant({ id: initialFaqId }, true);
      });
    } else if (initialFaqId) {
      const matched = state.faqs.find(function (f) { return f.id === initialFaqId; });
      if (matched && els.assistantQueryInput) {
        els.assistantQueryInput.value = matched.question || "";
      }
      askAssistant({ id: initialFaqId }, true);
    } else if (state.faqs.length > 0 && !state.activeFaqId) {
      if (els.assistantQueryInput) {
        els.assistantQueryInput.value = state.faqs[0].question || "";
      }
      renderAssistantAnswer(state.faqs[0], false);
    }
  }

  function closeAssistantModal() {
    stopAssistantTyping();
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
        openAssistantModal("");
      });
    }

    els.mediaPhotoBtn.addEventListener("click", function () { setMediaType("photo"); });
    els.mediaVideoBtn.addEventListener("click", function () { setMediaType("video"); });
    els.durationButtons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        setVideoDuration(btn.dataset.duration || "auto");
      });
    });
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

    if (els.assistantOpenBtn) {
      els.assistantOpenBtn.addEventListener("click", function () {
        openAssistantModal("");
      });
    }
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
    if (els.assistantUnlockBtn) {
      els.assistantUnlockBtn.addEventListener("click", function () {
        const nextLocked = !state.assistantInputLocked;
        setAssistantInputLocked(nextLocked);
        if (!nextLocked && els.assistantQueryInput) {
          els.assistantQueryInput.value = "";
          els.assistantQueryInput.focus();
        } else if (nextLocked && els.assistantQueryInput && state.activeFaqId) {
          const cur = state.faqs.find(function (f) { return f.id === state.activeFaqId; });
          if (cur) els.assistantQueryInput.value = cur.question || "";
        }
      });
    }
    if (els.assistantAskForm) {
      els.assistantAskForm.addEventListener("submit", function (e) {
        e.preventDefault();
        if (state.assistantInputLocked) {
          if (state.activeFaqId) {
            askAssistant({ id: state.activeFaqId }, true);
          } else if (state.faqs.length > 0) {
            askAssistant({ id: state.faqs[0].id }, true);
          }
          return;
        }
        const q = (els.assistantQueryInput && els.assistantQueryInput.value || "").trim();
        if (!q) return;
        askAssistant({ question: q }, true);
      });
    }
    if (els.assistantQuickActionBtn) {
      els.assistantQuickActionBtn.addEventListener("click", function () {
        const act = state.activeQuickAction;
        if (!act || !act.prompt) return;
        closeAssistantModal();
        setRoute("create");
        state.autoVideoPromptApplied = false;
        els.promptInput.value = act.prompt;
        setMediaType(act.media_type === "video" ? "video" : "photo");
        if (act.media_type === "video" && act.duration_sec) {
          setVideoDuration(act.duration_sec);
        }
        autoResizeTextarea();
        updateGenerateAvailability();
        els.promptInput.focus();
      });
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
  bindEvents();
  checkSession();
})();
