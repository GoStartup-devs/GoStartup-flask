/* GoStartup - live updates (CSC 3326 Database Systems, Team 11)
 *
 * PostgreSQL announces every committed change on the channel 'gostartup_changes'
 * (triggers trg_realtime_<table>); the server streams those messages on
 * /api/events (Server-Sent Events). This script listens to that stream:
 *   - a change to "notification" refreshes the unread badge at once;
 *   - a change to a table the current page shows reloads the page, so the
 *     page always matches the database, whoever changed it (another user,
 *     psql, pgAdmin...). While you are typing in a form or a dialog is open,
 *     it does not reload: a message offers a Refresh button instead.
 * The small "Live" pill in the header shows that the stream is connected.
 */
(function () {
  "use strict";
  if (!window.EventSource || !window.JSON) { return; }
  var GoStartup = window.GoStartup = window.GoStartup || {};

  var STREAM_URL = "/api/events";
  var DEBOUNCE_MS = 700;        // several changes in a row -> one refresh
  var NOTE_KEY = "gostartup-live-note";

  // Tables shown by each kind of page (first matching path wins; "*" = all tables)
  var PAGE_TABLES = [
    [/^\/admin/, "*"],
    [/^\/insights/, "*"],
    [/^\/dashboard/, "*"],
    [/^\/projects\/\d+\/manage/, ["project", "application", "membership", "team", "student",
                                  "student_skill", "project_requirement"]],
    [/^\/projects\/(new|\d+\/edit)/, ["skill", "sponsor", "faculty", "organization"]],
    [/^\/projects/, ["project", "project_requirement", "student_project", "startup_project",
                     "application", "team", "membership", "skill", "sponsor", "faculty",
                     "organization", "student", "student_skill"]],
    [/^\/applications/, ["application", "project", "membership", "team", "student_skill",
                         "project_requirement"]],
    [/^\/notifications/, ["notification", "application", "membership", "team", "project"]],
    [/^\/(profile|students)/, ["student", "student_skill", "student_interest", "endorsement",
                               "skill", "project", "membership", "team", "faculty"]],
    [/^\/skills/, ["skill", "student_skill", "project_requirement", "project"]],
    [/^\/$/, ["project", "student", "skill", "application", "project_requirement",
              "notification"]]
  ];

  var LABELS = {
    student: "students", student_interest: "interests", skill: "skills",
    student_skill: "student skills", sponsor: "sponsors", faculty: "faculty",
    organization: "organizations", project: "projects", student_project: "projects",
    startup_project: "projects", project_requirement: "project requirements",
    application: "applications", team: "teams", membership: "team members",
    notification: "notifications", endorsement: "endorsements"
  };

  function tablesForPage() {
    var path = window.location.pathname;
    for (var i = 0; i < PAGE_TABLES.length; i++) {
      if (PAGE_TABLES[i][0].test(path)) { return PAGE_TABLES[i][1]; }
    }
    return [];   // sign-in, registration, error pages: nothing to refresh
  }

  var pageTables = tablesForPage();
  var pending = {};             // tables changed since the last refresh
  var timer = null;
  var leaving = false;          // a form was submitted or a link followed
  var formTouched = false;
  var banner = null;

  function shows(table) {
    return pageTables === "*" || pageTables.indexOf(table) !== -1;
  }

  // Do not pull the page away from someone who is typing or answering a dialog
  function userIsBusy() {
    var el = document.activeElement;
    if (formTouched) { return true; }
    if (el && el.closest && el.closest("form") &&
        /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) { return true; }
    return !!document.querySelector(".modal:not([hidden]), dialog[open]");
  }

  function describe(tables) {
    var names = [];
    Object.keys(tables).forEach(function (t) {
      var label = LABELS[t] || t;
      if (names.indexOf(label) === -1) { names.push(label); }
    });
    return names.join(", ");
  }

  function toast(message, withButton) {
    var stack = document.querySelector(".flash-container");
    if (!stack) {
      stack = document.createElement("div");
      stack.className = "flash-container";
      document.body.appendChild(stack);
    }
    var alert = document.createElement("div");
    alert.className = "alert alert-info live-alert";
    alert.setAttribute("role", "status");
    var text = document.createElement("div");
    text.className = "alert-message";
    text.textContent = message;
    alert.appendChild(text);
    if (withButton) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "btn btn-primary btn-sm live-refresh";
      button.textContent = "Refresh";
      button.addEventListener("click", function () { window.location.reload(); });
      alert.appendChild(button);
    }
    var close = document.createElement("button");
    close.type = "button";
    close.className = "alert-close";
    close.setAttribute("aria-label", "Dismiss message");
    close.textContent = "×";
    close.addEventListener("click", function () {
      if (GoStartup.dismissAlert) { GoStartup.dismissAlert(alert); } else { alert.remove(); }
      if (alert === banner) { banner = null; }
    });
    alert.appendChild(close);
    stack.appendChild(alert);
    if (!withButton) {
      window.setTimeout(function () {
        if (GoStartup.dismissAlert) { GoStartup.dismissAlert(alert); } else { alert.remove(); }
      }, 5000);
    }
    return alert;
  }

  function refreshNow() {
    timer = null;
    if (leaving || !Object.keys(pending).length) { return; }
    var what = describe(pending);
    if (userIsBusy()) {
      if (!banner) {
        banner = toast("This page changed in the database (" + what + "). Refresh when you are ready.", true);
      }
      return;
    }
    try { window.sessionStorage.setItem(NOTE_KEY, what); } catch (e) { /* private mode */ }
    window.location.reload();
  }

  function onChange(event) {
    var change;
    try { change = JSON.parse(event.data); } catch (e) { return; }
    if (!change || !change.table) { return; }
    if (change.table === "notification" && GoStartup.refreshBadge) { GoStartup.refreshBadge(); }
    if (!shows(change.table)) { return; }
    pending[change.table] = true;
    if (timer) { window.clearTimeout(timer); }
    timer = window.setTimeout(refreshNow, DEBOUNCE_MS);
  }

  function setIndicator(on) {
    var pill = document.getElementById("live-indicator");
    if (pill) {
      pill.classList.toggle("is-hidden", !on);
      pill.setAttribute("title", on ? "Live: this page updates when the database changes"
                                    : "Live updates disconnected");
    }
  }

  // After a live reload, say why the page changed
  try {
    var note = window.sessionStorage.getItem(NOTE_KEY);
    if (note) {
      window.sessionStorage.removeItem(NOTE_KEY);
      document.addEventListener("DOMContentLoaded", function () {
        toast("Updated live: " + note + " changed in the database.", false);
      });
    }
  } catch (e) { /* private mode */ }

  document.addEventListener("submit", function () { leaving = true; }, true);
  window.addEventListener("pagehide", function () { leaving = true; });
  document.addEventListener("input", function (event) {
    if (event.target && event.target.closest && event.target.closest("form[method='post'], form[method='POST']")) {
      formTouched = true;
    }
  }, true);

  var source = new EventSource(STREAM_URL);
  source.addEventListener("open", function () { setIndicator(true); });
  source.addEventListener("error", function () { setIndicator(false); });
  source.addEventListener("change", onChange);
  window.addEventListener("pagehide", function () { source.close(); });
  GoStartup.liveSource = source;
}());
