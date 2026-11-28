// Waitlist page logic. No tracking scripts, no cookies, no analytics.
// Sends only the fields below, and only when config.js has a FORM_ACTION.
(function () {
  "use strict";
  var cfg = window.WAITLIST_CONFIG || { FIELDS: {} };
  var F = cfg.FIELDS || {};
  var live = Boolean(cfg.FORM_ACTION) && Boolean(F.email);
  var MAX_INTERESTS = 5;

  // Where the visitor came from, from links like ?src=fb. Only known values are kept.
  var SOURCES = { fb: "facebook", facebook: "facebook", linkedin: "linkedin", li: "linkedin", x: "x", twitter: "x",
    instagram: "instagram", ig: "instagram", friend: "friend", email: "email", text: "text" };
  var raw = (new URLSearchParams(location.search).get("src") || "").toLowerCase();
  var source = SOURCES[raw] || (raw ? "other" : "direct");

  var $ = function (id) { return document.getElementById(id); };
  var form = $("waitlist");

  if (cfg.PRODUCT_LABEL) {
    $("title").textContent = cfg.PRODUCT_LABEL;
    document.title = "Join the test list · " + cfg.PRODUCT_LABEL;
  }
  if (!live) $("preview").hidden = false;

  // Spam trap: invisible to people, filled by many bots.
  var trap = document.createElement("input");
  trap.type = "text";
  trap.name = "website";
  trap.tabIndex = -1;
  trap.autocomplete = "off";
  trap.className = "trap";
  trap.setAttribute("aria-hidden", "true");
  form.appendChild(trap);

  var boxes = Array.prototype.slice.call(form.querySelectorAll('input[name="interests"]'));
  boxes.forEach(function (b) {
    b.addEventListener("change", function () {
      var n = boxes.filter(function (x) { return x.checked; }).length;
      boxes.forEach(function (x) { x.disabled = !x.checked && n >= MAX_INTERESTS; });
    });
  });

  function show(id, on) { $(id).hidden = !on; }
  function val(id) { return $(id).value.trim(); }

  function validate() {
    var ok = true;
    var emailOk = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(val("email"));
    show("email-error", !emailOk); ok = ok && emailOk;
    var locOk = val("city") !== "" && val("region") !== "" && val("country") !== "";
    show("location-error", !locOk); ok = ok && locOk;
    var n = boxes.filter(function (x) { return x.checked; }).length;
    var intOk = n >= 1 && n <= MAX_INTERESTS;
    show("interests-error", !intOk); ok = ok && intOk;
    var checksOk = $("adult").checked && $("consent").checked;
    show("checks-error", !checksOk); ok = ok && checksOk;
    return ok;
  }

  function payload() {
    var p = new URLSearchParams();
    var put = function (key, value) { if (F[key]) p.append(F[key], value); };
    put("email", val("email"));
    put("city", val("city"));
    put("region", val("region"));
    put("country", val("country"));
    boxes.filter(function (x) { return x.checked; }).forEach(function (x) { put("interests", x.value); });
    put("interests_other", val("interests_other"));
    put("source", source);
    put("adult", "Yes");
    put("consent", "Yes");
    return p;
  }

  function done() {
    $("form-card").hidden = true;
    $("thanks").hidden = false;
    $("thanks-preview").hidden = live;
    $("thanks").focus && $("thanks").setAttribute("tabindex", "-1");
    $("thanks").focus && $("thanks").focus();
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    show("send-error", false);
    if (!validate()) {
      var first = form.querySelector(".error:not([hidden])");
      if (first) first.scrollIntoView({ block: "center" });
      return;
    }
    if (trap.value) return done(); // a bot: pretend success, send nothing
    if (!live) return done(); // preview mode: nothing is sent
    var btn = $("submit");
    btn.disabled = true;
    btn.textContent = "Sending…";
    // Google Forms doesn't allow reading the reply (no-cors); a network failure still throws.
    fetch(cfg.FORM_ACTION, { method: "POST", mode: "no-cors", body: payload() })
      .then(done)
      .catch(function () {
        show("send-error", true);
        btn.disabled = false;
        btn.textContent = "Join the test list";
      });
  });

  // Exposed only for the local page check (tools/e2e/waitlist-check.mjs); contains no user data.
  window.__waitlist = { source: source, live: live, buildPayload: function () { return payload().toString(); } };
})();
