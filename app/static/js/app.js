document.documentElement.classList.add("js");

/* Sticky bars sit just under the header, whatever height it has on this screen. */
(function () {
  const header = document.querySelector(".site-header");
  if (!header) return;
  const sync = function () {
    document.documentElement.style.setProperty("--header-h", Math.round(header.getBoundingClientRect().height) + "px");
  };
  sync();
  window.addEventListener("resize", sync);
})();

/* Flash dismiss buttons and auto-submitting selects (no inline handlers: the CSP forbids them). */
document.addEventListener("click", function (e) {
  const b = e.target.closest("[data-dismiss-flash]");
  if (b) b.parentElement.remove();
});
document.addEventListener("change", function (e) {
  if (e.target.matches("select[data-autosubmit]")) e.target.form.requestSubmit();
});

/* Live updates (Section 3.4): SocketIO push with a 10-second polling fallback. */
(function () {
  "use strict";

  // ---- Prevent double submits (NFR-REL-02) and confirm destructive actions ----
  document.addEventListener("submit", function (e) {
    const form = e.target;
    const msg = form.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) { e.preventDefault(); return; }
    if (form.dataset.submitted === "1") { e.preventDefault(); return; }
    form.dataset.submitted = "1";
    window.__navigating = true; // stop live updates from reloading over the submission
    // Disable after the browser has read the form, so the clicked button's name/value is still sent.
    setTimeout(function () {
      form.querySelectorAll("button[type=submit], button:not([type])").forEach(function (b) {
        b.disabled = true;
        if (b.dataset.busy) b.textContent = b.dataset.busy;
      });
    }, 0);
  }, true);

  // Re-enable forms when the page is restored from the back/forward cache.
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;
    window.__navigating = false;
    document.querySelectorAll("form[data-submitted]").forEach(function (f) {
      delete f.dataset.submitted;
      f.querySelectorAll("button").forEach(function (b) { b.disabled = false; });
    });
  });

  // ---- Toasts and sound ----
  const stack = document.getElementById("toast-stack");

  function beep() {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      [0, 0.22].forEach(function (t) {
        const o = ctx.createOscillator(); const g = ctx.createGain();
        o.type = "sine"; o.frequency.value = 880;
        g.gain.setValueAtTime(0.0001, ctx.currentTime + t);
        g.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + t + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + t + 0.18);
        o.connect(g); g.connect(ctx.destination);
        o.start(ctx.currentTime + t); o.stop(ctx.currentTime + t + 0.2);
      });
    } catch (err) { /* audio blocked until the user interacts; the toast still shows */ }
  }

  function toast(message, url, linkText) {
    if (!stack) return;
    const el = document.createElement("div");
    el.className = "live-toast d-flex gap-3 align-items-start";
    el.setAttribute("role", "status");
    const body = document.createElement("div");
    body.className = "flex-grow-1";
    body.textContent = message + " ";
    if (url) {
      const a = document.createElement("a");
      a.href = url; a.textContent = linkText || "Open";
      body.appendChild(a);
    }
    const close = document.createElement("button");
    close.type = "button"; close.setAttribute("aria-label", "Dismiss"); close.textContent = "×";
    close.addEventListener("click", function () { el.remove(); });
    el.appendChild(body); el.appendChild(close);
    stack.appendChild(el);
  }

  // ---- Live updates ----
  const liveUrl = document.body.dataset.liveUrl;
  if (!liveUrl) return;
  const autoRefresh = document.body.dataset.autorefresh === "1";
  const SEEN_KEY = "seen-alerts";
  const seen = new Set(JSON.parse(sessionStorage.getItem(SEEN_KEY) || "[]"));
  let stamp = null;
  let dirty = false;
  let bannerShown = false;
  let checking = false;

  document.addEventListener("input", function (e) { if (e.target.closest("form")) dirty = true; });

  function busyTyping() {
    const a = document.activeElement;
    return dirty || (a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName));
  }

  function handleAlerts(alerts) {
    let fresh = false;
    (alerts || []).forEach(function (al) {
      if (seen.has(al.key)) return;
      seen.add(al.key); fresh = true;
      toast(al.message, al.url, "View");
    });
    if (fresh) {
      sessionStorage.setItem(SEEN_KEY, JSON.stringify(Array.from(seen).slice(-200)));
      beep();
    }
  }

  window.addEventListener("beforeunload", function () { window.__navigating = true; });

  async function check() {
    if (checking || window.__navigating) return;
    checking = true;
    try {
      const r = await fetch(liveUrl, { headers: { Accept: "application/json" }, credentials: "same-origin", cache: "no-store" });
      if (!r.ok || r.redirected) return;
      const data = await r.json();
      handleAlerts(data.alerts);
      if (stamp === null) { stamp = data.stamp; return; }
      if (data.stamp !== stamp) {
        stamp = data.stamp;
        if (window.__navigating || !autoRefresh) return; // pages without order data only show alerts
        if (!busyTyping()) { window.__navigating = true; window.location.reload(); return; }
        if (!bannerShown) { bannerShown = true; toast("This page has updates.", window.location.href, "Refresh"); }
      }
    } catch (err) { /* offline: try again next tick */ }
    finally { checking = false; }
  }

  check();
  setInterval(check, 10000);

  if (window.io) {
    try {
      const socket = window.io({ transports: ["websocket", "polling"] });
      ["new_order", "order_status_changed", "delivery_assigned", "complaint_updated"].forEach(function (ev) {
        socket.on(ev, function () { check(); });
      });
    } catch (err) { /* polling continues */ }
  }
})();

