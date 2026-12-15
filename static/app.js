(function () {
  "use strict";

  const state = {
    token: localStorage.getItem("auth_token") || "",
    csrfToken: "",
    username: "",
    isAdmin: false,
    dashboards: { admin: "/admin", member: "/member" },
    theme: localStorage.getItem("studio_theme") || "black",
    sidebarCollapsed: localStorage.getItem("sidebar_collapsed") === "1",
    loggedIn: false,
    authMode: "login",
    route: "create",
    serverReady: false,
    statusPoller: null,
    ragAdminPoller: null,
    generating: false,
    uploadingRef: false,
    analyzingRef: false,
    enhancingPrompt: false,
    helpSending: false,
    genTimer: null,
    history: [],
    prompts: [],
    ragDocs: [],
    ragIndexStatus: null,
    helpConversations: [],
    helpActiveConvId: "",
    helpMessages: [],
    systemOverview: null,
    referenceFile: null,
    referencePreviewUrl: "",
    referenceImageId: "",
    referenceUrl: "",
    referenceWidth: 0,
    referenceHeight: 0,
    referenceAnalysis: null,
    referenceAnalysisElapsed: null,
    referenceSize: 512,
    modalItem: null,
    modalDeleteConfirm: false,
    lastFocusedEl: null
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
    googleLoginBtn: document.getElementById("google-login-btn"),

    workspaceShell: document.getElementById("workspace-shell"),
    sidebar: document.getElementById("sidebar"),
    sidebarBackdrop: document.getElementById("sidebar-backdrop"),
    sidebarToggleBtn: document.getElementById("sidebar-toggle-btn"),
    sidebarClose: document.getElementById("sidebar-close"),
    themeToggleBtn: document.getElementById("theme-toggle-btn"),

    navDashboard: document.getElementById("nav-dashboard"),
    navCreate: document.getElementById("nav-create"),
    navAnalyze: document.getElementById("nav-analyze"),
    navHelp: document.getElementById("nav-help"),
    navGallery: document.getElementById("nav-gallery"),
    navAdminGroup: document.getElementById("nav-admin-group"),
    navRagAdmin: document.getElementById("nav-rag-admin"),
    galleryBadge: document.getElementById("gallery-badge"),

    promptsCount: document.getElementById("prompts-count"),
    promptsList: document.getElementById("prompts-list"),
    promptsEmpty: document.getElementById("prompts-empty"),

    userAvatar: document.getElementById("user-avatar"),
    userName: document.getElementById("user-name"),
    userRole: document.getElementById("user-role"),
    logoutBtn: document.getElementById("logout-btn"),

    statusPill: document.getElementById("status-pill"),
    statusText: document.getElementById("status-text"),

    pageDashboard: document.getElementById("page-dashboard"),
    pageCreate: document.getElementById("page-create"),
    pageAnalyze: document.getElementById("page-analyze"),
    pageHelp: document.getElementById("page-help"),
    pageGallery: document.getElementById("page-gallery"),
    pageRagAdmin: document.getElementById("page-rag-admin"),

    dashError: document.getElementById("dash-error"),
    dashPortalTitle: document.getElementById("dash-portal-title"),
    dashPortalSubtitle: document.getElementById("dash-portal-subtitle"),
    dashMemberLink: document.getElementById("dash-member-link"),
    dashAdminLink: document.getElementById("dash-admin-link"),
    dashRefreshBtn: document.getElementById("dash-refresh-btn"),
    dashOpenCreateBtn: document.getElementById("dash-open-create-btn"),
    dashOpenHelpBtn: document.getElementById("dash-open-help-btn"),
    dashOpenAnalyzeBtn: document.getElementById("dash-open-analyze-btn"),
    dashOpenRagAdminBtn: document.getElementById("dash-open-rag-admin-btn"),
    dashOpenGalleryBtn: document.getElementById("dash-open-gallery-btn"),
    dashGenBadge: document.getElementById("dash-gen-badge"),
    dashGenTitle: document.getElementById("dash-gen-title"),
    dashGenMeta: document.getElementById("dash-gen-meta"),
    dashAnaBadge: document.getElementById("dash-ana-badge"),
    dashAnaTitle: document.getElementById("dash-ana-title"),
    dashAnaMeta: document.getElementById("dash-ana-meta"),
    dashRagBadge: document.getElementById("dash-rag-badge"),
    dashRagTitle: document.getElementById("dash-rag-title"),
    dashRagMeta: document.getElementById("dash-rag-meta"),
    dashCardHelpBtn: document.getElementById("dash-card-help-btn"),
    dashCardRagAdminBtn: document.getElementById("dash-card-rag-admin-btn"),
    dashLockBadge: document.getElementById("dash-lock-badge"),
    dashDbValue: document.getElementById("dash-db-value"),
    dashLockMeta: document.getElementById("dash-lock-meta"),
    dashLibValue: document.getElementById("dash-lib-value"),
    dashLibMeta: document.getElementById("dash-lib-meta"),
    dashRecentEmpty: document.getElementById("dash-recent-empty"),
    dashRecentGrid: document.getElementById("dash-recent-grid"),

    helpError: document.getElementById("help-error"),
    helpNewChatBtn: document.getElementById("help-new-chat-btn"),
    helpConvList: document.getElementById("help-conv-list"),
    helpConvEmpty: document.getElementById("help-conv-empty"),
    helpMessages: document.getElementById("help-messages"),
    helpEmptyState: document.getElementById("help-empty-state"),
    helpStarters: document.getElementById("help-starters"),
    helpForm: document.getElementById("help-form"),
    helpInput: document.getElementById("help-input"),
    helpStatusHint: document.getElementById("help-status-hint"),
    helpSendBtn: document.getElementById("help-send-btn"),

    ragAdminError: document.getElementById("rag-admin-error"),
    ragRefreshBtn: document.getElementById("rag-refresh-btn"),
    ragRebuildBtn: document.getElementById("rag-rebuild-btn"),
    ragSyncBadge: document.getElementById("rag-sync-badge"),
    ragDocCount: document.getElementById("rag-doc-count"),
    ragChunkMeta: document.getElementById("rag-chunk-meta"),
    ragEmbedName: document.getElementById("rag-embed-name"),
    ragEmbedMeta: document.getElementById("rag-embed-meta"),
    ragFileInput: document.getElementById("rag-file-input"),
    ragDropzone: document.getElementById("rag-dropzone"),
    ragDropHint: document.getElementById("rag-drop-hint"),
    ragChooseFileBtn: document.getElementById("rag-choose-file-btn"),
    ragUploadStatus: document.getElementById("rag-upload-status"),
    ragSearchForm: document.getElementById("rag-search-form"),
    ragSearchInput: document.getElementById("rag-search-input"),
    ragSearchBtn: document.getElementById("rag-search-btn"),
    ragSearchResults: document.getElementById("rag-search-results"),
    ragDocsEmpty: document.getElementById("rag-docs-empty"),
    ragDocsTableWrap: document.getElementById("rag-docs-table-wrap"),
    ragDocsTbody: document.getElementById("rag-docs-tbody"),

    analyzeError: document.getElementById("analyze-error"),
    analyzeFileInput: document.getElementById("analyze-file-input"),
    analyzeDropzone: document.getElementById("analyze-dropzone"),
    analyzePreviewImg: document.getElementById("analyze-preview-img"),
    analyzeDropHint: document.getElementById("analyze-drop-hint"),
    analyzeFileMeta: document.getElementById("analyze-file-meta"),
    analyzePageBtn: document.getElementById("analyze-page-btn"),
    analyzeReplaceBtn: document.getElementById("analyze-replace-btn"),
    analyzeRemoveBtn: document.getElementById("analyze-remove-btn"),
    analyzePageTime: document.getElementById("analyze-page-time"),
    analyzeEmptyResult: document.getElementById("analyze-empty-result"),
    analyzePageResult: document.getElementById("analyze-page-result"),
    analyzePageDesc: document.getElementById("analyze-page-desc"),
    analyzeRowObjects: document.getElementById("analyze-row-objects"),
    analyzeChipsObjects: document.getElementById("analyze-chips-objects"),
    analyzeRowProducts: document.getElementById("analyze-row-products"),
    analyzeChipsProducts: document.getElementById("analyze-chips-products"),
    analyzeRowColors: document.getElementById("analyze-row-colors"),
    analyzeChipsColors: document.getElementById("analyze-chips-colors"),
    analyzeRowBackground: document.getElementById("analyze-row-background"),
    analyzeTextBackground: document.getElementById("analyze-text-background"),
    analyzeRowCharacteristics: document.getElementById("analyze-row-characteristics"),
    analyzeChipsCharacteristics: document.getElementById("analyze-chips-characteristics"),
    analyzeRowComposition: document.getElementById("analyze-row-composition"),
    analyzeTextComposition: document.getElementById("analyze-text-composition"),
    analyzeOriginalPrompt: document.getElementById("analyze-original-prompt"),
    analyzeEnhanceBtn: document.getElementById("analyze-enhance-btn"),
    analyzeOpenCreateBtn: document.getElementById("analyze-open-create-btn"),
    analyzeEnhancedPrompt: document.getElementById("analyze-enhanced-prompt"),
    analyzeStrengthSlider: document.getElementById("analyze-strength-slider"),
    analyzeStrengthValue: document.getElementById("analyze-strength-value"),
    analyzeGenerateBtn: document.getElementById("analyze-generate-btn"),
    analyzeGenStatus: document.getElementById("analyze-gen-status"),
    analyzeResultBox: document.getElementById("analyze-result-box"),
    analyzeResultImg: document.getElementById("analyze-result-img"),
    analyzeResultDownload: document.getElementById("analyze-result-download"),
    analyzeViewGalleryBtn: document.getElementById("analyze-view-gallery-btn"),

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
    return window.StudioShared.buildAuthHeaders(extra, "GET");
  }

  window.StudioShared.configure({
    getAuthToken: function () { return state.token; },
    getCsrfToken: function () { return state.csrfToken; },
    onUnauthorized: function () { clearSession(); }
  });

  function showNotice(el, message) {
    if (!message) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.textContent = message;
    el.hidden = false;
  }

  function applyTheme(mode) {
    const next = mode === "white" ? "white" : "black";
    state.theme = next;
    document.body.classList.toggle("theme-light", next === "white");
    localStorage.setItem("studio_theme", next);
    if (els.themeToggleBtn) {
      els.themeToggleBtn.textContent = next === "white" ? "Black theme" : "White theme";
      els.themeToggleBtn.setAttribute("aria-pressed", next === "white" ? "true" : "false");
    }
  }

  function toggleTheme() {
    applyTheme(state.theme === "white" ? "black" : "white");
  }

  function isMobileViewport() {
    return window.matchMedia && window.matchMedia("(max-width: 820px)").matches;
  }

  function applyDesktopSidebarState() {
    if (isMobileViewport()) {
      document.body.classList.remove("sidebar-collapsed");
      return;
    }
    document.body.classList.toggle("sidebar-collapsed", state.sidebarCollapsed);
    if (els.sidebarToggleBtn) {
      els.sidebarToggleBtn.setAttribute("aria-expanded", state.sidebarCollapsed ? "false" : "true");
      els.sidebarToggleBtn.setAttribute("aria-label", state.sidebarCollapsed ? "Show sidebar" : "Hide sidebar");
    }
  }

  function closeMobileSidebar() {
    els.sidebar.classList.remove("open");
    els.sidebarBackdrop.hidden = true;
    document.body.classList.remove("sidebar-mobile-open");
    if (isMobileViewport() && els.sidebarToggleBtn) {
      els.sidebarToggleBtn.setAttribute("aria-expanded", "false");
      els.sidebarToggleBtn.setAttribute("aria-label", "Show sidebar");
    }
  }

  function openMobileSidebar() {
    els.sidebar.classList.add("open");
    els.sidebarBackdrop.hidden = false;
    document.body.classList.add("sidebar-mobile-open");
    if (isMobileViewport() && els.sidebarToggleBtn) {
      els.sidebarToggleBtn.setAttribute("aria-expanded", "true");
      els.sidebarToggleBtn.setAttribute("aria-label", "Hide sidebar");
    }
  }

  function toggleSidebar() {
    if (isMobileViewport()) {
      if (els.sidebar.classList.contains("open")) {
        closeMobileSidebar();
      } else {
        openMobileSidebar();
      }
      return;
    }
    state.sidebarCollapsed = !state.sidebarCollapsed;
    localStorage.setItem("sidebar_collapsed", state.sidebarCollapsed ? "1" : "0");
    applyDesktopSidebarState();
  }

  function clearSession() {
    state.token = "";
    state.csrfToken = "";
    state.username = "";
    state.isAdmin = false;
    state.loggedIn = false;
    state.history = [];
    state.prompts = [];
    state.ragDocs = [];
    state.ragIndexStatus = null;
    state.helpConversations = [];
    state.helpActiveConvId = "";
    state.helpMessages = [];
    state.systemOverview = null;
    state.serverReady = false;
    clearReferenceImage(false);
    localStorage.removeItem("auth_token");
    stopStatusPolling();
    stopRagAdminPolling();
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

  function renderAnalysisToTargets(analysis, elapsedSeconds, targets) {
    if (!analysis) {
      targets.container.hidden = true;
      return;
    }
    targets.desc.textContent = analysis.description || "No description detected.";
    targets.time.textContent = typeof elapsedSeconds === "number"
      ? "Analyzed in " + elapsedSeconds.toFixed(1) + "s"
      : "";

    const objects = Array.isArray(analysis.objects) ? analysis.objects : [];
    targets.rowObjects.hidden = objects.length === 0;
    renderChipList(targets.chipsObjects, objects, false);

    const products = Array.isArray(analysis.products) ? analysis.products : [];
    targets.rowProducts.hidden = products.length === 0;
    renderChipList(targets.chipsProducts, products, false);

    const colors = Array.isArray(analysis.main_colors) ? analysis.main_colors : [];
    targets.rowColors.hidden = colors.length === 0;
    renderChipList(targets.chipsColors, colors, true);

    const bg = (analysis.background || "").trim();
    targets.rowBackground.hidden = !bg;
    targets.textBackground.textContent = bg;

    const chars = Array.isArray(analysis.product_characteristics) ? analysis.product_characteristics : [];
    targets.rowCharacteristics.hidden = chars.length === 0;
    renderChipList(targets.chipsCharacteristics, chars, false);

    const comp = (analysis.visual_composition || "").trim();
    targets.rowComposition.hidden = !comp;
    targets.textComposition.textContent = comp;

    targets.container.hidden = false;
  }

  function renderAnalysisCard(analysis, elapsedSeconds) {
    renderAnalysisToTargets(analysis, elapsedSeconds, {
      container: els.refAnalysisCard,
      desc: els.refAnalysisDesc,
      time: els.refAnalysisTime,
      rowObjects: els.refRowObjects,
      chipsObjects: els.refChipsObjects,
      rowProducts: els.refRowProducts,
      chipsProducts: els.refChipsProducts,
      rowColors: els.refRowColors,
      chipsColors: els.refChipsColors,
      rowBackground: els.refRowBackground,
      textBackground: els.refTextBackground,
      rowCharacteristics: els.refRowCharacteristics,
      chipsCharacteristics: els.refChipsCharacteristics,
      rowComposition: els.refRowComposition,
      textComposition: els.refTextComposition
    });

    if (els.analyzeEmptyResult) {
      els.analyzeEmptyResult.hidden = Boolean(analysis);
    }
    renderAnalysisToTargets(analysis, elapsedSeconds, {
      container: els.analyzePageResult,
      desc: els.analyzePageDesc,
      time: els.analyzePageTime,
      rowObjects: els.analyzeRowObjects,
      chipsObjects: els.analyzeChipsObjects,
      rowProducts: els.analyzeRowProducts,
      chipsProducts: els.analyzeChipsProducts,
      rowColors: els.analyzeRowColors,
      chipsColors: els.analyzeChipsColors,
      rowBackground: els.analyzeRowBackground,
      textBackground: els.analyzeTextBackground,
      rowCharacteristics: els.analyzeRowCharacteristics,
      chipsCharacteristics: els.analyzeChipsCharacteristics,
      rowComposition: els.analyzeRowComposition,
      textComposition: els.analyzeTextComposition
    });
  }

  function syncSharedRefControls() {
    const hasUploadedRef = Boolean(state.referenceImageId);
    if (hasUploadedRef && state.referenceUrl) {
      els.analyzePreviewImg.src = state.referenceUrl;
      els.analyzePreviewImg.hidden = false;
      els.analyzeDropHint.hidden = true;
      els.analyzeFileMeta.textContent = (state.referenceWidth && state.referenceHeight)
        ? state.referenceWidth + " x " + state.referenceHeight + " px"
        : "Reference ready";
    } else {
      els.analyzePreviewImg.src = "";
      els.analyzePreviewImg.hidden = true;
      els.analyzeDropHint.hidden = false;
      els.analyzeFileMeta.textContent = "Max 5 MB · JPG, PNG, WEBP";
    }
  }

  async function deleteRemoteReference(imageId) {
    if (!imageId) return;
    try {
      await window.StudioShared.apiFetch("/api/image-analysis/" + encodeURIComponent(imageId), {
        method: "DELETE",
        silentBusyToast: true
      });
    } catch (_err) {
      // Ignore network errors during cleanup
    }
  }

  async function setReferenceImage(file) {
    const activeErrEl = state.route === "analyze" ? els.analyzeError : els.generateError;
    if (!file) {
      showNotice(activeErrEl, "Please select an image file.");
      return;
    }
    if (state.uploadingRef || state.analyzingRef || state.enhancingPrompt || state.generating) {
      return;
    }

    const oldId = state.referenceImageId;
    showNotice(els.generateError, "");
    showNotice(els.analyzeError, "");
    state.uploadingRef = true;
    els.refPreviewRow.hidden = false;
    els.refName.textContent = file.name || "Uploading reference...";
    els.refHint.textContent = "Uploading and validating image...";
    els.analyzeFileMeta.textContent = "Uploading and validating...";
    updateGenerateAvailability();

    try {
      if (oldId) {
        await deleteRemoteReference(oldId);
        state.referenceImageId = "";
        state.referenceUrl = "";
      }

      const formData = new FormData();
      formData.append("image", file, file.name || "reference.png");
      const res = await window.StudioShared.apiFetch("/api/image-analysis/upload", {
        method: "POST",
        body: formData
      });
      if (res.unauthorized) return;
      if (!res.ok) {
        clearReferenceImage(false);
        showNotice(activeErrEl, res.error || "Reference image upload failed.");
        return;
      }

      const data = res.data;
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
      state.referenceAnalysisElapsed = null;

      els.refThumb.src = data.url;
      els.refName.textContent = file.name || "Reference image";
      els.refHint.textContent = (data.width && data.height)
        ? data.width + " x " + data.height + " px · Ready to analyze & generate"
        : "Ready to analyze & generate";
      els.refPreviewRow.hidden = false;
      els.refWorkspacePanel.hidden = false;
      els.refAnalysisCard.hidden = true;
      els.enhancedPromptInput.value = "";
      els.analyzeEnhancedPrompt.value = "";
      els.analyzeResultBox.hidden = true;
      renderAnalysisCard(null, null);
      syncSharedRefControls();
      window.StudioShared.showToast("Reference image uploaded.");
    } catch (_err) {
      clearReferenceImage(false);
      showNotice(activeErrEl, "Network error while uploading reference image.");
    } finally {
      state.uploadingRef = false;
      els.refFileInput.value = "";
      els.analyzeFileInput.value = "";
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
    state.referenceAnalysisElapsed = null;
    els.refThumb.src = "";
    els.refFileInput.value = "";
    els.analyzeFileInput.value = "";
    els.refPreviewRow.hidden = true;
    els.refWorkspacePanel.hidden = true;
    els.refAnalysisCard.hidden = true;
    els.enhancedPromptInput.value = "";
    els.analyzeEnhancedPrompt.value = "";
    els.analyzeResultBox.hidden = true;
    renderAnalysisCard(null, null);
    syncSharedRefControls();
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

  async function refreshAuthProviders() {
    if (!els.googleLoginBtn) return;
    try {
      const res = await window.StudioShared.apiFetch("/api/auth/providers", {
        skipUnauthorizedHandler: true,
        silentBusyToast: true
      });
      if (res.ok && res.data && res.data.google === false) {
        els.googleLoginBtn.hidden = true;
      } else {
        els.googleLoginBtn.hidden = false;
      }
    } catch (_err) {
      // Keep default state on transient failure
    }
  }

  function renderAuthView() {
    els.authScreen.hidden = false;
    els.workspaceShell.hidden = true;
    renderAuthMode();
    refreshAuthProviders();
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
    if (els.userRole) {
      els.userRole.textContent = state.isAdmin ? "Admin" : "Member";
    }
    if (els.navAdminGroup) {
      els.navAdminGroup.hidden = !state.isAdmin;
    }
    if (els.dashAdminLink) {
      els.dashAdminLink.hidden = !state.isAdmin;
      els.dashAdminLink.href = state.dashboards.admin || "/admin";
    }
    if (els.dashMemberLink) {
      els.dashMemberLink.href = state.dashboards.member || "/member";
    }
    if (els.dashOpenRagAdminBtn) {
      els.dashOpenRagAdminBtn.hidden = !state.isAdmin;
    }
    if (els.dashCardRagAdminBtn) {
      els.dashCardRagAdminBtn.hidden = !state.isAdmin;
    }
    if (els.dashPortalTitle) {
      els.dashPortalTitle.textContent = state.isAdmin ? "Admin Dashboard" : "Members Dashboard";
    }
    if (els.dashPortalSubtitle) {
      els.dashPortalSubtitle.textContent = state.isAdmin
        ? "Manage company PDFs for RAG, monitor model readiness, and review studio output."
        : "Use the Helping Agent to learn how our system works, or create and analyze images.";
    }

    const initialView = (document.body.dataset.initialView || "").trim();
    if (!window.location.hash && initialView) {
      if (initialView === "rag-admin" && !state.isAdmin) {
        window.StudioShared.showToast("Admin privileges required for Admin Portal.", "error");
        window.location.hash = "#/dashboard";
      } else {
        window.location.hash = "#/" + initialView;
      }
    }

    applyDesktopSidebarState();
    syncRoute();
    startStatusPolling();
    loadWorkspaceData();
  }

  async function checkSession() {
    try {
      const res = await window.StudioShared.apiFetch("/api/me", {
        skipUnauthorizedHandler: true,
        silentBusyToast: true
      });
      if (!res.ok) {
        clearSession();
        return;
      }
      state.username = res.data.username || "User";
      state.isAdmin = Boolean(res.data.is_admin);
      state.dashboards = res.data.dashboards || state.dashboards;
      state.csrfToken = res.data.csrf_token || "";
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
      const res = await window.StudioShared.apiFetch(endpoint, {
        method: "POST",
        skipUnauthorizedHandler: true,
        body: JSON.stringify({ username: username, password: password })
      });
      if (!res.ok) {
        showNotice(els.authError, res.error || "Authentication failed.");
        return;
      }
      const data = res.data;
      if (data.token) {
        state.token = data.token;
        localStorage.setItem("auth_token", data.token);
      }
      state.username = data.username || username;
      state.isAdmin = Boolean(data.is_admin);
      state.loggedIn = true;
      els.authForm.reset();
      const initialView = (document.body.dataset.initialView || "").trim();
      window.location.hash = initialView ? "#/" + initialView : "#/create";
      await checkSession();
    } catch (_err) {
      showNotice(els.authError, "Network error. Could not reach server.");
    } finally {
      els.authSubmit.disabled = false;
    }
  }

  async function logout() {
    try {
      await window.StudioShared.apiFetch("/api/logout", {
        method: "POST",
        skipUnauthorizedHandler: true,
        silentBusyToast: true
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
    let route = (
      raw === "gallery" ||
      raw === "dashboard" ||
      raw === "analyze" ||
      raw === "help" ||
      raw === "rag-admin"
    ) ? raw : "create";

    if (route === "rag-admin" && !state.isAdmin) {
      window.StudioShared.showToast("Admin privileges required for Admin RAG Dashboard.", "error");
      route = "dashboard";
      window.location.hash = "#/dashboard";
      return;
    }

    state.route = route;

    els.pageDashboard.hidden = route !== "dashboard";
    els.pageCreate.hidden = route !== "create";
    els.pageAnalyze.hidden = route !== "analyze";
    if (els.pageHelp) els.pageHelp.hidden = route !== "help";
    els.pageGallery.hidden = route !== "gallery";
    if (els.pageRagAdmin) els.pageRagAdmin.hidden = route !== "rag-admin";

    const navPairs = [
      [els.navDashboard, "dashboard"],
      [els.navCreate, "create"],
      [els.navAnalyze, "analyze"],
      [els.navHelp, "help"],
      [els.navGallery, "gallery"],
      [els.navRagAdmin, "rag-admin"]
    ];
    navPairs.forEach(function (pair) {
      const btn = pair[0];
      if (!btn) return;
      const active = route === pair[1];
      btn.classList.toggle("active", active);
      if (active) {
        btn.setAttribute("aria-current", "page");
      } else {
        btn.removeAttribute("aria-current");
      }
    });

    if (route !== "rag-admin") {
      stopRagAdminPolling();
    }

    if (route === "gallery") {
      showNotice(els.galleryError, "");
      renderGallery();
    } else if (route === "dashboard") {
      showNotice(els.dashError, "");
      loadSystemOverview();
      renderDashboard();
    } else if (route === "analyze") {
      showNotice(els.analyzeError, "");
      syncSharedRefControls();
      updateGenerateAvailability();
    } else if (route === "help") {
      showNotice(els.helpError, "");
      loadHelpConversations();
      renderHelpMessages();
      if (els.helpInput) els.helpInput.focus();
    } else if (route === "rag-admin") {
      showNotice(els.ragAdminError, "");
      loadAdminRag();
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

  // ---------------- MODEL STATUS & DASHBOARD ----------------
  function updateGenerateAvailability() {
    const busy = state.uploadingRef || state.analyzingRef || state.enhancingPrompt || state.generating;
    const hasText = Boolean(els.promptInput.value.trim());
    const hasEnhanced = Boolean(els.enhancedPromptInput.value.trim());
    const hasAnalyzeOrig = Boolean(els.analyzeOriginalPrompt.value.trim());
    const hasAnalyzeEnh = Boolean(els.analyzeEnhancedPrompt.value.trim());
    const hasUploadedRef = Boolean(state.referenceImageId);

    els.attachBtn.disabled = busy;
    els.analyzeBtn.disabled = busy || !hasUploadedRef;
    els.refReplaceBtn.disabled = busy || !hasUploadedRef;
    els.refClearBtn.disabled = busy || (!hasUploadedRef && !state.uploadingRef);
    els.enhancePromptBtn.disabled = busy || !hasUploadedRef;
    els.strengthSlider.disabled = busy;
    document.querySelectorAll(".ref-size-pill, .analyze-size-pill").forEach(function (btn) {
      btn.disabled = busy;
    });

    els.refGenerateBtn.disabled = busy || !state.serverReady || !hasUploadedRef || (!hasEnhanced && !hasText);
    els.generateBtn.disabled = busy || !state.serverReady || (!hasText && !hasUploadedRef);

    els.analyzePageBtn.disabled = busy || !hasUploadedRef;
    els.analyzeReplaceBtn.disabled = busy || !hasUploadedRef;
    els.analyzeRemoveBtn.disabled = busy || (!hasUploadedRef && !state.uploadingRef);
    els.analyzeEnhanceBtn.disabled = busy || !hasUploadedRef;
    els.analyzeOpenCreateBtn.disabled = busy || !hasUploadedRef;
    els.analyzeStrengthSlider.disabled = busy;
    els.analyzeGenerateBtn.disabled = busy || !state.serverReady || !hasUploadedRef || (!hasAnalyzeEnh && !hasAnalyzeOrig);

    els.analyzeBtn.textContent = state.analyzingRef ? "Analyzing..." : "Analyze Image";
    els.analyzePageBtn.textContent = state.analyzingRef ? "Analyzing..." : "Analyze Image";
    els.enhancePromptBtn.textContent = state.enhancingPrompt ? "Enhancing..." : "Enhance Prompt";
    els.analyzeEnhanceBtn.textContent = state.enhancingPrompt ? "Enhancing..." : "Enhance Prompt";
    els.refGenerateBtn.textContent = state.generating ? "Generating..." : "Generate Image";
    els.analyzeGenerateBtn.textContent = state.generating ? "Generating..." : "Generate Image";
  }

  async function checkStatus() {
    try {
      const res = await window.StudioShared.apiFetch("/api/status", { silentBusyToast: true });
      if (res.unauthorized) return;
      if (!res.ok) throw new Error("status failed");
      const data = res.data;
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
    if (state.serverReady) return;
    if (!state.statusPoller) {
      state.statusPoller = window.StudioShared.createPoller(checkStatus, 3000);
    }
    state.statusPoller.start();
  }

  function stopStatusPolling() {
    if (state.statusPoller) {
      state.statusPoller.stop();
    }
  }

  async function loadSystemOverview() {
    try {
      const res = await window.StudioShared.apiFetch("/api/system/overview", { silentBusyToast: true });
      if (res.unauthorized) return;
      if (!res.ok) {
        showNotice(els.dashError, res.error || "Could not load system overview.");
        return;
      }
      state.systemOverview = res.data;
      renderDashboard();
    } catch (_err) {
      showNotice(els.dashError, "Network error loading dashboard status.");
    }
  }

  function renderDashboard() {
    const ov = state.systemOverview;
    if (ov) {
      const gen = ov.generation || {};
      const genReady = gen.status === "ready";
      els.dashGenBadge.textContent = gen.status || "unknown";
      els.dashGenBadge.classList.toggle("is-ready", genReady);
      els.dashGenTitle.textContent = gen.dtype === "mock" ? "Flux.2 Klein (Preview)" : "Flux.2 Klein";
      els.dashGenMeta.textContent = (gen.device || "Pending") + (gen.dtype ? " · " + gen.dtype : "");

      const ana = ov.analysis || {};
      els.dashAnaBadge.textContent = ana.loaded ? "Loaded" : "Standby";
      els.dashAnaBadge.classList.toggle("is-ready", Boolean(ana.loaded));
      els.dashAnaTitle.textContent = ana.model || "SmolVLM-500M-Instruct";
      els.dashAnaMeta.textContent = (ana.device || "cpu") + " · " + (ana.dtype || "float32") + (ana.loaded ? " · Cached in RAM" : " · Lazy-loaded on first Analyze");

      els.dashLockBadge.textContent = ov.lock_busy ? "Busy" : "Idle";
      els.dashLockBadge.classList.toggle("is-busy", Boolean(ov.lock_busy));
      els.dashLockBadge.classList.toggle("is-ready", !ov.lock_busy);
      els.dashDbValue.textContent = ov.db_backend ? ov.db_backend.toUpperCase() + " Connected" : "Connected";
      els.dashLockMeta.textContent = ov.lock_busy ? "An AI job currently holds the processing lock." : "Processing lock idle · VRAM: " + (ov.vram_gb ? ov.vram_gb + " GB" : "CPU mode");

      const rag = ov.rag || {};
      if (els.dashRagBadge && els.dashRagMeta) {
        const chunkCount = Number(rag.db_active_chunks || 0);
        const hasKnowledge = chunkCount > 0;
        els.dashRagBadge.textContent = rag.model_mismatch ? "Rebuild" : (hasKnowledge ? "Ready" : "Empty KB");
        els.dashRagBadge.classList.toggle("is-ready", hasKnowledge && !rag.model_mismatch);
        els.dashRagBadge.classList.toggle("is-busy", Boolean(rag.model_mismatch));
        els.dashRagMeta.textContent = hasKnowledge
          ? chunkCount + " indexed chunks ready for Helping Agent Q&A."
          : (state.isAdmin
              ? "No PDFs indexed yet. Open Admin RAG to upload company guides."
              : "Ask the Helping Agent once an admin uploads company guides.");
      }
    }

    const totalImgs = state.history.length;
    const totalPrompts = state.prompts.length;
    els.dashLibValue.textContent = totalImgs + (totalImgs === 1 ? " image" : " images");
    els.dashLibMeta.textContent = totalPrompts + " / 20 recent prompts stored";

    els.dashRecentGrid.setAttribute("aria-busy", "true");
    els.dashRecentGrid.textContent = "";
    const recent = state.history.slice(0, 4);
    els.dashRecentEmpty.hidden = recent.length > 0;
    recent.forEach(function (item) {
      const card = document.createElement("article");
      card.className = "dash-recent-card";

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "gallery-thumb-btn";
      btn.title = item.prompt || "View image";
      const img = document.createElement("img");
      img.src = "/outputs/" + encodeURIComponent(item.file);
      img.alt = item.prompt || "Generated image";
      img.loading = "lazy";
      btn.appendChild(img);
      btn.addEventListener("click", function () { openModal(item); });

      const cap = document.createElement("p");
      cap.className = "dash-recent-caption";
      cap.textContent = item.prompt || "Generated image";

      card.appendChild(btn);
      card.appendChild(cap);
      els.dashRecentGrid.appendChild(card);
    });
    els.dashRecentGrid.removeAttribute("aria-busy");
  }

  // ---------------- DATA LOADING ----------------
  async function loadWorkspaceData() {
    await Promise.all([loadHistory(), loadPrompts()]);
    if (state.route === "dashboard") {
      renderDashboard();
    }
  }

  async function loadHistory() {
    els.galleryGrid.setAttribute("aria-busy", "true");
    try {
      const res = await window.StudioShared.apiFetch("/api/history", { silentBusyToast: true });
      if (res.unauthorized || !res.ok) return;
      const items = res.data;
      state.history = Array.isArray(items) ? items : [];
      els.galleryBadge.textContent = String(state.history.length);
      renderGallery();
    } catch (_err) {
      // Quietly ignore transient errors
    } finally {
      els.galleryGrid.removeAttribute("aria-busy");
    }
  }

  async function loadPrompts() {
    els.promptsList.setAttribute("aria-busy", "true");
    try {
      const res = await window.StudioShared.apiFetch("/api/prompts", { silentBusyToast: true });
      if (res.unauthorized || !res.ok) return;
      const items = res.data;
      state.prompts = Array.isArray(items) ? items.slice(0, 20) : [];
      renderPromptsSidebar();
    } catch (_err) {
      // Quietly ignore transient errors
    } finally {
      els.promptsList.removeAttribute("aria-busy");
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
    const activeErrEl = state.route === "analyze" ? els.analyzeError : els.generateError;
    if (!state.referenceImageId || state.analyzingRef || state.generating || state.uploadingRef) return;
    await window.StudioShared.withSubmitLock("analyze", async function () {
      showNotice(els.generateError, "");
      showNotice(els.analyzeError, "");
      state.analyzingRef = true;
      updateGenerateAvailability();

      const startedAt = Date.now();
      els.refHint.textContent = "Analyzing image with SmolVLM... (0s)";
      els.analyzePageTime.textContent = "Analyzing... (0s)";
      const timer = setInterval(function () {
        const sec = Math.floor((Date.now() - startedAt) / 1000);
        els.refHint.textContent = "Analyzing image with SmolVLM... (" + sec + "s)";
        els.analyzePageTime.textContent = "Analyzing... (" + sec + "s)";
      }, 1000);

      try {
        const res = await window.StudioShared.apiFetch("/api/image-analysis/analyze", {
          method: "POST",
          body: JSON.stringify({ image_id: state.referenceImageId })
        });
        if (res.unauthorized) return;
        if (!res.ok) {
          showNotice(activeErrEl, res.error || "Image analysis failed.");
          els.refHint.textContent = "Analysis failed";
          els.analyzePageTime.textContent = "";
          return;
        }
        state.referenceAnalysis = res.data.analysis || null;
        state.referenceAnalysisElapsed = res.data.elapsed_seconds;
        renderAnalysisCard(state.referenceAnalysis, res.data.elapsed_seconds);
        els.refHint.textContent = "Analysis ready · Click Enhance Prompt or Generate";
      } catch (_err) {
        showNotice(activeErrEl, "Network error while analyzing reference image.");
      } finally {
        clearInterval(timer);
        state.analyzingRef = false;
        updateGenerateAvailability();
      }
    });
  }

  async function enhanceReferencePrompt() {
    const isAnalyzeRoute = state.route === "analyze";
    const activeErrEl = isAnalyzeRoute ? els.analyzeError : els.generateError;
    if (!state.referenceImageId || state.enhancingPrompt || state.generating || state.analyzingRef) return;

    await window.StudioShared.withSubmitLock("enhance", async function () {
      showNotice(els.generateError, "");
      showNotice(els.analyzeError, "");
      state.enhancingPrompt = true;
      updateGenerateAvailability();

      try {
        const originalText = isAnalyzeRoute ? els.analyzeOriginalPrompt.value : els.promptInput.value;
        const payload = {
          original_prompt: originalText,
          image_id: state.referenceImageId
        };
        if (state.referenceAnalysis) {
          payload.analysis = state.referenceAnalysis;
        }
        const res = await window.StudioShared.apiFetch("/api/image-analysis/enhance-prompt", {
          method: "POST",
          body: JSON.stringify(payload)
        });
        if (res.unauthorized) return;
        if (!res.ok) {
          showNotice(activeErrEl, res.error || "Could not enhance prompt.");
          return;
        }
        const enhanced = res.data.enhanced_prompt || "";
        els.enhancedPromptInput.value = enhanced;
        els.analyzeEnhancedPrompt.value = enhanced;
      } catch (_err) {
        showNotice(activeErrEl, "Network error while enhancing prompt.");
      } finally {
        state.enhancingPrompt = false;
        updateGenerateAvailability();
      }
    });
  }

  async function submitGenerateWithReference() {
    const isAnalyzeRoute = state.route === "analyze";
    const activeErrEl = isAnalyzeRoute ? els.analyzeError : els.generateError;
    if (!state.serverReady || state.generating || !state.referenceImageId) return;

    const originalPrompt = (isAnalyzeRoute ? els.analyzeOriginalPrompt.value : els.promptInput.value).trim();
    const enhancedPrompt = (isAnalyzeRoute ? els.analyzeEnhancedPrompt.value : els.enhancedPromptInput.value).trim();
    const finalPrompt = enhancedPrompt || originalPrompt;
    if (!finalPrompt) {
      showNotice(activeErrEl, "Write a prompt or click Enhance Prompt first.");
      return;
    }

    const strength = parseFloat(isAnalyzeRoute ? els.analyzeStrengthSlider.value : els.strengthSlider.value) || 0.55;
    const size = state.referenceSize || 512;
    const refPreviewSrc = state.referenceUrl;

    await window.StudioShared.withSubmitLock("generate", async function () {
      showNotice(els.generateError, "");
      showNotice(els.analyzeError, "");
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
      els.analyzeGenStatus.textContent = statusText.textContent;
      genBox.appendChild(spinner);
      genBox.appendChild(statusText);

      pendingArticle.appendChild(promptBox);
      pendingArticle.appendChild(genBox);
      els.createFeed.appendChild(pendingArticle);
      els.createFeed.scrollTop = els.createFeed.scrollHeight;

      state.genTimer = setInterval(function () {
        seconds += 1;
        const msg = baseMsg + "... (" + seconds + "s)";
        statusText.textContent = msg;
        els.analyzeGenStatus.textContent = msg;
      }, 1000);

      try {
        const res = await window.StudioShared.apiFetch("/api/image-generation/generate-with-reference", {
          method: "POST",
          body: JSON.stringify({
            image_id: state.referenceImageId,
            final_prompt: finalPrompt,
            original_prompt: originalPrompt,
            strength: strength,
            width: size,
            height: size
          })
        });
        if (res.unauthorized) return;
        if (!res.ok) {
          pendingArticle.remove();
          if (!els.createFeed.querySelector(".feed-item")) {
            els.emptyStage.hidden = false;
          }
          els.analyzeGenStatus.textContent = "";
          showNotice(activeErrEl, res.error || "Reference image generation failed.");
          return;
        }
        const data = res.data;
        pendingArticle.remove();
        appendFeedItem(data, refPreviewSrc);
        els.analyzeResultImg.src = "/outputs/" + encodeURIComponent(data.file);
        els.analyzeResultDownload.href = "/outputs/" + encodeURIComponent(data.file) + "?download=1";
        els.analyzeResultDownload.download = data.file;
        els.analyzeResultBox.hidden = false;
        els.analyzeGenStatus.textContent = "Generated (" + data.width + "x" + data.height + ")";
        window.StudioShared.showToast("Reference image generated.");
        await loadWorkspaceData();
      } catch (_err) {
        pendingArticle.remove();
        if (!els.createFeed.querySelector(".feed-item")) {
          els.emptyStage.hidden = false;
        }
        els.analyzeGenStatus.textContent = "";
        showNotice(activeErrEl, "Network error while generating image with reference.");
      } finally {
        clearInterval(state.genTimer);
        state.genTimer = null;
        state.generating = false;
        updateGenerateAvailability();
      }
    });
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

    await window.StudioShared.withSubmitLock("generate", async function () {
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
        const res = await window.StudioShared.apiFetch("/api/generate", {
          method: "POST",
          body: JSON.stringify({ prompt: prompt })
        });
        if (res.unauthorized) return;
        if (!res.ok) {
          pendingArticle.remove();
          if (!els.createFeed.querySelector(".feed-item")) {
            els.emptyStage.hidden = false;
          }
          els.promptInput.value = prompt;
          autoResizeTextarea();
          showNotice(els.generateError, res.error || "Image generation failed.");
          return;
        }

        pendingArticle.remove();
        appendFeedItem(res.data, "");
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
    });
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
      const res = await window.StudioShared.apiFetch("/api/image/" + encodeURIComponent(filename), {
        method: "DELETE"
      });
      if (res.unauthorized) return false;
      if (!res.ok) {
        showNotice(els.galleryError, res.error || "Failed to delete image.");
        return false;
      }
      await loadWorkspaceData();
      if (state.modalItem && state.modalItem.file === filename) {
        closeModal();
      }
      window.StudioShared.showToast("Image deleted.");
      return true;
    } catch (_err) {
      showNotice(els.galleryError, "Network error while deleting image.");
      return false;
    }
  }

  // ---------------- MODAL ----------------
  function openModal(item) {
    state.lastFocusedEl = document.activeElement;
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
    els.modalClose.focus();
  }

  function closeModal() {
    const restoreTarget = state.lastFocusedEl;
    els.imageModal.hidden = true;
    state.modalItem = null;
    state.modalDeleteConfirm = false;
    state.lastFocusedEl = null;
    els.modalImage.src = "";
    if (restoreTarget && typeof restoreTarget.focus === "function" && document.contains(restoreTarget)) {
      restoreTarget.focus();
    }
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

    els.sidebarToggleBtn.addEventListener("click", toggleSidebar);
    els.sidebarClose.addEventListener("click", closeMobileSidebar);
    els.sidebarBackdrop.addEventListener("click", closeMobileSidebar);
    if (els.themeToggleBtn) {
      els.themeToggleBtn.addEventListener("click", toggleTheme);
    }
    window.addEventListener("resize", applyDesktopSidebarState);

    els.navDashboard.addEventListener("click", function () {
      setRoute("dashboard");
    });
    els.navCreate.addEventListener("click", startNewGeneration);
    els.navAnalyze.addEventListener("click", function () {
      setRoute("analyze");
    });
    if (els.navHelp) {
      els.navHelp.addEventListener("click", function () {
        setRoute("help");
      });
    }
    els.navGallery.addEventListener("click", function () {
      setRoute("gallery");
    });
    if (els.navRagAdmin) {
      els.navRagAdmin.addEventListener("click", function () {
        setRoute("rag-admin");
      });
    }

    els.dashRefreshBtn.addEventListener("click", loadSystemOverview);
    els.dashOpenCreateBtn.addEventListener("click", function () { setRoute("create"); });
    if (els.dashOpenHelpBtn) {
      els.dashOpenHelpBtn.addEventListener("click", function () { setRoute("help"); });
    }
    if (els.dashCardHelpBtn) {
      els.dashCardHelpBtn.addEventListener("click", function () { setRoute("help"); });
    }
    els.dashOpenAnalyzeBtn.addEventListener("click", function () { setRoute("analyze"); });
    if (els.dashOpenRagAdminBtn) {
      els.dashOpenRagAdminBtn.addEventListener("click", function () { setRoute("rag-admin"); });
    }
    if (els.dashCardRagAdminBtn) {
      els.dashCardRagAdminBtn.addEventListener("click", function () { setRoute("rag-admin"); });
    }
    els.dashOpenGalleryBtn.addEventListener("click", function () { setRoute("gallery"); });

    if (els.helpNewChatBtn) {
      els.helpNewChatBtn.addEventListener("click", function () {
        state.helpActiveConvId = "";
        state.helpMessages = [];
        renderHelpConversations();
        renderHelpMessages();
        if (els.helpInput) els.helpInput.focus();
      });
    }
    if (els.helpStarters) {
      els.helpStarters.addEventListener("click", function (e) {
        const chip = e.target.closest("[data-help-q]");
        if (!chip || !els.helpInput) return;
        els.helpInput.value = chip.getAttribute("data-help-q") || "";
        els.helpInput.focus();
      });
    }
    if (els.helpForm) {
      els.helpForm.addEventListener("submit", submitHelpQuestion);
    }
    if (els.helpInput) {
      els.helpInput.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          els.helpForm.requestSubmit();
        }
      });
    }

    if (els.ragRefreshBtn) {
      els.ragRefreshBtn.addEventListener("click", loadAdminRag);
    }
    if (els.ragRebuildBtn) {
      els.ragRebuildBtn.addEventListener("click", rebuildRagIndex);
    }
    if (els.ragChooseFileBtn) {
      els.ragChooseFileBtn.addEventListener("click", function () {
        els.ragFileInput.click();
      });
    }
    if (els.ragDropzone) {
      els.ragDropzone.addEventListener("click", function () {
        els.ragFileInput.click();
      });
      els.ragDropzone.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          els.ragFileInput.click();
        }
      });
      els.ragDropzone.addEventListener("dragover", function (e) {
        e.preventDefault();
        els.ragDropzone.classList.add("drag-over");
      });
      els.ragDropzone.addEventListener("dragleave", function () {
        els.ragDropzone.classList.remove("drag-over");
      });
      els.ragDropzone.addEventListener("drop", function (e) {
        e.preventDefault();
        els.ragDropzone.classList.remove("drag-over");
        const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (file) uploadRagDocument(file);
      });
    }
    if (els.ragFileInput) {
      els.ragFileInput.addEventListener("change", function () {
        if (els.ragFileInput.files && els.ragFileInput.files[0]) {
          uploadRagDocument(els.ragFileInput.files[0]);
        }
      });
    }
    if (els.ragSearchForm) {
      els.ragSearchForm.addEventListener("submit", runRagSearch);
    }

    els.analyzeDropzone.addEventListener("click", function () {
      els.analyzeFileInput.click();
    });
    els.analyzeDropzone.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        els.analyzeFileInput.click();
      }
    });
    els.analyzeDropzone.addEventListener("dragover", function (e) {
      e.preventDefault();
      els.analyzeDropzone.classList.add("drag-over");
    });
    els.analyzeDropzone.addEventListener("dragleave", function () {
      els.analyzeDropzone.classList.remove("drag-over");
    });
    els.analyzeDropzone.addEventListener("drop", function (e) {
      e.preventDefault();
      els.analyzeDropzone.classList.remove("drag-over");
      const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (file) {
        setReferenceImage(file);
      }
    });
    els.analyzeFileInput.addEventListener("change", function () {
      if (els.analyzeFileInput.files && els.analyzeFileInput.files[0]) {
        setReferenceImage(els.analyzeFileInput.files[0]);
      }
    });
    els.analyzePageBtn.addEventListener("click", analyzeReferenceImage);
    els.analyzeReplaceBtn.addEventListener("click", function () {
      els.analyzeFileInput.click();
    });
    els.analyzeRemoveBtn.addEventListener("click", function () {
      clearReferenceImage(true);
    });
    els.analyzeEnhanceBtn.addEventListener("click", enhanceReferencePrompt);
    els.analyzeGenerateBtn.addEventListener("click", submitGenerateWithReference);
    els.analyzeViewGalleryBtn.addEventListener("click", function () { setRoute("gallery"); });
    els.analyzeOpenCreateBtn.addEventListener("click", function () {
      els.promptInput.value = els.analyzeOriginalPrompt.value;
      els.enhancedPromptInput.value = els.analyzeEnhancedPrompt.value;
      els.strengthSlider.value = els.analyzeStrengthSlider.value;
      els.strengthValue.textContent = els.analyzeStrengthValue.textContent;
      autoResizeTextarea();
      setRoute("create");
      updateGenerateAvailability();
    });
    els.analyzeOriginalPrompt.addEventListener("input", function () {
      els.promptInput.value = els.analyzeOriginalPrompt.value;
      updateGenerateAvailability();
    });
    els.analyzeEnhancedPrompt.addEventListener("input", function () {
      els.enhancedPromptInput.value = els.analyzeEnhancedPrompt.value;
      updateGenerateAvailability();
    });
    els.analyzeStrengthSlider.addEventListener("input", function () {
      const val = parseFloat(els.analyzeStrengthSlider.value) || 0.55;
      els.analyzeStrengthValue.textContent = val.toFixed(2);
      els.strengthSlider.value = els.analyzeStrengthSlider.value;
      els.strengthValue.textContent = val.toFixed(2);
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
      els.analyzeOriginalPrompt.value = els.promptInput.value;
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

    els.enhancedPromptInput.addEventListener("input", function () {
      els.analyzeEnhancedPrompt.value = els.enhancedPromptInput.value;
      updateGenerateAvailability();
    });

    els.strengthSlider.addEventListener("input", function () {
      const val = parseFloat(els.strengthSlider.value) || 0.55;
      els.strengthValue.textContent = val.toFixed(2);
      els.analyzeStrengthSlider.value = els.strengthSlider.value;
      els.analyzeStrengthValue.textContent = val.toFixed(2);
    });

    function syncSizePills(size) {
      state.referenceSize = size;
      document.querySelectorAll(".ref-size-pill, .analyze-size-pill").forEach(function (other) {
        const active = (parseInt(other.dataset.size, 10) || 512) === size;
        other.classList.toggle("active", active);
        other.setAttribute("aria-pressed", active ? "true" : "false");
      });
    }

    document.querySelectorAll(".ref-size-pill, .analyze-size-pill").forEach(function (pill) {
      pill.addEventListener("click", function () {
        syncSizePills(parseInt(pill.dataset.size, 10) || 512);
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
      } else if (e.key === "Tab" && !els.imageModal.hidden) {
        const focusable = Array.from(els.imageModal.querySelectorAll("button:not([disabled]), a[href]"));
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    });
  }

  // ---------------- HELPING AGENT (MEMBERS RAG) ----------------
  function renderHelpConversations() {
    if (!els.helpConvList) return;
    els.helpConvList.textContent = "";
    const items = state.helpConversations || [];
    if (!items.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "No previous questions yet.";
      els.helpConvList.appendChild(p);
      return;
    }
    items.forEach(function (conv) {
      const row = document.createElement("div");
      row.className = "help-conv-item" + (conv.conv_id === state.helpActiveConvId ? " active" : "");

      const titleBtn = document.createElement("button");
      titleBtn.type = "button";
      titleBtn.className = "help-conv-title";
      titleBtn.textContent = conv.title || "Help Session";
      titleBtn.title = conv.title || "Help Session";
      titleBtn.addEventListener("click", function () {
        loadHelpConversation(conv.conv_id);
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "icon-btn";
      delBtn.setAttribute("aria-label", "Delete help session");
      delBtn.textContent = "×";
      delBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        deleteHelpConversation(conv.conv_id);
      });

      row.appendChild(titleBtn);
      row.appendChild(delBtn);
      els.helpConvList.appendChild(row);
    });
  }

  function renderHelpMessages() {
    if (!els.helpMessages) return;
    els.helpMessages.textContent = "";
    const msgs = state.helpMessages || [];
    if (!msgs.length) {
      const empty = document.createElement("div");
      empty.className = "empty-panel";
      empty.textContent = "Ask how image generation, analysis, company rules, or uploaded workflows work. Citations will list the exact document and page.";
      els.helpMessages.appendChild(empty);
      return;
    }

    msgs.forEach(function (m) {
      const wrap = document.createElement("div");
      wrap.className = "help-msg " + (m.role === "user" ? "help-msg-user" : "help-msg-assistant");

      const bubble = document.createElement("div");
      bubble.className = "help-bubble";
      bubble.textContent = m.content || "";
      wrap.appendChild(bubble);

      const sources = Array.isArray(m.sources) ? m.sources : [];
      if (m.role !== "user" && sources.length > 0) {
        const srcRow = document.createElement("div");
        srcRow.className = "help-sources";
        sources.forEach(function (src) {
          const chip = document.createElement("div");
          chip.className = "help-source-chip";
          const pageLabel = src.page_number ? "p." + src.page_number : "excerpt";
          chip.textContent = "[" + src.index + "] " + (src.document_name || "Document") + " (" + pageLabel + ")";
          if (src.excerpt) {
            chip.title = src.excerpt;
          }
          srcRow.appendChild(chip);
        });
        wrap.appendChild(srcRow);
      }

      els.helpMessages.appendChild(wrap);
    });
    els.helpMessages.scrollTop = els.helpMessages.scrollHeight;
  }

  async function loadHelpConversations() {
    try {
      const res = await window.StudioShared.apiFetch("/api/rag/conversations", { silentBusyToast: true });
      if (res.unauthorized || !res.ok) return;
      state.helpConversations = Array.isArray(res.data.conversations) ? res.data.conversations : [];
      renderHelpConversations();
    } catch (_err) {
      // Quietly ignore transient failures
    }
  }

  async function loadHelpConversation(convId) {
    showNotice(els.helpError, "");
    try {
      const res = await window.StudioShared.apiFetch("/api/rag/conversations/" + encodeURIComponent(convId));
      if (res.unauthorized) return;
      if (!res.ok) {
        showNotice(els.helpError, res.error || "Could not load conversation.");
        return;
      }
      const conv = res.data.conversation || {};
      state.helpActiveConvId = conv.conv_id || convId;
      state.helpMessages = Array.isArray(conv.messages) ? conv.messages : [];
      renderHelpConversations();
      renderHelpMessages();
    } catch (_err) {
      showNotice(els.helpError, "Network error loading conversation.");
    }
  }

  async function deleteHelpConversation(convId) {
    showNotice(els.helpError, "");
    try {
      const res = await window.StudioShared.apiFetch("/api/rag/conversations/" + encodeURIComponent(convId), {
        method: "DELETE"
      });
      if (res.unauthorized) return;
      if (!res.ok) {
        showNotice(els.helpError, res.error || "Could not delete session.");
        return;
      }
      if (state.helpActiveConvId === convId) {
        state.helpActiveConvId = "";
        state.helpMessages = [];
      }
      await loadHelpConversations();
      renderHelpMessages();
    } catch (_err) {
      showNotice(els.helpError, "Network error deleting session.");
    }
  }

  async function submitHelpQuestion(e) {
    e.preventDefault();
    if (state.helpSending || !els.helpInput) return;
    const question = els.helpInput.value.trim();
    if (!question) return;

    showNotice(els.helpError, "");
    state.helpSending = true;
    els.helpSendBtn.disabled = true;
    els.helpSendBtn.textContent = "Searching docs...";

    state.helpMessages.push({ role: "user", content: question, sources: [] });
    els.helpInput.value = "";
    renderHelpMessages();

    try {
      const res = await window.StudioShared.apiFetch("/api/rag/chat", {
        method: "POST",
        body: JSON.stringify({
          question: question,
          conv_id: state.helpActiveConvId || null
        })
      });
      if (res.unauthorized) return;
      if (!res.ok) {
        state.helpMessages.pop();
        renderHelpMessages();
        showNotice(els.helpError, res.error || "Helping Agent request failed.");
        return;
      }
      state.helpActiveConvId = res.data.conv_id || state.helpActiveConvId;
      state.helpMessages.push({
        role: "assistant",
        content: res.data.answer || "",
        sources: Array.isArray(res.data.sources) ? res.data.sources : []
      });
      renderHelpMessages();
      await loadHelpConversations();
    } catch (_err) {
      state.helpMessages.pop();
      renderHelpMessages();
      showNotice(els.helpError, "Network error asking Helping Agent.");
    } finally {
      state.helpSending = false;
      els.helpSendBtn.disabled = false;
      els.helpSendBtn.textContent = "Ask Helping Agent";
    }
  }

  // ---------------- ADMIN RAG DASHBOARD ----------------
  function stopRagAdminPolling() {
    if (state.ragAdminPoller) {
      state.ragAdminPoller.stop();
    }
  }

  function renderAdminRag() {
    if (!els.ragDocsTbody) return;
    const docs = state.ragDocs || [];
    const idx = state.ragIndexStatus || {};

    if (els.ragDocCount) {
      els.ragDocCount.textContent = docs.length + (docs.length === 1 ? " doc" : " docs");
    }
    if (els.ragChunkMeta) {
      els.ragChunkMeta.textContent = Number(idx.db_active_chunks || 0) + " active chunks · FAISS vectors: " + Number(idx.vector_count || 0);
    }
    if (els.ragEmbedName && idx.embedding_model) {
      els.ragEmbedName.textContent = idx.embedding_model.split("/").pop();
    }
    if (els.ragSyncBadge) {
      els.ragSyncBadge.textContent = idx.model_mismatch ? "Mismatch" : (idx.in_sync ? "In sync" : "Needs rebuild");
      els.ragSyncBadge.classList.toggle("is-ready", Boolean(idx.in_sync) && !idx.model_mismatch);
      els.ragSyncBadge.classList.toggle("is-busy", Boolean(idx.model_mismatch || !idx.in_sync));
    }

    els.ragDocsEmpty.hidden = docs.length > 0;
    els.ragDocsTableWrap.hidden = docs.length === 0;
    els.ragDocsTbody.textContent = "";

    docs.forEach(function (doc) {
      const tr = document.createElement("tr");

      const tdName = document.createElement("td");
      tdName.textContent = doc.filename || doc.doc_id;
      tr.appendChild(tdName);

      const tdPages = document.createElement("td");
      tdPages.textContent = String(doc.total_pages || 0);
      tr.appendChild(tdPages);

      const tdChunks = document.createElement("td");
      tdChunks.textContent = String(doc.total_chunks || 0);
      tr.appendChild(tdChunks);

      const tdStatus = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = "status-tag" + (doc.status === "ready" ? " is-ready" : (doc.status === "failed" ? " is-busy" : ""));
      badge.textContent = doc.status || "queued";
      if (doc.error_message) {
        badge.title = doc.error_message;
      }
      tdStatus.appendChild(badge);
      tr.appendChild(tdStatus);

      const tdAct = document.createElement("td");
      const actWrap = document.createElement("div");
      actWrap.className = "analyze-action-row";

      const reBtn = document.createElement("button");
      reBtn.type = "button";
      reBtn.className = "btn btn-outline btn-sm";
      reBtn.textContent = "Reprocess";
      reBtn.addEventListener("click", function () { reprocessRagDoc(doc.doc_id); });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-outline btn-sm";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", function () { deleteRagDoc(doc.doc_id); });

      actWrap.appendChild(reBtn);
      actWrap.appendChild(delBtn);
      tdAct.appendChild(actWrap);
      tr.appendChild(tdAct);

      els.ragDocsTbody.appendChild(tr);
    });
  }

  async function loadAdminRag() {
    if (!state.isAdmin) return;
    try {
      const res = await window.StudioShared.apiFetch("/api/rag/admin/documents", { silentBusyToast: true });
      if (res.unauthorized) return;
      if (!res.ok) {
        showNotice(els.ragAdminError, res.error || "Failed loading Admin RAG documents.");
        return;
      }
      state.ragDocs = Array.isArray(res.data.documents) ? res.data.documents : [];
      state.ragIndexStatus = res.data.index || null;
      renderAdminRag();

      const hasPending = state.ragDocs.some(function (d) {
        return d.status === "queued" || d.status === "indexing";
      });
      if (hasPending) {
        if (!state.ragAdminPoller) {
          state.ragAdminPoller = window.StudioShared.createPoller(loadAdminRag, 2000);
        }
        state.ragAdminPoller.start();
      } else {
        stopRagAdminPolling();
      }
    } catch (_err) {
      showNotice(els.ragAdminError, "Network error loading Admin RAG dashboard.");
    }
  }

  async function uploadRagDocument(file) {
    if (!state.isAdmin || !file) return;
    showNotice(els.ragAdminError, "");
    if (els.ragUploadStatus) els.ragUploadStatus.textContent = "Uploading " + file.name + "...";
    if (els.ragChooseFileBtn) els.ragChooseFileBtn.disabled = true;

    const form = new FormData();
    form.append("file", file);
    try {
      const res = await window.StudioShared.apiFetch("/api/rag/admin/documents", {
        method: "POST",
        body: form
      });
      if (res.unauthorized) return;
      if (!res.ok) {
        showNotice(els.ragAdminError, res.error || "Upload failed.");
        if (els.ragUploadStatus) els.ragUploadStatus.textContent = "";
        return;
      }
      if (els.ragUploadStatus) els.ragUploadStatus.textContent = "Queued for indexing: " + file.name;
      window.StudioShared.showToast("Document queued for indexing.");
      await loadAdminRag();
      loadSystemOverview();
    } catch (_err) {
      showNotice(els.ragAdminError, "Network error uploading document.");
      if (els.ragUploadStatus) els.ragUploadStatus.textContent = "";
    } finally {
      if (els.ragChooseFileBtn) els.ragChooseFileBtn.disabled = false;
      if (els.ragFileInput) els.ragFileInput.value = "";
    }
  }

  async function reprocessRagDoc(docId) {
    showNotice(els.ragAdminError, "");
    try {
      const res = await window.StudioShared.apiFetch("/api/rag/admin/documents/" + encodeURIComponent(docId) + "/reprocess", {
        method: "POST"
      });
      if (res.unauthorized) return;
      if (!res.ok) {
        showNotice(els.ragAdminError, res.error || "Reprocess failed.");
        return;
      }
      window.StudioShared.showToast("Document reprocessed.");
      await loadAdminRag();
    } catch (_err) {
      showNotice(els.ragAdminError, "Network error reprocessing document.");
    }
  }

  async function deleteRagDoc(docId) {
    showNotice(els.ragAdminError, "");
    try {
      const res = await window.StudioShared.apiFetch("/api/rag/admin/documents/" + encodeURIComponent(docId), {
        method: "DELETE"
      });
      if (res.unauthorized) return;
      if (!res.ok) {
        showNotice(els.ragAdminError, res.error || "Delete failed.");
        return;
      }
      window.StudioShared.showToast("Document deleted from knowledge base.");
      await loadAdminRag();
      loadSystemOverview();
    } catch (_err) {
      showNotice(els.ragAdminError, "Network error deleting document.");
    }
  }

  async function rebuildRagIndex() {
    showNotice(els.ragAdminError, "");
    if (els.ragRebuildBtn) els.ragRebuildBtn.disabled = true;
    try {
      const res = await window.StudioShared.apiFetch("/api/rag/admin/rebuild", {
        method: "POST"
      });
      if (res.unauthorized) return;
      if (!res.ok) {
        showNotice(els.ragAdminError, res.error || "Index rebuild failed.");
        return;
      }
      window.StudioShared.showToast("FAISS index rebuilt (" + res.data.rebuilt_chunks + " chunks).");
      await loadAdminRag();
    } catch (_err) {
      showNotice(els.ragAdminError, "Network error rebuilding index.");
    } finally {
      if (els.ragRebuildBtn) els.ragRebuildBtn.disabled = false;
    }
  }

  async function runRagSearch(e) {
    e.preventDefault();
    if (!els.ragSearchInput || !els.ragSearchResults) return;
    const query = els.ragSearchInput.value.trim();
    if (!query) return;
    showNotice(els.ragAdminError, "");
    els.ragSearchBtn.disabled = true;
    try {
      const res = await window.StudioShared.apiFetch("/api/rag/admin/search", {
        method: "POST",
        body: JSON.stringify({ query: query, top_k: 5, min_score: 0.0 })
      });
      if (res.unauthorized) return;
      if (!res.ok) {
        showNotice(els.ragAdminError, res.error || "Search failed.");
        return;
      }
      const hits = Array.isArray(res.data.results) ? res.data.results : [];
      els.ragSearchResults.textContent = "";
      if (!hits.length) {
        const empty = document.createElement("p");
        empty.className = "muted";
        empty.textContent = "No matching chunks found.";
        els.ragSearchResults.appendChild(empty);
        return;
      }
      hits.forEach(function (hit) {
        const item = document.createElement("div");
        item.className = "rag-search-hit";
        const head = document.createElement("strong");
        const pageStr = hit.page_number ? " · p." + hit.page_number : "";
        head.textContent = hit.document_name + pageStr + " (score " + Number(hit.score).toFixed(3) + ")";
        const body = document.createElement("p");
        body.className = "muted";
        body.style.margin = "4px 0 0";
        body.textContent = hit.excerpt || "";
        item.appendChild(head);
        item.appendChild(body);
        els.ragSearchResults.appendChild(item);
      });
    } catch (_err) {
      showNotice(els.ragAdminError, "Network error running search.");
    } finally {
      els.ragSearchBtn.disabled = false;
    }
  }

  bindEvents();
  applyTheme(state.theme);
  checkSession();
})();
