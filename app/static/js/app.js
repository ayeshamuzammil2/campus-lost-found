/* CampusFinder front-end behaviour: theme, toasts, modals, validation, notifications. */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const csrf = () => (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  const ICONS = {
    success: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/></svg>',
    error: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="m15 9-6 6M9 9l6 6"/></svg>',
    info: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>'
  };

  /* ---------- theme ---------- */
  const root = document.documentElement;
  function setTheme(t) { root.setAttribute("data-theme", t); try { localStorage.setItem("cf-theme", t); } catch (e) {} syncThemeButtons(); }
  function syncThemeButtons() {
    const dark = root.getAttribute("data-theme") === "dark";
    $$("[data-theme-toggle]").forEach(b => { b.setAttribute("aria-pressed", dark); b.setAttribute("title", dark ? "Switch to light theme" : "Switch to dark theme");
      b.querySelector(".t-sun").style.display = dark ? "" : "none"; b.querySelector(".t-moon").style.display = dark ? "none" : ""; });
  }
  document.addEventListener("click", e => {
    if (e.target.closest("[data-theme-toggle]")) { setTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark"); }
  });
  syncThemeButtons();

  /* ---------- toasts ---------- */
  function toast(kind, message, ms = 5200) {
    const box = $("#toasts"); if (!box) return;
    const el = document.createElement("div");
    el.className = "toast " + kind; el.setAttribute("role", kind === "error" ? "alert" : "status");
    el.innerHTML = '<span class="t-icon">' + (ICONS[kind] || ICONS.info) + '</span><div class="t-body"></div><button class="t-close" aria-label="Dismiss">&#10005;</button>';
    el.querySelector(".t-body").textContent = message;
    const close = () => { el.classList.add("leaving"); setTimeout(() => el.remove(), 220); };
    el.querySelector(".t-close").addEventListener("click", close);
    box.appendChild(el); setTimeout(close, ms);
  }
  window.cfToast = toast;
  try { JSON.parse(($("#flash-data") || {}).textContent || "[]").forEach(f => toast(f.kind, f.message)); } catch (e) {}

  /* ---------- confirm dialog ---------- */
  const dlg = $("#confirm-dialog");
  function confirmAction(opts) {
    return new Promise(resolve => {
      if (!dlg) return resolve(window.confirm(opts.message));
      $("#confirm-title").textContent = opts.title || "Please confirm";
      $("#confirm-message").textContent = opts.message || "";
      const ok = $("#confirm-ok"); ok.textContent = opts.label || "Confirm";
      ok.className = "btn " + (opts.danger ? "btn-danger" : "btn-primary");
      const done = v => { dlg.close(); cleanup(); resolve(v); };
      const onOk = () => done(true), onCancel = () => done(false);
      const cancelBtn = $("#confirm-cancel");
      function cleanup() { ok.removeEventListener("click", onOk); cancelBtn.removeEventListener("click", onCancel); dlg.removeEventListener("cancel", onCancel); }
      ok.addEventListener("click", onOk); cancelBtn.addEventListener("click", onCancel); dlg.addEventListener("cancel", onCancel);
      dlg.showModal();
    });
  }
  document.addEventListener("submit", async e => {
    const f = e.target;
    if (f.hasAttribute("data-confirm") && !f.dataset.confirmed) {
      e.preventDefault();
      const ok = await confirmAction({ title: f.dataset.confirmTitle, message: f.dataset.confirm, label: f.dataset.confirmLabel, danger: f.dataset.danger === "1" });
      if (ok) { f.dataset.confirmed = "1"; f.requestSubmit(); }
    }
  }, true);

  /* ---------- generic dialogs (claim, reject) ---------- */
  document.addEventListener("click", e => {
    const open = e.target.closest("[data-open-dialog]");
    if (open) {
      const d = document.getElementById(open.dataset.openDialog); if (!d) return;
      if (open.dataset.action) { const f = d.querySelector("form"); if (f) f.action = open.dataset.action; }
      if (open.dataset.itemName) { const n = d.querySelector("[data-fill-name]"); if (n) n.textContent = open.dataset.itemName; }
      d.showModal(); const first = d.querySelector("textarea, input:not([type=hidden])"); if (first) first.focus();
    }
    const close = e.target.closest("[data-close-dialog]");
    if (close) { const d = close.closest("dialog"); if (d) d.close(); }
  });
  $$("dialog.modal").forEach(d => d.addEventListener("click", e => { if (e.target === d) d.close(); }));

  /* ---------- dropdowns / mobile nav ---------- */
  document.addEventListener("click", e => {
    const t = e.target.closest("[data-dropdown-toggle]");
    $$(".menu.open").forEach(m => { if (!t || !t.parentElement.contains(m)) m.classList.remove("open"); });
    if (t) { const m = t.parentElement.querySelector(".menu"); m.classList.toggle("open"); t.setAttribute("aria-expanded", m.classList.contains("open"));
      if (m.classList.contains("open") && m.id === "notif-menu") loadNotifications(); }
    if (e.target.closest("[data-nav-toggle]")) document.body.classList.toggle("nav-open");
    if (e.target.matches(".scrim")) document.body.classList.remove("nav-open");
  });
  document.addEventListener("keydown", e => { if (e.key === "Escape") { $$(".menu.open").forEach(m => m.classList.remove("open")); document.body.classList.remove("nav-open"); } });

  /* ---------- notifications ---------- */
  function setBadge(n) {
    $$("[data-unread-badge]").forEach(b => { b.textContent = n > 99 ? "99+" : n; b.style.display = n > 0 ? "" : "none"; });
  }
  async function loadNotifications() {
    const list = $("#notif-list"); if (!list) return;
    try {
      const r = await fetch("/api/notifications", { headers: { Accept: "application/json" } });
      if (!r.ok) throw new Error();
      const data = await r.json(); setBadge(data.unread);
      if (!data.items.length) { list.innerHTML = '<div class="notif-empty">You are all caught up.</div>'; return; }
      list.innerHTML = "";
      data.items.forEach(n => {
        const a = document.createElement("a"); a.href = n.link; a.className = "notif-item" + (n.is_read ? "" : " unread"); a.dataset.id = n.id;
        const b = document.createElement("b"); b.textContent = n.title; const s = document.createElement("span"); s.textContent = n.message;
        const t = document.createElement("span"); t.textContent = n.ago; t.style.fontSize = ".78rem";
        a.append(b, s, t); list.appendChild(a);
      });
    } catch (e) { list.innerHTML = '<div class="notif-empty">Could not load notifications.</div>'; }
  }
  document.addEventListener("click", async e => {
    const a = e.target.closest(".notif-item"); if (!a) return;
    e.preventDefault();
    try { await fetch("/api/notifications/" + a.dataset.id + "/read", { method: "POST", headers: { "X-CSRF-Token": csrf() } }); } catch (err) {}
    window.location.href = a.getAttribute("href");
  });
  if ($("#notif-list")) setInterval(async () => {
    try { const r = await fetch("/api/notifications"); if (r.ok) setBadge((await r.json()).unread); } catch (e) {}
  }, 45000);

  /* ---------- validation ---------- */
  const NAME_RE = /^[\p{L}][\p{L} .'\-]{1,59}$/u, EMAIL_RE = /^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$/;
  const rules = {
    required: v => v.trim() ? "" : "This field is required.",
    name: v => { v = v.trim().replace(/\s+/g, " "); return v.length < 2 ? "Full name must be at least 2 characters." : (v.length > 60 || !NAME_RE.test(v) ? "Use letters, spaces, dots, apostrophes or hyphens only (max 60 characters)." : ""); },
    email: v => !v.trim() ? "Email address is required." : (v.length > 120 || !EMAIL_RE.test(v.trim()) ? "Enter a valid email address, for example name@university.edu." : ""),
    phone: v => { v = v.replace(/[\s\-()]/g, ""); if (v.startsWith("+92")) v = "0" + v.slice(3); return !v || /^03\d{9}$/.test(v) ? "" : "Enter a Pakistani mobile number such as 03001234567."; },
    password: v => v.length < 8 ? "Password must be at least 8 characters." : v.length > 64 ? "Password must be 64 characters or fewer." : /\s/.test(v) ? "Password cannot contain spaces." :
      !/[a-z]/.test(v) ? "Add at least one lowercase letter." : !/[A-Z]/.test(v) ? "Add at least one uppercase letter." : !/\d/.test(v) ? "Add at least one number." :
      !/[^A-Za-z0-9]/.test(v) ? "Add at least one special character, for example ! @ # $." : "",
    loginpw: v => v ? "" : "Enter your password.",
    title: v => { v = v.trim(); return v.length < 3 || v.length > 120 ? "Title must be between 3 and 120 characters." : ""; },
    description: v => { v = v.trim(); return v.length < 10 ? "Describe the item in at least 10 characters (colour, size, marks, contents)." : v.length > 600 ? "Description must be 600 characters or fewer." : ""; },
    proof: v => v.trim().length < 10 ? "Describe proof of ownership in at least 10 characters." : v.trim().length > 600 ? "Proof must be 600 characters or fewer." : "",
    note: v => v.trim().length < 5 ? "Please give a short reason (at least 5 characters)." : "",
    select: v => v ? "" : "Please make a selection.",
    pastdate: v => { if (!v) return "Choose a valid date."; const d = new Date(v + "T00:00:00"), t = new Date(); t.setHours(0, 0, 0, 0);
      return d > t ? "The date cannot be in the future." : (t - d) / 864e5 > 730 ? "The date cannot be more than two years ago." : ""; },
    optdate: v => !v || !isNaN(Date.parse(v)) ? "" : "Choose a valid date."
  };
  function fieldError(input) {
    const rule = input.dataset.v; if (!rule) return "";
    let msg = (rules[rule] || (() => ""))(input.value);
    if (!msg && input.dataset.match) { const other = $(input.dataset.match); if (other && input.value !== other.value) msg = "Passwords do not match."; }
    if (!msg && input.dataset.max && input.value.trim().length > +input.dataset.max) msg = "Keep this under " + input.dataset.max + " characters.";
    return msg;
  }
  function showError(input, msg) {
    const f = input.closest(".field"); if (!f) return;
    f.classList.toggle("has-error", !!msg); input.setAttribute("aria-invalid", !!msg);
    const el = f.querySelector(".field-error"); if (el) el.textContent = msg || "";
  }
  function validateForm(form) {
    let first = null;
    $$("[data-v]", form).forEach(i => { const m = fieldError(i); showError(i, m); if (m && !first) first = i; });
    const photo = $("input[type=file][data-photo]", form);
    if (photo && photo.dataset.required === "1" && !photo.files.length) { showError(photo, "Add a photo of the found item. It makes matching far more accurate."); first = first || photo; }
    return first;
  }
  $$("form[data-validate]").forEach(form => {
    form.setAttribute("novalidate", "");
    form.addEventListener("submit", e => {
      if (form.dataset.confirm && !form.dataset.confirmed) return;
      const bad = validateForm(form);
      if (bad) { e.preventDefault(); toast("error", "Please fix the highlighted fields."); bad.focus && bad.focus(); return; }
      const btn = form.querySelector("[type=submit]"); if (btn) { btn.classList.add("is-loading"); btn.setAttribute("aria-busy", "true"); }
    });
    $$("[data-v]", form).forEach(i => {
      i.addEventListener("blur", () => { i.dataset.touched = "1"; showError(i, fieldError(i)); });
      i.addEventListener("input", () => { if (i.dataset.touched || i.closest(".field").classList.contains("has-error")) showError(i, fieldError(i)); });
      i.addEventListener("change", () => showError(i, fieldError(i)));
    });
  });
  $$(".toggle-pw").forEach(b => b.addEventListener("click", () => {
    const i = b.parentElement.querySelector("input"); const show = i.type === "password"; i.type = show ? "text" : "password";
    b.setAttribute("aria-label", show ? "Hide password" : "Show password"); b.querySelector(".p-show").style.display = show ? "none" : ""; b.querySelector(".p-hide").style.display = show ? "" : "none";
  }));
  const meterInput = $("[data-pw-meter]");
  if (meterInput) {
    const bar = $("#pw-bar"), checks = { len: v => v.length >= 8, low: v => /[a-z]/.test(v), up: v => /[A-Z]/.test(v), num: v => /\d/.test(v), sp: v => /[^A-Za-z0-9]/.test(v) };
    const colors = ["#A8352A", "#A8352A", "#8B5E3C", "#8B5E3C", "#276B4C", "#276B4C"];
    meterInput.addEventListener("input", () => {
      let score = 0; Object.entries(checks).forEach(([k, fn]) => { const ok = fn(meterInput.value); if (ok) score++; const li = $('[data-rule="' + k + '"]'); if (li) li.classList.toggle("ok", ok); });
      bar.style.width = (score * 20) + "%"; bar.style.background = colors[score];
    });
  }

  /* ---------- photo drop zone ---------- */
  $$("[data-dropzone]").forEach(zone => {
    const input = $("input[type=file]", zone), label = $(".dz-label", zone), preview = $(".preview", zone);
    const reset = msg => { input.value = ""; preview.style.display = "none"; label.style.display = ""; showError(input, msg || ""); };
    function handle(file) {
      if (!file) return reset();
      if (!/^image\/(jpeg|png|webp)$/.test(file.type)) { toast("error", "Only JPG, PNG or WebP photos are allowed."); return reset("Only JPG, PNG or WebP photos are allowed."); }
      if (file.size > 5 * 1024 * 1024) { toast("error", "The photo must be smaller than 5 MB."); return reset("The photo must be smaller than 5 MB."); }
      showError(input, ""); preview.src = URL.createObjectURL(file); preview.style.display = ""; label.style.display = "none";
    }
    input.addEventListener("change", () => handle(input.files[0]));
    ["dragenter", "dragover"].forEach(ev => zone.addEventListener(ev, e => { e.preventDefault(); zone.classList.add("drag"); }));
    ["dragleave", "drop"].forEach(ev => zone.addEventListener(ev, e => { e.preventDefault(); zone.classList.remove("drag"); }));
    zone.addEventListener("drop", e => { if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; handle(input.files[0]); } });
    const clear = $("[data-clear-photo]", zone.parentElement); if (clear) clear.addEventListener("click", e => { e.preventDefault(); reset(); });
  });
  $$("[data-count]").forEach(t => { const out = document.getElementById(t.dataset.count); const upd = () => out.textContent = t.value.length; t.addEventListener("input", upd); upd(); });

  /* ---------- search: require text or photo ---------- */
  const sf = $("#search-form");
  if (sf) sf.addEventListener("submit", e => {
    const q = $("[name=q]", sf).value.trim(), f = $("input[type=file]", sf);
    if (!q && !(f && f.files.length)) { e.preventDefault(); showError($("[name=q]", sf), "Describe the item or upload a photo to search."); toast("error", "Describe the item or upload a photo to search."); }
  });
})();