/* Checkout: keep the summary in step with the choices (NFR-USE-02). */
(function () {
  const form = document.getElementById("checkout-form");
  if (!form) return;
  const subtotal = parseFloat(form.dataset.subtotal);
  const charge = parseFloat(form.dataset.charge);
  const credit = parseFloat(form.dataset.credit || "0");
  const fmt = function (v) {
    return "Rs " + (Math.round(v * 100) / 100).toLocaleString("en-PK", { minimumFractionDigits: v % 1 ? 2 : 0, maximumFractionDigits: 2 });
  };

  function update() {
    const delivery = form.querySelector("input[name=fulfilment]:checked")?.value === "delivery";
    const later = form.querySelector("input[name=when]:checked")?.value === "later";
    const useCredit = form.querySelector("input[name=use_credit]")?.checked;
    document.querySelectorAll("[data-show-delivery]").forEach(function (el) { el.hidden = !delivery; });
    document.querySelectorAll("[data-show-later]").forEach(function (el) { el.hidden = !later; });
    form.querySelectorAll("[data-delivery-input]").forEach(function (el) { el.required = delivery; });
    const t = form.querySelector("input[name=scheduled_time]"); if (t) t.required = later;
    const gross = subtotal + (delivery ? charge : 0);
    const applied = useCredit ? Math.min(credit, gross) : 0;
    const set = function (id, v) { const el = document.getElementById(id); if (el) el.textContent = v; };
    set("sum-charge", fmt(delivery ? charge : 0));
    set("sum-credit", "− " + fmt(applied));
    set("sum-total", fmt(gross - applied));
    const cr = document.getElementById("row-credit"); if (cr) cr.hidden = applied === 0;
    const nothingToPay = gross - applied <= 0;
    set("pay-method", nothingToPay ? "Your refund credit covers this order, so there is nothing to pay."
      : delivery ? "Cash on delivery. Please pay the rider once they are here."
      : "Cash at the counter. Please pay when you collect the order.");
    const warn = document.getElementById("pay-warning"); if (warn) warn.hidden = nothingToPay;
  }
  form.addEventListener("change", update);
  update();
})();

/* Admin complaint decision: show refund fields only when a refund is given. */
(function () {
  const toggle = document.getElementById("give_refund");
  if (!toggle) return;
  const box = document.getElementById("refund-fields");
  const sync = function () { box.hidden = !toggle.checked; };
  toggle.addEventListener("change", sync); sync();
})();

