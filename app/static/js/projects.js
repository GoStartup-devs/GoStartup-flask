/* GoStartup - behaviours of the project form and the project manage page.
 * Vanilla JavaScript, no dependencies. Loaded only by projects/form.html and
 * projects/manage.html. Every feature is optional: the pages work without it
 * (the server validates everything again).
 *
 *  - requirements editor  (#req-editor): add / remove rows, re-index the
 *    req-<n>-skill_id / req-<n>-min_proficiency / req-<n>-is_mandatory names
 *    to 0..k-1, keep data-next-index up to date, max 10 rows, flag duplicates
 *  - project type radios  ([data-project-type]): show the course or the company field
 *  - team name preview    ([data-project-team-name]): default "<title> Core Team"
 *  - character counters   ([data-project-counter])
 *  - manage page          ([data-team-select]): "new team" name input
 *  - segmented radios and chip filters: keep .is-active in sync with the input
 *  - dashboards           ([data-greeting]): "Good morning/afternoon/evening,"
 *  - my applications      ([data-app-breakdown]): client-side status filter of
 *    the rows already on the page (no extra request, no extra data)
 */
(function () {
  "use strict";

  var INDEX_RE = /^req-(?:\d+|__INDEX__)-/;

  function toArray(list) {
    return Array.prototype.slice.call(list);
  }

  /* ------------------------------------------------------------------
   * Requirements editor
   * ------------------------------------------------------------------ */
  function initRequirements(editor) {
    var rowsBox = editor.querySelector(".req-rows");
    var template = editor.querySelector("template");
    var addBtn = editor.querySelector("[data-req-add]");
    var countEl = editor.querySelector("[data-req-count]");
    var dupEl = editor.querySelector("[data-req-duplicate]");
    var max = parseInt(editor.getAttribute("data-req-max"), 10) || 10;
    if (!rowsBox) { return; }

    function rows() {
      return toArray(rowsBox.querySelectorAll("[data-req-row]"));
    }

    /* Give every row the index of its position: req-0-..., req-1-... */
    function reindex() {
      rows().forEach(function (row, i) {
        toArray(row.querySelectorAll("[name], [id], label[for]")).forEach(function (el) {
          ["name", "id", "for"].forEach(function (attr) {
            var value = el.getAttribute(attr);
            if (value && INDEX_RE.test(value)) {
              el.setAttribute(attr, value.replace(INDEX_RE, "req-" + i + "-"));
            }
          });
        });
        var num = row.querySelector("[data-req-num]");
        if (num) { num.textContent = String(i + 1); }
        var remove = row.querySelector("[data-req-remove]");
        if (remove) { remove.setAttribute("aria-label", "Remove skill " + (i + 1)); }
      });
      editor.setAttribute("data-next-index", String(rows().length));
      refresh();
    }

    /* Summary line, duplicate highlighting and the 10-row limit. */
    function refresh() {
      var list = rows();
      var bySkill = {};
      var filled = 0;
      var mandatory = 0;
      var duplicates = false;

      list.forEach(function (row) {
        row.classList.remove("req-row-dup");
        var skill = row.querySelector("[data-req-skill]");
        var value = skill ? skill.value : "";
        if (!value) { return; }
        filled += 1;
        var box = row.querySelector('input[type="checkbox"]');
        if (box && box.checked) { mandatory += 1; }
        (bySkill[value] = bySkill[value] || []).push(row);
      });
      Object.keys(bySkill).forEach(function (key) {
        if (bySkill[key].length > 1) {
          duplicates = true;
          bySkill[key].forEach(function (row) { row.classList.add("req-row-dup"); });
        }
      });

      if (dupEl) { dupEl.classList.toggle("is-hidden", !duplicates); }
      if (countEl) {
        countEl.textContent = filled + (filled === 1 ? " skill" : " skills") +
          " · " + mandatory + " mandatory";
      }
      if (addBtn) {
        var full = list.length >= max;
        addBtn.disabled = full;
        addBtn.title = full ? "A project can list at most " + max + " required skills." : "";
      }
      return duplicates;
    }

    function addRow() {
      if (!template || rows().length >= max) { return; }
      var index = parseInt(editor.getAttribute("data-next-index"), 10);
      if (isNaN(index)) { index = rows().length; }
      var holder = document.createElement("div");
      holder.innerHTML = template.innerHTML.split("__INDEX__").join(String(index)).trim();
      var row = holder.firstElementChild;
      if (!row) { return; }
      row.classList.add("req-row-new");
      rowsBox.appendChild(row);
      reindex();
      var skill = row.querySelector("[data-req-skill]");
      if (skill) { skill.focus(); }
    }

    function removeRow(row) {
      if (!row) { return; }
      if (rows().length <= 1) {
        /* Keep one row so the editor never disappears: reset it instead. */
        var skill = row.querySelector("[data-req-skill]");
        var level = row.querySelector('select[name$="-min_proficiency"]');
        var box = row.querySelector('input[type="checkbox"]');
        if (skill) { skill.value = ""; skill.focus(); }
        if (level) { level.value = "3"; }
        if (box) { box.checked = true; }
        refresh();
        return;
      }
      var neighbour = row.nextElementSibling || row.previousElementSibling;
      row.parentNode.removeChild(row);
      reindex();
      var focusTarget = (neighbour && neighbour.querySelector("[data-req-skill]")) || addBtn;
      if (focusTarget) { focusTarget.focus(); }
    }

    if (addBtn) { addBtn.addEventListener("click", addRow); }
    rowsBox.addEventListener("click", function (event) {
      var button = event.target.closest("[data-req-remove]");
      if (button) {
        event.preventDefault();
        removeRow(button.closest("[data-req-row]"));
      }
    });
    rowsBox.addEventListener("change", refresh);

    var form = editor.closest("form");
    if (form) {
      form.addEventListener("submit", function (event) {
        if (refresh()) {
          event.preventDefault();
          var first = rowsBox.querySelector(".req-row-dup [data-req-skill]");
          if (first) { first.focus(); }
        }
      });
    }

    reindex();
  }

  /* ------------------------------------------------------------------
   * Project type: show the course name or the company name field
   * ------------------------------------------------------------------ */
  function initTypeToggle(form) {
    var radios = toArray(form.querySelectorAll("[data-project-type]"));
    if (!radios.length) { return; }

    function apply() {
      var value = "";
      radios.forEach(function (radio) { if (radio.checked) { value = radio.value; } });
      form.classList.toggle("project-type-is-student", value === "student");
      form.classList.toggle("project-type-is-startup", value === "startup");
    }
    radios.forEach(function (radio) { radio.addEventListener("change", apply); });
    apply();
  }

  /* ------------------------------------------------------------------
   * Default team name preview: (title + " Core Team")[:50]
   * ------------------------------------------------------------------ */
  function initTeamPreview(form) {
    var title = form.querySelector("[data-project-title]");
    var team = form.querySelector("[data-project-team-name]");
    var label = form.querySelector("[data-project-team-default]");
    if (!title || !team) { return; }

    function update() {
      var text = title.value.trim();
      var value = text ? (text + " Core Team").slice(0, 50) : "Your project title + Core Team";
      team.setAttribute("placeholder", value);
      if (label) { label.textContent = value; }
    }
    title.addEventListener("input", update);
    update();
  }

  /* ------------------------------------------------------------------
   * Character counters: <span data-project-counter="description" data-max="500">
   * ------------------------------------------------------------------ */
  function initCounters(root) {
    toArray(root.querySelectorAll("[data-project-counter]")).forEach(function (counter) {
      var field = document.getElementById(counter.getAttribute("data-project-counter"));
      var max = parseInt(counter.getAttribute("data-max"), 10) || 0;
      if (!field || !max) { return; }

      function update() {
        var length = field.value.length;
        counter.textContent = length + " / " + max;
        counter.classList.toggle("is-near", length >= max * 0.9 && length < max);
        counter.classList.toggle("is-full", length >= max);
      }
      field.addEventListener("input", update);
      update();
    });
  }

  /* ------------------------------------------------------------------
   * Manage page: team select with a "new" option
   * ------------------------------------------------------------------ */
  function initTeamSelects(root) {
    toArray(root.querySelectorAll("[data-team-select]")).forEach(function (select) {
      var form = select.closest("form");
      if (!form) { return; }
      var input = form.querySelector("[data-team-new] input");

      function apply(focus) {
        var isNew = select.value === "new";
        form.classList.toggle("team-new-active", isNew);
        if (input) {
          input.required = isNew;
          if (isNew && focus) { input.focus(); }
        }
      }
      select.addEventListener("change", function () { apply(true); });
      apply(false);
    });
  }

  /* ------------------------------------------------------------------
   * Segmented radio groups and chip filters: the label that holds the
   * checked input gets .is-active (the server renders the initial state).
   * ------------------------------------------------------------------ */
  function initToggleLabels(root) {
    var labels = toArray(root.querySelectorAll(".segmented__item, .chip-filter"));
    labels.forEach(function (label) {
      var input = label.querySelector('input[type="radio"], input[type="checkbox"]');
      if (!input) { return; }
      input.addEventListener("change", function () {
        var group = input.type === "radio" && input.form ?
          toArray(input.form.querySelectorAll('input[type="radio"][name="' + input.name + '"]')) : [input];
        group.forEach(function (other) {
          var holder = other.closest(".segmented__item, .chip-filter");
          if (holder) { holder.classList.toggle("is-active", other.checked); }
        });
      });
    });
  }

  /* ------------------------------------------------------------------
   * Greeting by local time of day
   * ------------------------------------------------------------------ */
  function initGreeting(root) {
    toArray(root.querySelectorAll("[data-greeting]")).forEach(function (el) {
      var hour = new Date().getHours();
      el.textContent = hour < 12 ? "Good morning," : (hour < 18 ? "Good afternoon," : "Good evening,");
    });
  }

  /* ------------------------------------------------------------------
   * My applications: filter the breakdown rows by status in the browser.
   * Only when the page holds every application (status filter "all");
   * otherwise the segmented items stay plain links to ?status=...
   * ------------------------------------------------------------------ */
  function initBreakdown(card) {
    if (card.getAttribute("data-app-full") !== "1") { return; }
    var items = toArray(card.querySelectorAll("[data-app-filter]"));
    var rows = toArray(card.querySelectorAll("[data-status]"));
    var total = card.querySelector("[data-app-total]");
    var unit = card.querySelector("[data-app-unit]");
    var empty = card.querySelector("[data-app-empty]");

    function show(key) {
      var visible = 0;
      rows.forEach(function (row) {
        var on = key === "all" || row.getAttribute("data-status") === key;
        row.classList.toggle("is-hidden", !on);
        if (on) { visible += 1; }
      });
      items.forEach(function (item) {
        var active = item.getAttribute("data-app-filter") === key;
        item.classList.toggle("is-active", active);
        if (active) { item.setAttribute("aria-current", "true"); } else { item.removeAttribute("aria-current"); }
      });
      if (total) { total.textContent = String(visible); }
      if (unit) { unit.textContent = visible === 1 ? " application" : " applications"; }
      if (empty) { empty.classList.toggle("is-hidden", visible > 0 || rows.length === 0); }
    }
    items.forEach(function (item) {
      item.addEventListener("click", function (event) {
        event.preventDefault();
        show(item.getAttribute("data-app-filter"));
      });
    });
  }

  function init() {
    var editor = document.getElementById("req-editor");
    if (editor) { initRequirements(editor); }

    var form = document.getElementById("project-form");
    if (form) {
      initTypeToggle(form);
      initTeamPreview(form);
    }
    initCounters(document);
    initTeamSelects(document);
    initToggleLabels(document);
    initGreeting(document);
    toArray(document.querySelectorAll("[data-app-breakdown]")).forEach(initBreakdown);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
}());
