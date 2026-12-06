/* GoStartup - shared behaviours, loaded on every page
 * (docs/CONTRACT.md section 7.7, docs/DESIGN.md sections 2.1-2.3).
 *
 * Hooks (all driven by markup, no inline handlers):
 *   #nav-unread-badge[data-url]  poll the unread count every 30 s ("9+" above 9,
 *                                hidden at 0); the contract id #notif-badge works too
 *   form[data-confirm]           confirmation modal before submitting (falls back to
 *                                a normal submit without JavaScript)
 *   [data-autosubmit]            submit the parent form when the field changes
 *   .alert-close                 dismiss a toast (success/info fade out after 6 s)
 *   .nav-toggle                  open/close the navigation drawer (.navbar.nav-open)
 *   [data-fill-email]            demo account rows fill the sign-in form
 *   [data-back]                  go back in the browser history
 *   [data-reload]                reload the page (offline page "Try again")
 *   meta[name=gostartup-sw]      register the service worker (installable app, PWA)
 *   [data-install-app]           "Install the app" button, shown when the browser
 *                                fires beforeinstallprompt
 * API: GoStartup.csrfToken(), GoStartup.confirm(message, options) -> Promise<boolean>
 */
(function () {
  "use strict";

  var GoStartup = window.GoStartup = window.GoStartup || {};
  var root = document.documentElement;
  root.classList.add("js");

  var POLL_INTERVAL = 30000;
  var ALERT_TIMEOUT = 6000;
  var FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), ' +
                  'select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

  GoStartup.csrfToken = function () {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  };

  function closest(el, selector) {
    while (el && el.nodeType === 1) {
      if (el.matches(selector)) { return el; }
      el = el.parentElement;
    }
    return null;
  }

  /* ---- Toasts (flash messages) ---------------------------------------- */
  function dismissAlert(alert) {
    if (!alert || alert.classList.contains("is-leaving")) { return; }
    alert.classList.add("is-leaving");
    window.setTimeout(function () {
      var container = alert.parentElement;
      alert.remove();
      if (container && container.classList.contains("flash-container") &&
          !container.querySelector(".alert")) {
        container.remove();
      }
    }, 220);
  }
  GoStartup.dismissAlert = dismissAlert;

  function scheduleFade(alert) {
    var timer = null;
    var start = function () {
      timer = window.setTimeout(function () { dismissAlert(alert); }, ALERT_TIMEOUT);
    };
    var stop = function () { window.clearTimeout(timer); };
    alert.addEventListener("mouseenter", stop);
    alert.addEventListener("focusin", stop);
    alert.addEventListener("mouseleave", start);
    alert.addEventListener("focusout", start);
    start();
  }

  /* ---- Navigation drawer ---------------------------------------------- */
  function setNavOpen(navbar, open, focusFirst) {
    navbar.classList.toggle("nav-open", open);
    var toggle = navbar.querySelector(".nav-toggle");
    if (toggle) {
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    }
    if (open && focusFirst) {
      var first = navbar.querySelector(".nav-drawer " + FOCUSABLE.split(",")[0]);
      if (first) { first.focus(); }
    }
  }

  /* ---- Confirmation modal --------------------------------------------- */
  var modal = null;
  var modalState = null;

  function buildModal() {
    var el = document.createElement("div");
    el.className = "modal";
    el.hidden = true;
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.setAttribute("aria-labelledby", "modal-title");
    el.setAttribute("aria-describedby", "modal-desc");
    el.innerHTML =
      '<div class="modal__backdrop" data-modal-cancel></div>' +
      '<div class="modal__sheet">' +
      '  <span class="modal__icon" aria-hidden="true"><svg width="28" height="28" viewBox="0 0 24 24" fill="none" ' +
      'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M12 3.5l9.5 16.5h-19z"/><path d="M12 10v4.5M12 17.2h.01"/></svg></span>' +
      '  <h2 class="modal__title" id="modal-title"></h2>' +
      '  <p class="modal__desc" id="modal-desc"></p>' +
      '  <button type="button" class="btn btn-primary btn-lg btn-block" data-modal-confirm></button>' +
      '  <button type="button" class="btn btn-link modal__cancel" data-modal-cancel>Cancel</button>' +
      '</div>';
    document.body.appendChild(el);
    return el;
  }

  function splitMessage(message) {
    // "Remove this skill? Its endorsements will be removed too." ->
    // title "Remove this skill?", description "Its endorsements will be removed too."
    var match = /^(.+?[?.!])\s+(.+)$/.exec(message);
    if (match) { return { title: match[1], desc: match[2] }; }
    return { title: message, desc: "Please confirm to continue." };
  }

  function closeModal(result) {
    if (!modal || modal.hidden || !modalState) { return; }
    var state = modalState;
    modalState = null;
    modal.hidden = true;
    root.classList.remove("modal-open");
    document.removeEventListener("keydown", trapKeys, true);
    if (state.returnFocus && document.body.contains(state.returnFocus)) {
      state.returnFocus.focus();
    }
    state.resolve(result);
  }

  function trapKeys(event) {
    if (!modal || modal.hidden) { return; }
    if (event.key === "Escape") {
      event.preventDefault();
      closeModal(false);
      return;
    }
    if (event.key !== "Tab") { return; }
    var items = modal.querySelectorAll(FOCUSABLE);
    if (!items.length) { return; }
    var first = items[0];
    var last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    } else if (!modal.contains(document.activeElement)) {
      event.preventDefault();
      first.focus();
    }
  }

  GoStartup.confirm = function (message, options) {
    options = options || {};
    if (!modal) { modal = buildModal(); }
    if (modalState) { closeModal(false); }
    var parts = splitMessage(String(message || "Are you sure?"));
    modal.querySelector(".modal__title").textContent = options.title || parts.title;
    modal.querySelector(".modal__desc").textContent = options.description || parts.desc;
    modal.querySelector("[data-modal-confirm]").textContent = options.confirmLabel || "Confirm";
    return new Promise(function (resolve) {
      modalState = { resolve: resolve, returnFocus: options.returnFocus || document.activeElement };
      modal.hidden = false;
      root.classList.add("modal-open");
      document.addEventListener("keydown", trapKeys, true);
      modal.querySelector("[data-modal-confirm]").focus();
    });
  };

  /* ---- Delegated events ----------------------------------------------- */
  document.addEventListener("click", function (event) {
    var target = event.target;

    if (modal && !modal.hidden && modal.contains(target)) {
      if (closest(target, "[data-modal-confirm]")) { closeModal(true); }
      else if (closest(target, "[data-modal-cancel]")) { closeModal(false); }
      return;
    }

    var closeBtn = closest(target, ".alert-close");
    if (closeBtn) {
      dismissAlert(closest(closeBtn, ".alert"));
      return;
    }

    var toggle = closest(target, ".nav-toggle");
    if (toggle) {
      var navbar = closest(toggle, ".navbar");
      if (navbar) {
        var opening = !navbar.classList.contains("nav-open");
        setNavOpen(navbar, opening, opening && event.detail === 0);
      }
      return;
    }

    var fill = closest(target, "[data-fill-email]");
    if (fill) {
      var email = document.getElementById("email");
      if (email) { email.value = fill.getAttribute("data-fill-email"); }
      var kind = document.querySelector('input[name="kind"][value="' + fill.getAttribute("data-fill-kind") + '"]');
      if (kind) { kind.checked = true; }
      // the row's own form then signs in (one click, as in the contract)
    }

    var reload = closest(target, "[data-reload]");
    if (reload) {
      event.preventDefault();
      window.location.reload();
      return;
    }

    var install = closest(target, "[data-install-app]");
    if (install) {
      promptInstall();
      return;
    }

    var back = closest(target, "[data-back]");
    if (back) {
      event.preventDefault();
      if (window.history.length > 1) {
        window.history.back();
      } else if (back.getAttribute("href")) {
        window.location.href = back.getAttribute("href");
      }
      return;
    }

    // click outside an open drawer closes it
    var open = document.querySelector(".navbar.nav-open");
    if (open && !closest(target, ".nav-drawer")) { setNavOpen(open, false); }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape" || (modal && !modal.hidden)) { return; }
    var navbar = document.querySelector(".navbar.nav-open");
    if (navbar) {
      setNavOpen(navbar, false);
      var toggle = navbar.querySelector(".nav-toggle");
      if (toggle) { toggle.focus(); }
    }
  });

  // Confirmation for destructive forms (capture phase, runs first).
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || form.nodeName !== "FORM") { return; }
    var submitter = event.submitter || null;
    var message = form.getAttribute("data-confirm");
    if (!message && submitter && submitter.hasAttribute("data-confirm")) {
      message = submitter.getAttribute("data-confirm");
    }
    if (!message) { return; }
    if (form.getAttribute("data-confirmed") === "1") {
      form.removeAttribute("data-confirmed");
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    var label = submitter ? (submitter.textContent || "").trim() : "";
    GoStartup.confirm(message, {
      confirmLabel: label || "Confirm",
      returnFocus: submitter || document.activeElement
    }).then(function (ok) {
      if (!ok) { return; }
      form.setAttribute("data-confirmed", "1");
      if (typeof form.requestSubmit === "function") {
        form.requestSubmit(submitter && submitter.form === form ? submitter : undefined);
      } else {
        form.removeAttribute("data-confirmed");
        form.submit();
      }
    });
  }, true);

  // Submit the parent form when a [data-autosubmit] field changes.
  document.addEventListener("change", function (event) {
    var field = event.target;
    if (!field || !field.hasAttribute || !field.hasAttribute("data-autosubmit")) { return; }
    var form = field.form || closest(field, "form");
    if (!form) { return; }
    if (typeof form.requestSubmit === "function") {
      form.requestSubmit();
    } else {
      form.submit();
    }
  });

  /* ---- Unread notifications badge ------------------------------------- */
  function startBadgePolling() {
    var badge = document.getElementById("nav-unread-badge") || document.getElementById("notif-badge");
    if (!badge || !window.fetch) { return; }
    var url = badge.getAttribute("data-url");
    if (!url) { return; }
    var text = document.getElementById("nav-unread-text");
    var timer = null;
    var stopped = false;

    function render(count) {
      badge.textContent = count > 9 ? "9+" : String(count);
      badge.classList.toggle("is-hidden", count === 0);
      if (text) { text.textContent = count + " unread notification" + (count === 1 ? "" : "s"); }
    }

    function stop() {
      stopped = true;
      window.clearInterval(timer);
    }

    function refresh() {
      if (stopped || document.hidden) { return; }
      window.fetch(url, {
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Accept": "application/json" }
      }).then(function (response) {
        if (!response.ok) { throw new Error("HTTP " + response.status); }
        return response.json();
      }).then(function (data) {
        var count = parseInt(data && data.unread, 10);
        if (isNaN(count) || count < 0) { throw new Error("Bad payload"); }
        render(count);
      }).catch(stop);   // stop silently on any error
    }

    GoStartup.refreshBadge = refresh;   // used by live.js when notifications change
    timer = window.setInterval(refresh, POLL_INTERVAL);
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) { refresh(); }
    });
  }

  /* ---- Installable app (PWA) ------------------------------------------ */
  // The service worker is served at the site root (/sw.js) so that it controls
  // every page. Browsers only allow it on https:// or http://localhost.
  // data-sw on <html> ("registered" / "failed" / "unsupported") helps testing.
  function registerServiceWorker() {
    var meta = document.querySelector('meta[name="gostartup-sw"]');
    if (!meta) { return; }
    if (!("serviceWorker" in navigator) || !window.isSecureContext) {
      root.setAttribute("data-sw", "unsupported");
      return;
    }
    navigator.serviceWorker.register(meta.getAttribute("content"), { scope: "/" })
      .then(function (registration) {
        GoStartup.serviceWorker = registration;
        root.setAttribute("data-sw", "registered");
      })
      .catch(function () { root.setAttribute("data-sw", "failed"); });
  }

  var installPrompt = null;

  function showInstallButtons(show) {
    var buttons = document.querySelectorAll("[data-install-app]");
    for (var i = 0; i < buttons.length; i++) { buttons[i].hidden = !show; }
  }

  function promptInstall() {
    if (!installPrompt) { return; }
    var promptEvent = installPrompt;
    installPrompt = null;
    showInstallButtons(false);
    promptEvent.prompt();
  }

  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();          // show our own "Install the app" item instead
    if (document.documentElement.getAttribute("data-client") === "desktop") {
      return;                        // the desktop app is already installed: never offer it
    }
    installPrompt = event;
    showInstallButtons(true);
  });
  window.addEventListener("appinstalled", function () {
    installPrompt = null;
    showInstallButtons(false);
  });

  /* ---- Init ------------------------------------------------------------ */
  function init() {
    var alerts = document.querySelectorAll(".alert-success, .alert-info");
    for (var i = 0; i < alerts.length; i++) { scheduleFade(alerts[i]); }
    startBadgePolling();
  }

  if (document.readyState === "complete") {
    registerServiceWorker();
  } else {
    window.addEventListener("load", registerServiceWorker);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