/* Landing: dish slider. Slides one card at a time, pausing with a card in the middle. */
(function () {
  const slider = document.querySelector("[data-slider]");
  if (!slider) return;
  const track = slider.querySelector(".slider-track");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce || track.children.length < 3) {
    slider.classList.add("is-static");
    return;
  }
  const MOVE = 1300, PAUSE = 1800;
  // Enough cards to cover wide screens on both sides of the centre.
  const originals = Array.from(track.children);
  while (track.scrollWidth < slider.clientWidth * 2 + 600) {
    originals.forEach(function (li) {
      const copy = li.cloneNode(true);
      copy.setAttribute("aria-hidden", "true");
      copy.querySelector("a").tabIndex = -1;
      track.appendChild(copy);
    });
  }
  let step = 0, base = 0, center = 0, timer = null, hovered = false, focused = false, moving = false;
  const canHover = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  function measure() {
    const kids = track.children;
    step = kids[1].offsetLeft - kids[0].offsetLeft;
    center = Math.floor(kids.length / 2);
    base = slider.clientWidth / 2 - (kids[center].offsetLeft + kids[center].offsetWidth / 2);
  }
  function place(x, animate) {
    track.style.transition = animate ? "transform " + MOVE + "ms cubic-bezier(.65,0,.35,1)" : "none";
    track.style.transform = "translateX(" + x + "px)";
  }
  function mark(i) {
    Array.from(track.children).forEach(function (li, n) { li.classList.toggle("is-center", n === i); });
  }
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(advance, PAUSE);
  }
  // Finish a slide when the browser has actually finished drawing it, not on a fixed timer,
  // so a busy moment (an image still loading) can't make the cards jump.
  function finish() {
    if (!moving) return;
    clearTimeout(timer);
    track.appendChild(track.firstElementChild);
    place(base, false);
    void track.offsetWidth;
    mark(center);
    moving = false;
    schedule();
  }
  function advance() {
    if (hovered || focused || document.hidden) { schedule(); return; }
    moving = true;
    mark(center + 1);
    place(base - step, true);
    timer = setTimeout(finish, MOVE + 500);  // fallback if transitionend never fires
  }
  track.addEventListener("transitionend", function (e) {
    if (e.target === track && e.propertyName === "transform") finish();
  });
  function reset() {
    if (moving) return;
    measure(); place(base, false); mark(center);
  }
  // Pause while a mouse is over the cards. Touch screens fire mouseenter on a tap but never
  // mouseleave, which used to stop the slider for good, so they don't pause on touch.
  if (canHover) {
    slider.addEventListener("mouseenter", function () { hovered = true; });
    slider.addEventListener("mouseleave", function () { hovered = false; });
  }
  // Pause for keyboard users only, and never stay paused after coming back to the page.
  slider.addEventListener("focusin", function (e) { focused = e.target.matches(":focus-visible"); });
  slider.addEventListener("focusout", function () { focused = false; });
  window.addEventListener("pageshow", function (e) {
    if (!e.persisted) return;  // back button restored the page: drop any half-finished slide
    hovered = false; focused = false; moving = false;
    reset(); schedule();
  });
  window.addEventListener("resize", reset);
  // Start once the visible cards' pictures are ready, so the first slides don't stutter.
  const imgs = Array.from(track.querySelectorAll("img")).slice(0, 8);
  const ready = Promise.all(imgs.map(function (img) { return img.decode ? img.decode().catch(function () {}) : null; }));
  const wait = new Promise(function (done) { setTimeout(done, 4000); });  // don't wait forever on a slow network
  Promise.race([ready, wait]).then(function () { reset(); schedule(); });
  reset();
})();

/* Fade sections in as they scroll into view. */
(function () {
  const items = document.querySelectorAll(".reveal");
  if (!items.length) return;
  if (!("IntersectionObserver" in window)) { items.forEach(function (el) { el.classList.add("is-visible"); }); return; }
  const io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (e.isIntersecting) { e.target.classList.add("is-visible"); io.unobserve(e.target); }
    });
  }, { threshold: 0.2 });
  items.forEach(function (el) { io.observe(el); });
})();
