(function () {
  "use strict";

  const state = {
    token: localStorage.getItem("auth_token") || "",
    username: "",
    loggedIn: false,
    authMode: "login",
    route: "create",
    serverReady: false,
    statusTimer: null,
    generating: false,
    uploadingRef: false,
    analyzingRef: false,
    enhancingPrompt: false,
    genTimer: null,
    history: [],
    prompts: [],
    referenceFile: null,
    referencePreviewUrl: "",
    referenceImageId: "",
    referenceUrl: "",
    referenceWidth: 0,
    referenceHeight: 0,
    referenceAnalysis: null,
    referenceSize: 512,
    modalItem: null,
    modalDeleteConfirm: false
  };

  const els = {
    authScreen: document.getElementById("auth-screen"),
    authSubtitle: document.getElementById("auth-subtitle"),
    authForm: document.getElementById("auth-form"),
    authUsername: document.getElementById("auth-username"),
    authPassword: document.getElementById("auth-password"),
    authError: document.getElementById("auth-error"),
    authSubmit: document.getElementById("auth-submit"),
    authSwitchHint: document.getElementById("auth-switch-hint"),
    authToggle: document.getElementById("auth-toggle"),

    workspaceShell: document.getElementById("workspace-shell"),
    sidebar: document.getElementById("sidebar"),
    sidebarBackdrop: document.getElementById("sidebar-backdrop"),
    sidebarOpen: document.getElementById("sidebar-open"),
    sidebarClose: document.getElementById("sidebar-close"),

    navCreate: document.getElementById("nav-create"),
    navGallery: document.getElementById("nav-gallery"),
    galleryBadge: document.getElementById("gallery-badge"),

    promptsCount: document.getElementById("prompts-count"),
    promptsList: document.getElementById("prompts-list"),
    promptsEmpty: document.getElementById("prompts-empty"),

    userAvatar: document.getElementById("user-avatar"),
    userName: document.getElementById("user-name"),
    logoutBtn: document.getElementById("logout-btn"),

    pageHeading: document.getElementById("page-heading"),
    statusPill: document.getElementById("status-pill"),
    statusText: document.getElementById("status-text"),

    pageCreate: document.getElementById("page-create"),
    pageGallery: document.getElementById("page-gallery"),

    createFeed: document.getElementById("create-feed"),
    emptyStage: document.getElementById("empty-stage"),
    starterPrompts: document.getElementById("starter-prompts"),
    generateError: document.getElementById("generate-error"),
    generateForm: document.getElementById("generate-form"),
    refWorkspacePanel: document.getElementById("ref-workspace-panel"),
    refAnalysisCard: document.getElementById("ref-analysis-card"),
    refAnalysisTime: document.getElementById("ref-analysis-time"),
    refAnalysisDesc: document.getElementById("ref-analysis-desc"),
    refRowObjects: document.getElementById("ref-row-objects"),
    refChipsObjects: document.getElementById("ref-chips-objects"),
    refRowProducts: document.getElementById("ref-row-products"),
    refChipsProducts: document.getElementById("ref-chips-products"),
    refRowColors: document.getElementById("ref-row-colors"),
    refChipsColors: document.getElementById("ref-chips-colors"),
    refRowBackground: document.getElementById("ref-row-background"),
    refTextBackground: document.getElementById("ref-text-background"),
    refRowCharacteristics: document.getElementById("ref-row-characteristics"),
    refChipsCharacteristics: document.getElementById("ref-chips-characteristics"),
    refRowComposition: document.getElementById("ref-row-composition"),
    refTextComposition: document.getElementById("ref-text-composition"),
    enhancePromptBtn: document.getElementById("enhance-prompt-btn"),
    strengthSlider: document.getElementById("strength-slider"),
    strengthValue: document.getElementById("strength-value"),
    enhancedPromptInput: document.getElementById("enhanced-prompt-input"),
    refGenerateBtn: document.getElementById("ref-generate-btn"),
    refPreviewRow: document.getElementById("ref-preview-row"),
    refThumb: document.getElementById("ref-thumb"),
    refName: document.getElementById("ref-name"),
    refHint: document.getElementById("ref-hint"),
    analyzeBtn: document.getElementById("analyze-btn"),
    refReplaceBtn: document.getElementById("ref-replace-btn"),
    refClearBtn: document.getElementById("ref-clear-btn"),
    refFileInput: document.getElementById("ref-file-input"),
    attachBtn: document.getElementById("attach-btn"),
    promptInput: document.getElementById("prompt-input"),
    generateBtn: document.getElementById("generate-btn"),

    gallerySearch: document.getElementById("gallery-search"),
    galleryCount: document.getElementById("gallery-count"),
    galleryError: document.getElementById("gallery-error"),
    galleryEmpty: document.getElementById("gallery-empty"),
    galleryGrid: document.getElementById("gallery-grid"),

    imageModal: document.getElementById("image-modal"),
    modalPrompt: document.getElementById("modal-prompt"),
    modalImage: document.getElementById("modal-image"),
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

  function clearSession() {
    state.token = "";
    state.username = "";
    state.loggedIn = false;
    state.history = [];
    state.prompts = [];
    state.serverReady = false;
    clearReferenceImage(false);
    localStorage.removeItem("auth_token");
    stopStatusPolling();
    closeModal();
    renderAuthView();
  }

  function resolveCssSwatchColor(colorLabel) {
    const raw = String(colorLabel || "").trim();
    if (!raw) return "#888888";
    if (/^#[0-9a-fA-F]{3,8}$/.test(raw)) return raw;
    const probe = document.createElement("span").style;
    probe.color = raw;
    if (probe.color) return raw;
    const words = raw.toLowerCase().split(/[\s_-]+/);
    for (let i = words.length - 1; i >= 0; i -= 1) {
      probe.color = "";
      probe.color = words[i];
      if (probe.color) return words[i];
    }
    return "#888888";
  }

  function renderChipList(container, items, withSwatch) {
    container.textContent = "";
    items.forEach(function (label) {
      const chip = document.createElement("span");
      chip.className = "ref-chip";
      if (withSwatch) {
        const dot = document.createElement("span");
        dot.className = "ref-color-swatch";
        dot.style.backgroundColor = resolveCssSwatchColor(label);
        chip.appendChild(dot);
      }
      const txt = document.createElement("span");
      txt.textContent = label;
      chip.appendChild(txt);
      container.appendChild(chip);
    });
  }

  function renderAnalysisCard(analysis, elapsedSeconds) {
    if (!analysis) {
      els.refAnalysisCard.hidden = true;
      return;
    }
    els.refAnalysisDesc.textContent = analysis.description || "No description detected.";
    els.refAnalysisTime.textContent = typeof elapsedSeconds === "number"
      ? "Analyzed in " + elapsedSeconds.toFixed(1) + "s"
      : "";

    const objects = Array.isArray(analysis.objects) ? analysis.objects : [];
    els.refRowObjects.hidden = objects.length === 0;
    renderChipList(els.refChipsObjects, objects, false);

    const products = Array.isArray(analysis.products) ? analysis.products : [];
    els.refRowProducts.hidden = products.length === 0;
    renderChipList(els.refChipsProducts, products, false);

    const colors = Array.isArray(analysis.main_colors) ? analysis.main_colors : [];
    els.refRowColors.hidden = colors.length === 0;
    renderChipList(els.refChipsColors, colors, true);

    const bg = (analysis.background || "").trim();
    els.refRowBackground.hidden = !bg;
    els.refTextBackground.textContent = bg;

    const chars = Array.isArray(analysis.product_characteristics) ? analysis.product_characteristics : [];
    els.refRowCharacteristics.hidden = chars.length === 0;
    renderChipList(els.refChipsCharacteristics, chars, false);

    const comp = (analysis.visual_composition || "").trim();
    els.refRowComposition.hidden = !comp;
    els.refTextComposition.textContent = comp;

    els.refAnalysisCard.hidden = false;
  }

  async function deleteRemoteReference(imageId) {
    if (!imageId) return;
    try {
      await fetch("/api/image-analysis/" + encodeURIComponent(imageId), {
        method: "DELETE",
        headers: authHeaders(),
        credentials: "same-origin"
      });
    } catch (_err) {
      // Ignore network errors during cleanup
    }
  }

  async function setReferenceImage(file) {
    if (!file) {
      showNotice(els.generateError, "Please select an image file.");
      return;
    }
    if (state.uploadingRef || state.analyzingRef || state.enhancingPrompt || state.generating) {
      return;
    }

    const oldId = state.referenceImageId;
    showNotice(els.generateError, "");
    state.uploadingRef = true;
    els.refPreviewRow.hidden = false;
    els.refName.textContent = file.name || "Uploading reference...";
    els.refHint.textContent = "Uploading and validating image...";
    updateGenerateAvailability();

    try {
      if (oldId) {
        await deleteRemoteReference(oldId);
        state.referenceImageId = "";
        state.referenceUrl = "";
      }

      const formData = new FormData();
      formData.append("image", file, file.name || "reference.png");
      const res = await fetch("/api/image-analysis/upload", {
        method: "POST",
        headers: authHeaders(),
        credentials: "same-origin",
        body: formData
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        clearReferenceImage(false);
        showNotice(els.generateError, data.error || "Reference image upload failed.");
        return;
      }

      if (state.referencePreviewUrl) {
        URL.revokeObjectURL(state.referencePreviewUrl);
      }
      state.referenceFile = file;
      state.referencePreviewUrl = "";
      state.referenceImageId = data.image_id;
      state.referenceUrl = data.url;
      state.referenceWidth = data.width || 0;
      state.referenceHeight = data.height || 0;
      state.referenceAnalysis = null;

      els.refThumb.src = data.url;
      els.refName.textContent = file.name || "Reference image";
      els.refHint.textContent = (data.width && data.height)
        ? data.width + " x " + data.height + " px · Ready to analyze & generate"
        : "Ready to analyze & generate";
      els.refPreviewRow.hidden = false;
      els.refWorkspacePanel.hidden = false;
      els.refAnalysisCard.hidden = true;
      els.enhancedPromptInput.value = "";
    } catch (_err) {
      clearReferenceImage(false);
      showNotice(els.generateError, "Network error while uploading reference image.");
    } finally {
      state.uploadingRef = false;
      els.refFileInput.value = "";
      updateGenerateAvailability();
    }
  }

  function clearReferenceImage(deleteRemote) {
    const shouldDelete = deleteRemote !== false;
    const oldId = state.referenceImageId;
    if (shouldDelete && oldId) {
      deleteRemoteReference(oldId);
    }
    if (state.referencePreviewUrl) {
      URL.revokeObjectURL(state.referencePreviewUrl);
    }
    state.referenceFile = null;
    state.referencePreviewUrl = "";
    state.referenceImageId = "";
    state.referenceUrl = "";
    state.referenceWidth = 0;
    state.referenceHeight = 0;
    state.referenceAnalysis = null;
    els.refThumb.src = "";
    els.refFileInput.value = "";
    els.refPreviewRow.hidden = true;
    els.refWorkspacePanel.hidden = true;
    els.refAnalysisCard.hidden = true;
    els.enhancedPromptInput.value = "";
    updateGenerateAvailability();
  }

  // ---------------- AUTH ----------------
  function renderAuthMode() {
    const isLogin = state.authMode === "login";
    els.authSubtitle.textContent = isLogin
      ? "Sign in to your monochrome workspace"
      : "Create an account to save prompts and images";
    els.authSubmit.textContent = isLogin ? "Log in" : "Create account";
    els.authSwitchHint.textContent = isLogin ? "New here?" : "Already have an account?";
    els.authToggle.textContent = isLogin ? "Create account" : "Sign in";
    els.authPassword.setAttribute("autocomplete", isLogin ? "current-password" : "new-password");
    showNotice(els.authError, "");
  }

  function renderAuthView() {
    els.authScreen.hidden = false;
    els.workspaceShell.hidden = true;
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
    els.userName.textContent = name;
    els.userAvatar.textContent = name.charAt(0).toUpperCase();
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
      // Clear client session even if request fails
    }
    clearSession();
  }

  // ---------------- ROUTING ----------------
  function setRoute(route) {
    window.location.hash = "#/" + route;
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
    els.pageHeading.textContent = route === "gallery" ? "Gallery" : "New Generation";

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
    clearReferenceImage(true);
    els.promptInput.value = "";
    autoResizeTextarea();
    showNotice(els.generateError, "");
    els.promptInput.focus();
    closeMobileSidebar();
  }

  // ---------------- MODEL STATUS ----------------
  function updateGenerateAvailability() {
    const busy = state.uploadingRef || state.analyzingRef || state.enhancingPrompt || state.generating;
    const hasText = Boolean(els.promptInput.value.trim());
    const hasEnhanced = Boolean(els.enhancedPromptInput.value.trim());
    const hasUploadedRef = Boolean(state.referenceImageId);

    els.attachBtn.disabled = busy;
    els.analyzeBtn.disabled = busy || !hasUploadedRef;
    els.refReplaceBtn.disabled = busy || !hasUploadedRef;
    els.refClearBtn.disabled = busy || (!hasUploadedRef && !state.uploadingRef);
    els.enhancePromptBtn.disabled = busy || !hasUploadedRef;
    els.strengthSlider.disabled = busy;
    document.querySelectorAll(".ref-size-pill").forEach(function (btn) {
      btn.disabled = busy;
    });

    els.refGenerateBtn.disabled = busy || !state.serverReady || !hasUploadedRef || (!hasEnhanced && !hasText);
    els.generateBtn.disabled = busy || !state.serverReady || (!hasText && !hasUploadedRef);

    els.analyzeBtn.textContent = state.analyzingRef ? "Analyzing..." : "Analyze Image";
    els.enhancePromptBtn.textContent = state.enhancingPrompt ? "Enhancing..." : "Enhance Prompt";
    els.refGenerateBtn.textContent = state.generating ? "Generating..." : "Generate Image";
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
      els.statusPill.classList.remove("ready", "loading");

      if (data.status === "ready") {
        state.serverReady = true;
        els.statusPill.classList.add("ready");
        els.statusText.textContent = "Model ready";
        stopStatusPolling();
      } else if (data.status === "error") {
        state.serverReady = false;
        els.statusText.textContent = data.error || data.message || "Model error";
        stopStatusPolling();
      } else {
        state.serverReady = false;
        els.statusPill.classList.add("loading");
        els.statusText.textContent = data.message || "Loading model...";
      }
    } catch (_err) {
      state.serverReady = false;
      els.statusPill.classList.remove("ready", "loading");
      els.statusText.textContent = "Server unreachable";
    }
    updateGenerateAvailability();
  }

  function startStatusPolling() {
    if (state.serverReady || state.statusTimer) return;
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
    await Promise.all([loadHistory(), loadPrompts()]);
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
      // Quietly ignore transient errors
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
      // Quietly ignore transient errors
    }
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
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "prompt-item";
      btn.title = entry.prompt || "";

      const span = document.createElement("span");
      span.className = "prompt-item-text";
      span.textContent = entry.prompt || "";

      btn.appendChild(span);
      btn.addEventListener("click", function () {
        openPromptFromHistory(entry);
      });
      els.promptsList.appendChild(btn);
    });
  }

  function openPromptFromHistory(entry) {
    setRoute("create");
    els.promptInput.value = entry.prompt || "";
    autoResizeTextarea();
    updateGenerateAvailability();

    if (entry.image_exists && entry.file) {
      resetCreateFeed();
      appendFeedItem({
        prompt: entry.prompt,
        file: entry.file,
        time: entry.time
      });
    }
    els.promptInput.focus();
    closeMobileSidebar();
  }

  // ---------------- CREATE PAGE ----------------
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

  function appendFeedItem(item, refThumbDataUrl) {
    els.emptyStage.hidden = true;

    const article = document.createElement("article");
    article.className = "feed-item";

    const hasUserBubble = Boolean(refThumbDataUrl || item.user_prompt || item.prompt);
    if (hasUserBubble) {
      const promptBox = document.createElement("div");
      promptBox.className = "feed-prompt-box";
      if (refThumbDataUrl) {
        const refImg = document.createElement("img");
        refImg.className = "feed-ref-thumb";
        refImg.src = refThumbDataUrl;
        refImg.alt = "Reference image";
        promptBox.appendChild(refImg);
      }
      const labelText = item.mode && item.mode !== "text"
        ? (item.user_prompt || "Reference image")
        : (item.prompt || "");
      const txt = document.createElement("div");
      txt.textContent = labelText;
      promptBox.appendChild(txt);
      article.appendChild(promptBox);
    }

    const resultCard = document.createElement("div");
    resultCard.className = "feed-result-card";

    if (item.mode && item.mode !== "text" && item.prompt) {
      const orgNote = document.createElement("div");
      orgNote.className = "organized-note";
      orgNote.textContent = "Organized prompt: " + item.prompt;
      resultCard.appendChild(orgNote);
    }

    const img = document.createElement("img");
    img.className = "feed-image";
    img.src = "/outputs/" + encodeURIComponent(item.file);
    img.alt = item.prompt || "Generated image";

    const actions = document.createElement("div");
    actions.className = "feed-actions";

    const timeSpan = document.createElement("span");
    timeSpan.className = "muted";
    timeSpan.textContent = item.time ? new Date(item.time * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "Generated";

    const right = document.createElement("div");
    right.className = "feed-actions-right";

    const reuseBtn = document.createElement("button");
    reuseBtn.type = "button";
    reuseBtn.className = "btn btn-outline btn-sm";
    reuseBtn.textContent = "Use prompt";
    reuseBtn.addEventListener("click", function () {
      els.promptInput.value = item.prompt || "";
      autoResizeTextarea();
      updateGenerateAvailability();
      els.promptInput.focus();
    });

    const dlLink = document.createElement("a");
    dlLink.className = "btn btn-primary btn-sm";
    dlLink.href = "/outputs/" + encodeURIComponent(item.file) + "?download=1";
    dlLink.download = item.file;
    dlLink.textContent = "Download";

    right.appendChild(reuseBtn);
    right.appendChild(dlLink);

    actions.appendChild(timeSpan);
    actions.appendChild(right);

    resultCard.appendChild(img);
    resultCard.appendChild(actions);

    article.appendChild(resultCard);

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

  async function analyzeReferenceImage() {
    if (!state.referenceImageId || state.analyzingRef || state.generating || state.uploadingRef) return;
    showNotice(els.generateError, "");
    state.analyzingRef = true;
    updateGenerateAvailability();

    const startedAt = Date.now();
    els.refHint.textContent = "Analyzing image with SmolVLM... (0s)";
    const timer = setInterval(function () {
      const sec = Math.floor((Date.now() - startedAt) / 1000);
      els.refHint.textContent = "Analyzing image with SmolVLM... (" + sec + "s)";
    }, 1000);

    try {
      const res = await fetch("/api/image-analysis/analyze", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        credentials: "same-origin",
        body: JSON.stringify({ image_id: state.referenceImageId })
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        showNotice(els.generateError, data.error || "Image analysis failed.");
        els.refHint.textContent = "Analysis failed";
        return;
      }
      state.referenceAnalysis = data.analysis || null;
      renderAnalysisCard(state.referenceAnalysis, data.elapsed_seconds);
      els.refHint.textContent = "Analysis ready · Click Enhance Prompt or Generate";
    } catch (_err) {
      showNotice(els.generateError, "Network error while analyzing reference image.");
    } finally {
      clearInterval(timer);
      state.analyzingRef = false;
      updateGenerateAvailability();
    }
  }

  async function enhanceReferencePrompt() {
    if (!state.referenceImageId || state.enhancingPrompt || state.generating || state.analyzingRef) return;
    showNotice(els.generateError, "");
    state.enhancingPrompt = true;
    updateGenerateAvailability();

    try {
      const payload = {
        original_prompt: els.promptInput.value,
        image_id: state.referenceImageId
      };
      if (state.referenceAnalysis) {
        payload.analysis = state.referenceAnalysis;
      }
      const res = await fetch("/api/image-analysis/enhance-prompt", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        credentials: "same-origin",
        body: JSON.stringify(payload)
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        showNotice(els.generateError, data.error || "Could not enhance prompt.");
        return;
      }
      els.enhancedPromptInput.value = data.enhanced_prompt || "";
    } catch (_err) {
      showNotice(els.generateError, "Network error while enhancing prompt.");
    } finally {
      state.enhancingPrompt = false;
      updateGenerateAvailability();
    }
  }

  async function submitGenerateWithReference() {
    if (!state.serverReady || state.generating || !state.referenceImageId) return;

    const originalPrompt = els.promptInput.value.trim();
    const enhancedPrompt = els.enhancedPromptInput.value.trim();
    const finalPrompt = enhancedPrompt || originalPrompt;
    if (!finalPrompt) {
      showNotice(els.generateError, "Write a prompt or click Enhance Prompt first.");
      return;
    }

    const strength = parseFloat(els.strengthSlider.value) || 0.55;
    const size = state.referenceSize || 512;
    const refPreviewSrc = state.referenceUrl;

    showNotice(els.generateError, "");
    state.generating = true;
    els.emptyStage.hidden = true;
    updateGenerateAvailability();

    const pendingArticle = document.createElement("article");
    pendingArticle.className = "feed-item";

    const promptBox = document.createElement("div");
    promptBox.className = "feed-prompt-box";
    if (refPreviewSrc) {
      const refImg = document.createElement("img");
      refImg.className = "feed-ref-thumb";
      refImg.src = refPreviewSrc;
      refImg.alt = "Reference image";
      promptBox.appendChild(refImg);
    }
    const promptTxt = document.createElement("div");
    promptTxt.textContent = originalPrompt || finalPrompt;
    promptBox.appendChild(promptTxt);

    const genBox = document.createElement("div");
    genBox.className = "generating-box";
    const spinner = document.createElement("div");
    spinner.className = "spinner";
    const statusText = document.createElement("span");
    statusText.className = "muted";
    let seconds = 0;
    const baseMsg = "Generating with reference (" + size + "x" + size + ", strength " + strength.toFixed(2) + ")";
    statusText.textContent = baseMsg + "... (0s)";
    genBox.appendChild(spinner);
    genBox.appendChild(statusText);

    pendingArticle.appendChild(promptBox);
    pendingArticle.appendChild(genBox);
    els.createFeed.appendChild(pendingArticle);
    els.createFeed.scrollTop = els.createFeed.scrollHeight;

    state.genTimer = setInterval(function () {
      seconds += 1;
      statusText.textContent = baseMsg + "... (" + seconds + "s)";
    }, 1000);

    try {
      const res = await fetch("/api/image-generation/generate-with-reference", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        credentials: "same-origin",
        body: JSON.stringify({
          image_id: state.referenceImageId,
          final_prompt: finalPrompt,
          original_prompt: originalPrompt,
          strength: strength,
          width: size,
          height: size
        })
      });
      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        pendingArticle.remove();
        if (!els.createFeed.querySelector(".feed-item")) {
          els.emptyStage.hidden = false;
        }
        showNotice(els.generateError, data.error || "Reference image generation failed.");
        return;
      }
      pendingArticle.remove();
      appendFeedItem(data, refPreviewSrc);
      await loadWorkspaceData();
    } catch (_err) {
      pendingArticle.remove();
      if (!els.createFeed.querySelector(".feed-item")) {
        els.emptyStage.hidden = false;
      }
      showNotice(els.generateError, "Network error while generating image with reference.");
    } finally {
      clearInterval(state.genTimer);
      state.genTimer = null;
      state.generating = false;
      updateGenerateAvailability();
    }
  }

  async function submitGenerate(e) {
    e.preventDefault();
    if (!state.serverReady || state.generating) return;

    if (state.referenceImageId) {
      await submitGenerateWithReference();
      return;
    }

    const prompt = els.promptInput.value.trim();
    if (!prompt) {
      showNotice(els.generateError, "Write a prompt or attach a reference image first.");
      return;
    }

    showNotice(els.generateError, "");
    state.generating = true;
    els.emptyStage.hidden = true;
    els.promptInput.value = "";
    autoResizeTextarea();
    updateGenerateAvailability();

    const pendingArticle = document.createElement("article");
    pendingArticle.className = "feed-item";

    const promptBox = document.createElement("div");
    promptBox.className = "feed-prompt-box";
    const promptTxt = document.createElement("div");
    promptTxt.textContent = prompt;
    promptBox.appendChild(promptTxt);

    const genBox = document.createElement("div");
    genBox.className = "generating-box";

    const spinner = document.createElement("div");
    spinner.className = "spinner";

    const statusText = document.createElement("span");
    statusText.className = "muted";
    let seconds = 0;
    const baseMsg = "Generating image";
    statusText.textContent = baseMsg + "... (0s)";

    genBox.appendChild(spinner);
    genBox.appendChild(statusText);
    pendingArticle.appendChild(promptBox);
    pendingArticle.appendChild(genBox);
    els.createFeed.appendChild(pendingArticle);
    els.createFeed.scrollTop = els.createFeed.scrollHeight;

    state.genTimer = setInterval(function () {
      seconds += 1;
      statusText.textContent = baseMsg + "... (" + seconds + "s)";
    }, 1000);

    try {
      const res = await fetch("/api/generate", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        credentials: "same-origin",
        body: JSON.stringify({ prompt: prompt })
      });

      if (res.status === 401) {
        clearSession();
        return;
      }
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        pendingArticle.remove();
        if (!els.createFeed.querySelector(".feed-item")) {
          els.emptyStage.hidden = false;
        }
        els.promptInput.value = prompt;
        autoResizeTextarea();
        showNotice(els.generateError, data.error || "Image generation failed.");
        return;
      }

      pendingArticle.remove();
      appendFeedItem(data, "");
      await loadWorkspaceData();
    } catch (_err) {
      pendingArticle.remove();
      if (!els.createFeed.querySelector(".feed-item")) {
        els.emptyStage.hidden = false;
      }
      els.promptInput.value = prompt;
      autoResizeTextarea();
      showNotice(els.generateError, "Network error while generating image.");
    } finally {
      clearInterval(state.genTimer);
      state.genTimer = null;
      state.generating = false;
      updateGenerateAvailability();
    }
  }

  // ---------------- GALLERY PAGE ----------------
  function renderGallery() {
    const query = els.gallerySearch.value.trim().toLowerCase();
    const filtered = state.history.filter(function (item) {
      return !query || (item.prompt || "").toLowerCase().includes(query);
    });

    els.galleryCount.textContent =
      filtered.length + (filtered.length === 1 ? " image" : " images");
    els.galleryGrid.textContent = "";
    els.galleryEmpty.hidden = filtered.length > 0;

    filtered.forEach(function (item) {
      const card = document.createElement("article");
      card.className = "gallery-card";

      const thumbBtn = document.createElement("button");
      thumbBtn.type = "button";
      thumbBtn.className = "gallery-thumb-btn";
      thumbBtn.title = "View full image";

      const img = document.createElement("img");
      img.src = "/outputs/" + encodeURIComponent(item.file);
      img.alt = item.prompt || "Generated image";
      img.loading = "lazy";
      thumbBtn.appendChild(img);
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
      dlBtn.href = "/outputs/" + encodeURIComponent(item.file) + "?download=1";
      dlBtn.download = item.file;
      dlBtn.textContent = "Download";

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
        showNotice(els.galleryError, data.error || "Failed to delete image.");
        return false;
      }
      await loadWorkspaceData();
      if (state.modalItem && state.modalItem.file === filename) {
        closeModal();
      }
      return true;
    } catch (_err) {
      showNotice(els.galleryError, "Network error while deleting image.");
      return false;
    }
  }

  // ---------------- MODAL ----------------
  function openModal(item) {
    state.modalItem = item;
    state.modalDeleteConfirm = false;
    els.modalDeleteBtn.textContent = "Delete";
    els.modalDeleteBtn.classList.remove("btn-confirm");
    els.modalDeleteBtn.disabled = false;

    els.modalPrompt.textContent = item.prompt || "";
    els.modalImage.src = "/outputs/" + encodeURIComponent(item.file);
    els.modalImage.alt = item.prompt || "Generated image";
    els.modalDownloadBtn.href = "/outputs/" + encodeURIComponent(item.file) + "?download=1";
    els.modalDownloadBtn.download = item.file;
    els.imageModal.hidden = false;
  }

  function closeModal() {
    els.imageModal.hidden = true;
    state.modalItem = null;
    state.modalDeleteConfirm = false;
    els.modalImage.src = "";
  }

  // ---------------- EVENTS ----------------
  function bindEvents() {
    window.addEventListener("hashchange", syncRoute);

    els.authToggle.addEventListener("click", function () {
      state.authMode = state.authMode === "login" ? "register" : "login";
      renderAuthMode();
    });
    els.authForm.addEventListener("submit", submitAuth);
    els.logoutBtn.addEventListener("click", logout);

    els.sidebarOpen.addEventListener("click", openMobileSidebar);
    els.sidebarClose.addEventListener("click", closeMobileSidebar);
    els.sidebarBackdrop.addEventListener("click", closeMobileSidebar);

    els.navCreate.addEventListener("click", startNewGeneration);
    els.navGallery.addEventListener("click", function () {
      setRoute("gallery");
    });

    els.starterPrompts.addEventListener("click", function (e) {
      const chip = e.target.closest(".starter-chip");
      if (!chip) return;
      els.promptInput.value = chip.dataset.prompt || "";
      autoResizeTextarea();
      updateGenerateAvailability();
      els.promptInput.focus();
    });

    els.promptInput.addEventListener("input", function () {
      autoResizeTextarea();
      updateGenerateAvailability();
    });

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

    els.refReplaceBtn.addEventListener("click", function () {
      els.refFileInput.click();
    });

    els.analyzeBtn.addEventListener("click", analyzeReferenceImage);
    els.enhancePromptBtn.addEventListener("click", enhanceReferencePrompt);
    els.refGenerateBtn.addEventListener("click", submitGenerateWithReference);

    els.enhancedPromptInput.addEventListener("input", updateGenerateAvailability);

    els.strengthSlider.addEventListener("input", function () {
      const val = parseFloat(els.strengthSlider.value) || 0.55;
      els.strengthValue.textContent = val.toFixed(2);
    });

    document.querySelectorAll(".ref-size-pill").forEach(function (pill) {
      pill.addEventListener("click", function () {
        const size = parseInt(pill.dataset.size, 10) || 512;
        state.referenceSize = size;
        document.querySelectorAll(".ref-size-pill").forEach(function (other) {
          other.classList.toggle("active", other === pill);
        });
      });
    });

    els.refFileInput.addEventListener("change", function () {
      if (els.refFileInput.files && els.refFileInput.files[0]) {
        setReferenceImage(els.refFileInput.files[0]);
      }
    });

    els.refClearBtn.addEventListener("click", function () {
      clearReferenceImage(true);
    });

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

    els.generateForm.addEventListener("dragover", function (e) {
      e.preventDefault();
      els.generateForm.classList.add("drag-over");
    });

    els.generateForm.addEventListener("dragleave", function () {
      els.generateForm.classList.remove("drag-over");
    });

    els.generateForm.addEventListener("drop", function (e) {
      e.preventDefault();
      els.generateForm.classList.remove("drag-over");
      const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (file) {
        setReferenceImage(file);
      }
    });

    els.generateForm.addEventListener("submit", submitGenerate);
    els.gallerySearch.addEventListener("input", renderGallery);

    els.modalClose.addEventListener("click", closeModal);
    els.imageModal.addEventListener("click", function (e) {
      if (e.target === els.imageModal) {
        closeModal();
      }
    });

    els.modalRefBtn.addEventListener("click", async function () {
      if (!state.modalItem) return;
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
      closeModal();
      setRoute("create");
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

  bindEvents();
  checkSession();
})();
