(function (global) {
  "use strict";

  const activeLocks = Object.create(null);
  let authTokenGetter = function () { return ""; };
  let csrfTokenGetter = function () { return ""; };
  let unauthorizedHandler = function () {};

  function configure(opts) {
    if (!opts) return;
    if (typeof opts.getAuthToken === "function") authTokenGetter = opts.getAuthToken;
    if (typeof opts.getCsrfToken === "function") csrfTokenGetter = opts.getCsrfToken;
    if (typeof opts.onUnauthorized === "function") unauthorizedHandler = opts.onUnauthorized;
  }

  function escapeText(value) {
    if (value === null || value === undefined) return "";
    return String(value);
  }

  function buildAuthHeaders(extra, method) {
    const headers = Object.assign({}, extra || {});
    const token = authTokenGetter();
    if (token) {
      headers["Authorization"] = "Bearer " + token;
    }
    const upper = String(method || "GET").toUpperCase();
    const csrf = csrfTokenGetter();
    if (csrf && upper !== "GET" && upper !== "HEAD" && upper !== "OPTIONS") {
      headers["X-CSRF-Token"] = csrf;
    }
    return headers;
  }

  function showToast(message, variant) {
    const region = document.getElementById("toast-region");
    if (!region || !message) return;

    const item = document.createElement("div");
    item.className = "toast-item" + (variant === "error" ? " toast-error" : "");
    item.setAttribute("role", "status");
    item.textContent = escapeText(message);
    region.appendChild(item);

    setTimeout(function () {
      item.remove();
    }, 4200);
  }

  async function apiFetch(url, options) {
    const opts = Object.assign({}, options || {});
    const method = (opts.method || "GET").toUpperCase();
    const isFormData = typeof FormData !== "undefined" && opts.body instanceof FormData;

    const headers = buildAuthHeaders(opts.headers, method);
    if (!isFormData && opts.body && typeof opts.body === "string" && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }

    const res = await fetch(url, Object.assign({}, opts, {
      method: method,
      headers: headers,
      credentials: "same-origin"
    }));

    if (res.status === 401 && !opts.skipUnauthorizedHandler) {
      unauthorizedHandler();
      return { ok: false, status: 401, data: { error: "Authentication required." }, unauthorized: true };
    }

    const data = await res.json().catch(function () { return {}; });
    if (!res.ok) {
      let msg = data.error || ("Request failed (" + res.status + ").");
      if (res.status === 429) {
        msg = data.error || "Server is busy with another AI job. Please retry shortly.";
        if (!opts.silentBusyToast) {
          showToast(msg, "error");
        }
      } else if (res.status === 503 && !opts.silentBusyToast) {
        showToast(msg, "error");
      }
      return { ok: false, status: res.status, data: data, error: msg, unauthorized: false };
    }

    return { ok: true, status: res.status, data: data, error: "", unauthorized: false };
  }

  async function withSubmitLock(key, fn) {
    if (activeLocks[key]) {
      return { skipped: true };
    }
    activeLocks[key] = true;
    try {
      const result = await fn();
      return { skipped: false, result: result };
    } finally {
      delete activeLocks[key];
    }
  }

  function createPoller(callback, intervalMs) {
    let timer = null;
    return {
      start: function () {
        if (timer) return;
        callback();
        timer = setInterval(callback, intervalMs || 3000);
      },
      stop: function () {
        if (timer) {
          clearInterval(timer);
          timer = null;
        }
      },
      isRunning: function () {
        return timer !== null;
      }
    };
  }

  global.StudioShared = {
    configure: configure,
    escapeText: escapeText,
    buildAuthHeaders: buildAuthHeaders,
    showToast: showToast,
    apiFetch: apiFetch,
    withSubmitLock: withSubmitLock,
    createPoller: createPoller
  };
})(window);
