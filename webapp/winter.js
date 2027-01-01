"use strict";

(() => {
  const root = document.documentElement;
  const canvas = document.getElementById("snowfall");
  const context = canvas.getContext("2d");
  const toggle = document.getElementById("snowToggle");
  const winterSwitch = document.getElementById("winterSwitch");
  const snowSwitch = document.getElementById("snowSwitch");
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const dialog = document.getElementById("detail");
  const preference = name => {
    try { return localStorage.getItem("smdc." + name); } catch { return null; }
  };
  let winter = preference("winter") !== "off";
  let snow = preference("snow") !== "off";
  let width, height, flakes = [], frame = 0, last = 0, t = 0;

  function resize() {
    const scale = Math.min(window.devicePixelRatio || 1, 1.5);
    width = window.innerWidth;
    height = window.innerHeight;
    canvas.width = Math.floor(width * scale);
    canvas.height = Math.floor(height * scale);
    context.setTransform(scale, 0, 0, scale, 0, 0);
    const count = Math.min(90, Math.max(28, Math.round(width * height / 7500)));
    flakes = Array.from({ length: count }, (_, index) => {
      const depth = 0.25 + Math.random() * 0.75;
      return { x: Math.random() * width, y: Math.random() * height, depth,
               phase: Math.random() * Math.PI * 2, star: index % 9 === 0 };
    });
  }

  function draw(now) {
    frame = requestAnimationFrame(draw);
    if (now - last < 32) return;
    const dt = Math.min(0.07, (now - last) / 1000);
    last = now;
    t += dt;
    context.clearRect(0, 0, width, height);
    context.fillStyle = context.strokeStyle = "#e3f7ff";
    for (const f of flakes) {
      f.y += (13 + 41 * f.depth) * dt;
      f.x += (5 + 12 * Math.sin(t * 0.48 + f.phase) + 7 * Math.sin(t * 0.32)) * dt;
      if (f.y > height + 7) {
        f.y = -7;
        f.x = Math.random() * width;
      }
      if (f.x > width + 7) f.x = -7;
      if (f.x < -7) f.x = width + 7;
      context.globalAlpha = (0.16 + 0.52 * f.depth) * (0.88 + 0.12 * Math.sin(t + f.phase));
      if (f.star) {
        context.save();
        context.translate(f.x, f.y);
        context.rotate(f.phase + t * 0.22);
        context.beginPath();
        const r = 2.3 + 3 * f.depth;
        for (let i = 0; i < 6; i++) {
          context.moveTo(0, 0);
          context.lineTo(0, r);
          context.moveTo(-r * .26, .8 * r);
          context.lineTo(0, .52 * r);
          context.lineTo(r * .26, .8 * r);
          context.rotate(Math.PI / 3);
        }
        context.stroke();
        context.restore();
      } else {
        context.beginPath();
        context.arc(f.x, f.y, .4 + f.depth * 1.45, 0, Math.PI * 2);
        context.fill();
      }
    }
  }

  function sync() {
    root.dataset.season = winter ? "winter" : "classic";
    document.querySelector('meta[name="theme-color"]').content = winter ? "#091827" : "#101114";
    const enabled = winter && snow && !motion.matches && Boolean(context);
    toggle.hidden = !winter || motion.matches || !context;
    snowSwitch.hidden = toggle.hidden;
    toggle.setAttribute("aria-pressed", String(enabled));
    winterSwitch.setAttribute("aria-checked", String(winter));
    snowSwitch.setAttribute("aria-checked", String(enabled));
    const run = enabled && !document.hidden && !dialog.open &&
      !Array.from(document.querySelectorAll("#preview video")).some(v => !v.paused);
    canvas.hidden = !run;
    if (run && !frame) {
      resize();
      last = performance.now();
      frame = requestAnimationFrame(draw);
    } else if (!run && frame) {
      cancelAnimationFrame(frame);
      frame = 0;
    }
  }

  function save() {
    try {
      localStorage.setItem("smdc.winter", winter ? "on" : "off");
      localStorage.setItem("smdc.snow", snow ? "on" : "off");
    } catch { /* Preferences remain active for this session. */ }
    sync();
  }

  document.getElementById("seasonSettings").hidden = false;
  winterSwitch.onclick = () => { winter = !winter; save(); };
  toggle.onclick = snowSwitch.onclick = () => { snow = !snow; save(); };
  document.addEventListener("visibilitychange", sync);
  document.addEventListener("play", sync, true);
  document.addEventListener("pause", sync, true);
  new MutationObserver(sync).observe(dialog, { attributes: true, attributeFilter: ["open"] });
  window.addEventListener("resize", () => { if (frame) resize(); });
  motion.addEventListener?.("change", sync);
  sync();
})();
