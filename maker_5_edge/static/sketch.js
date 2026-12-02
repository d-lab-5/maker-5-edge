/* SPDX-License-Identifier: GPL-3.0-or-later
 * The sketch pad (ADR-0032 in maker-5-shared): a product drawn by hand with a
 * pen tablet, a touch screen or a mouse. The strokes are saved with the
 * product (sketches.py); the chat sees the picture with sketch() and proposes
 * what it shows, each confirmed as usual.
 *
 *   the pen            draws; harder is wider (its pressure)
 *   the pen's other end, or Eraser    removes the strokes it touches
 *   a palm on a touch screen          ignored while the pen is near
 *   Ctrl+Z / Ctrl+Y    undo / redo
 *
 * The board is 1600 × 1000 whatever the window; the server draws the SVG from
 * the same numbers, with the same widths.
 */
(() => {
  "use strict";
  const esc = (s) => core.esc(String(s ?? ""));
  const t = (k, v) => window.i18n.t(k, v);
  const failed = (err) => (err && err.errors) ? err.errors.join("; ") : t("failed");
  const W = 1600, H = 1000, BASE = 3.0;
  const COLOURS = { black: "#1b1f24", red: "#d64545", blue: "#2f7fd1", green: "#2f9d6a" };
  const width = (p) => BASE * (0.35 + 1.3 * p);
  const K = { base: "", ws: "", id: "", name: "", strokes: [], undo: [], redo: [], colour: "black", erase: false,
    dirty: false, cur: null, penAt: 0, list: [], key: "" };

  const root = () => document.getElementById("tab-sketch");
  const cv = () => root().querySelector("canvas.sketch-board");

  /** Board units from a pointer event on the canvas. */
  function at(e) {
    const r = cv().getBoundingClientRect();
    return [Math.max(0, Math.min(W, (e.clientX - r.left) * W / r.width)),
      Math.max(0, Math.min(H, (e.clientY - r.top) * H / r.height))];
  }

  function paintStroke(ctx, s, k) {
    const pts = s.s;
    ctx.fillStyle = ctx.strokeStyle = COLOURS[s.c];
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    if (pts.length === 1) {
      ctx.beginPath(); ctx.arc(pts[0][0] * k, pts[0][1] * k, width(pts[0][2]) * k / 2, 0, Math.PI * 2); ctx.fill();
      return;
    }
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i];
      ctx.lineWidth = width((a[2] + b[2]) / 2) * k;
      ctx.beginPath(); ctx.moveTo(a[0] * k, a[1] * k); ctx.lineTo(b[0] * k, b[1] * k); ctx.stroke();
    }
  }

  /** The whole board onto a canvas of k pixels per unit, on white. */
  function paint(canvas, k) {
    const ctx = canvas.getContext("2d");
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = "#ffffff"; ctx.fillRect(0, 0, canvas.width, canvas.height);
    for (const s of K.strokes) paintStroke(ctx, s, k);
    if (K.cur) paintStroke(ctx, K.cur, k);
  }

  function redraw() {
    const c = cv();
    if (!c) return;
    const px = Math.round(c.getBoundingClientRect().width * (window.devicePixelRatio || 1)) || W;
    if (c.width !== px) { c.width = px; c.height = Math.round(px * H / W); }
    paint(c, c.width / W);
    const st = root().querySelector(".sketch-state");
    if (st) st.textContent = K.dirty ? t("sk.unsaved") : (K.id ? t("sk.saved") : "");
    const u = root().querySelector('[data-k="undo"]'), r = root().querySelector('[data-k="redo"]');
    if (u) u.disabled = !K.undo.length;
    if (r) r.disabled = !K.redo.length;
  }

  function change(next) {
    K.undo.push(K.strokes); K.redo = []; K.strokes = next; K.dirty = true; redraw();
  }
  function undo() { if (!K.undo.length) return; K.redo.push(K.strokes); K.strokes = K.undo.pop(); K.dirty = true; redraw(); }
  function redo() { if (!K.redo.length) return; K.undo.push(K.strokes); K.strokes = K.redo.pop(); K.dirty = true; redraw(); }

  /** The strokes a point touches, within their width and a little more. */
  function hits(p) {
    const near = (s) => s.s.some((q, i) => {
      const a = s.s[Math.max(0, i - 1)];
      const dx = q[0] - a[0], dy = q[1] - a[1], l2 = dx * dx + dy * dy;
      const u = l2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2)) : 0;
      const x = a[0] + u * dx, y = a[1] + u * dy;
      return Math.hypot(p[0] - x, p[1] - y) <= width(q[2]) / 2 + 8;
    });
    return K.strokes.filter(near);
  }

  // ---------------------------------------------------------- pointers ----

  function wirePointers(c) {
    let erasing = null;
    const isEraser = (e) => K.erase || e.button === 5 || (e.buttons & 32) === 32;
    const pressure = (e) => (e.pointerType === "mouse" ? 0.5 : (e.pressure || 0.5));
    // a palm on a touch screen: ignored while the pen is near or drawing
    const palm = (e) => e.pointerType === "touch" && Date.now() - K.penAt < 1500;
    const pen = (e) => { if (e.pointerType === "pen") K.penAt = Date.now(); };
    c.addEventListener("pointerover", pen);
    c.addEventListener("pointerdown", (e) => {
      pen(e);
      if (palm(e) || (e.pointerType === "mouse" && e.button !== 0)) return;
      e.preventDefault();
      c.setPointerCapture(e.pointerId);
      const p = at(e);
      if (isEraser(e)) { erasing = { gone: new Set(hits(p)) }; return; }
      K.cur = { c: K.colour, s: [[p[0], p[1], pressure(e)]] };
      redraw();
    });
    c.addEventListener("pointermove", (e) => {
      pen(e);
      if (palm(e)) return;
      if (erasing) { hits(at(e)).forEach((s) => erasing.gone.add(s)); return; }
      if (!K.cur) return;
      const evs = e.getCoalescedEvents ? e.getCoalescedEvents() : [e];
      for (const ev of (evs.length ? evs : [e])) {
        const p = at(ev), last = K.cur.s[K.cur.s.length - 1];
        if (Math.hypot(p[0] - last[0], p[1] - last[1]) < 1.5) continue;
        K.cur.s.push([Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10, Math.round(pressure(ev) * 100) / 100]);
      }
      redraw();
    });
    const end = (e) => {
      pen(e);
      if (erasing) {
        const gone = erasing.gone; erasing = null;
        if (gone.size) change(K.strokes.filter((s) => !gone.has(s)));
        return;
      }
      if (!K.cur) return;
      const s = K.cur; K.cur = null;
      change([...K.strokes, s]);
    };
    c.addEventListener("pointerup", end);
    c.addEventListener("pointercancel", () => { K.cur = null; erasing = null; redraw(); });
  }

  // ------------------------------------------------------------- saving ----

  function png() {
    const c = document.createElement("canvas");
    c.width = W; c.height = H;
    paint(c, 1);
    return c.toDataURL("image/png");
  }

  async function save() {
    const name = root().querySelector('[name="sk-name"]').value.trim() || t("sk.untitled");
    const got = await core.api("POST", `${K.base}/sketches`, { id: K.id, name, strokes: K.strokes, png: png() });
    K.id = got.id; K.name = got.name; K.dirty = false;
    core.toast(t("sk.savedAs", { name: got.name }));
    await draw(K.base, K.ws, true);
  }

  async function load(id) {
    if (!id) { Object.assign(K, { id: "", name: "", strokes: [], undo: [], redo: [], dirty: false }); return; }
    const got = await core.api("GET", `${K.base}/sketches/${encodeURIComponent(id)}`);
    Object.assign(K, { id: got.id, name: got.name, strokes: got.strokes, undo: [], redo: [], dirty: false });
  }

  function askChat() {
    const input = document.querySelector("#edge-chat .edge-chat__ask textarea");
    if (!input) { core.toast(t("sk.noChat"), true); return; }
    input.value = t("sk.ask", { name: K.name, id: K.id });
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
  }

  // -------------------------------------------------------------- page ----

  async function draw(base, ws, force = false) {
    const el = root();
    if (!el) return;
    if (!ws) { el.innerHTML = `<p class="note">${esc(t("model.choose"))}</p>`; return; }
    if (K.ws !== ws) { Object.assign(K, { ws, base, id: "", name: "", strokes: [], undo: [], redo: [], dirty: false }); }
    K.base = base;
    let list = [];
    try { list = await core.api("GET", `${base}/sketches`); } catch (err) { core.toast(failed(err), true); }
    const key = JSON.stringify([ws, K.id, list.map((s) => [s.id, s.name, s.changed])]);
    if (!force && key === K.key && el.querySelector("canvas")) { redraw(); return; }
    K.key = key; K.list = list;
    el.innerHTML = `<div class="sketch">
      <div class="sketch-bar">
        <select name="sk-pick" aria-label="${esc(t("sk.pick"))}">
          <option value="">${esc(t("sk.new"))}</option>
          ${list.map((s) => `<option value="${esc(s.id)}" ${s.id === K.id ? "selected" : ""}>${esc(s.name)}</option>`).join("")}
        </select>
        <input name="sk-name" maxlength="80" placeholder="${esc(t("sk.name"))}" value="${esc(K.name)}" aria-label="${esc(t("sk.name"))}">
        <span class="sketch-colours" role="group" aria-label="${esc(t("sk.colour"))}">
          ${Object.entries(COLOURS).map(([c, hex]) => `<button type="button" data-c="${c}" class="sketch-colour${!K.erase && K.colour === c ? " is-on" : ""}"
            style="--c:${hex}" title="${esc(t(`sk.c.${c}`))}" aria-label="${esc(t(`sk.c.${c}`))}"></button>`).join("")}
        </span>
        <button type="button" data-k="erase" class="${K.erase ? "is-on" : ""}" title="${esc(t("sk.eraseHint"))}">${esc(t("sk.erase"))}</button>
        <button type="button" data-k="undo" title="Ctrl+Z">${esc(t("sk.undo"))}</button>
        <button type="button" data-k="redo" title="Ctrl+Y">${esc(t("sk.redo"))}</button>
        <button type="button" data-k="clear">${esc(t("sk.clear"))}</button>
        <button type="button" data-k="really" class="danger" hidden>${esc(t("sk.really"))}</button>
        <span class="sketch-gap"></span>
        <span class="sketch-state note"></span>
        <button type="button" data-k="save" class="primary">${esc(t("sk.save"))}</button>
        <button type="button" data-k="ask" ${K.id ? "" : "disabled"}>${esc(t("sk.askChat"))}</button>
        ${K.id ? `<a href="${esc(`${base}/sketches/${encodeURIComponent(K.id)}/sketch.svg`)}" target="_blank" rel="noopener">SVG</a>
        <button type="button" data-k="delete" class="danger">${esc(t("sk.delete"))}</button>
        <button type="button" data-k="reallyDelete" class="danger" hidden>${esc(t("sk.reallyDelete"))}</button>` : ""}
      </div>
      <canvas class="sketch-board" aria-label="${esc(t("sk.board"))}"></canvas>
      <p class="note">${esc(t("sk.hint"))}</p></div>`;
    const c = cv();
    wirePointers(c);
    const q = (k) => el.querySelector(`[data-k="${k}"]`);
    el.querySelector('[name="sk-pick"]').onchange = async (e) => {
      if (K.dirty && !el.querySelector(".sketch-state").dataset.warned) {
        el.querySelector(".sketch-state").dataset.warned = "1";
        core.toast(t("sk.unsavedPick"), true);
        e.target.value = K.id; return;
      }
      try { await load(e.target.value); } catch (err) { core.toast(failed(err), true); }
      draw(base, ws, true);
    };
    el.querySelector('[name="sk-name"]').oninput = () => { K.dirty = true; redraw(); };
    el.querySelectorAll("[data-c]").forEach((b) => b.onclick = () => {
      K.colour = b.dataset.c; K.erase = false;
      el.querySelectorAll("[data-c]").forEach((x) => x.classList.toggle("is-on", x === b));
      q("erase").classList.remove("is-on");
    });
    q("erase").onclick = () => {
      K.erase = !K.erase; q("erase").classList.toggle("is-on", K.erase);
      el.querySelectorAll("[data-c]").forEach((x) => x.classList.toggle("is-on", !K.erase && x.dataset.c === K.colour));
    };
    q("undo").onclick = undo; q("redo").onclick = redo;
    q("clear").onclick = () => { q("really").hidden = false; setTimeout(() => { if (q("really")) q("really").hidden = true; }, 4000); };
    q("really").onclick = () => { q("really").hidden = true; if (K.strokes.length) change([]); };
    q("save").onclick = () => busySave(q("save"));
    q("ask").onclick = askChat;
    if (q("delete")) {
      q("delete").onclick = () => { q("reallyDelete").hidden = false; };
      q("reallyDelete").onclick = async () => {
        try { await core.api("DELETE", `${base}/sketches/${encodeURIComponent(K.id)}`); } catch (err) { core.toast(failed(err), true); return; }
        await load(""); draw(base, ws, true);
      };
    }
    requestAnimationFrame(redraw);
  }

  async function busySave(btn) {
    btn.disabled = true;
    try { await save(); } catch (err) { core.toast(failed(err), true); } finally { btn.disabled = false; }
  }

  document.addEventListener("keydown", (e) => {
    const el = root();
    if (!el || el.hidden || !(e.ctrlKey || e.metaKey) || /^(INPUT|TEXTAREA|SELECT)$/.test((e.target || {}).tagName || "")) return;
    const k = e.key.toLowerCase();
    if (k === "z" && !e.shiftKey) { e.preventDefault(); undo(); }
    else if (k === "y" || (k === "z" && e.shiftKey)) { e.preventDefault(); redo(); }
  });
  window.addEventListener("resize", () => { if (root() && !root().hidden) redraw(); });
  window.addEventListener("beforeunload", (e) => { if (K.dirty && K.strokes.length) { e.preventDefault(); e.returnValue = ""; } });

  window.sketchView = { draw };
})();
