/* SPDX-License-Identifier: GPL-3.0-or-later
 * The intake (ADR-0022 in maker-5-shared): what was scanned at the shelf on
 * the phone, label after label into a shelf or box, with photos and notes.
 * The agent describes the items (intake skill); here the person looks at
 * each, changes what is wrong, and checks it in, or drops it. Checking in
 * and dropping are the person's: the agent has no tool for them, and the
 * edge refuses them from one. The cloud checks in only for an admin of the
 * organisation with two-step sign-in: the person who linked this edge.
 *
 * Orders (ADR-0023): an order e-mail dropped here (or its text pasted)
 * becomes expected lines in the cloud, after a preview the person ticks.
 * The e-mail is read here and not kept; only the order number, its date and
 * the lines leave. An item that arrived for a line names it (From order).
 *
 *   window.intakeView.draw()   the tab
 */
(() => {
  "use strict";
  const esc = (s) => core.esc(String(s ?? ""));
  const t = (k, v) => window.i18n.t(k, v);
  const failed = (err) => (err && err.errors) ? err.errors.join("; ") : t("failed");
  const V = { key: "", cats: null, site: null, lines: [], usb: [] };
  /** The cloud's site, where Scan shows a QR for the phone. Only https. */
  async function site() {
    if (V.site === null) {
      try { const s = (await core.api("GET", "/api/cloud")).site || ""; V.site = /^https:\/\/[^/]+/.test(s) ? s.replace(/\/+$/, "") : ""; }
      catch { V.site = ""; }
    }
    return V.site;
  }
  const mark = (x) => (!x.code ? t("in.askItem") : x.code.kind === "m5" ? `${x.family === "dhc" ? "DHC" : "M5"} ${x.code.value}` : x.code.value);
  const photoUrl = (x, p) => `/api/intake/${encodeURIComponent(x.id)}/photos/${encodeURIComponent(p.id)}.jpg`;
  const WHAT = ["device", "box", "bulk"];

  async function draw(force = false) {
    const box = document.getElementById("tab-intake");
    if (!box) return;
    if (document.querySelector("#core-dialog[open] .intake-form")) return;   // never under the person's hand
    let items;
    try { items = await core.api("GET", "/api/intake"); } catch (err) {
      box.innerHTML = `<p class="note">${esc(failed(err))}</p>`; V.key = ""; return;
    }
    try { V.lines = await core.api("GET", "/api/orders"); } catch { V.lines = []; }
    // what is plugged into this computer now (usb.py): the chat takes it into the stock (ADR-0033)
    try { V.usb = await core.api("GET", "/api/usb"); } catch { V.usb = []; }
    const key = JSON.stringify([items, V.lines, V.usb]);
    if (!force && key === V.key && box.querySelector(".intake")) return;
    V.key = key;
    const described = items.filter((x) => x.status === "described").length;
    const scan = await site();
    box.innerHTML = `<div class="intake">
      <div class="intake__bar">
        <span>${esc(t("in.count", { n: items.length, d: described }))}</span>
        <button type="button" class="intake-ask" ${items.some((x) => x.status === "new" && !x.known) ? "" : "disabled"}
          data-help="help.in.ask">${esc(t("in.ask"))}</button>
        <button type="button" class="intake-reload">${esc(t("in.reload"))}</button>
        <button type="button" class="intake-order" data-help="help.or.mail">${esc(t("or.mail"))}</button>
        ${scan ? `<a class="button" href="${esc(scan)}/scan/?mode=intake" target="_blank" rel="noopener"
          data-help="help.in.phone">${esc(t("in.phone"))}</a>` : ""}
      </div>
      ${V.usb.length ? `<h3 class="intake__h">${esc(t("in.usb"))}</h3>
      <ul class="intake__list intake__usb">${V.usb.map((d) => `<li data-port="${esc(d.port)}">
        <span class="intake__thumb intake__thumb--none" aria-hidden="true">⌁</span>
        <span class="intake__text"><b>${esc([d.manufacturer, d.product].filter(Boolean).join(" ") || d.usb_id)}</b>
          <small>${esc(d.usb_id)}${d.serial ? ` · ${esc(t("in.serial"))} ${esc(d.serial)}` : ""}${d.category ? ` · ${esc(d.category)}` : ""}</small></span>
        <button type="button" class="intake-usb">${esc(t("in.usbTake"))}</button></li>`).join("")}</ul>` : ""}
      ${items.length ? `<ul class="intake__list">${items.map((x) => {
        const s = x.suggestion;
        const what = x.known ? t("in.known", { name: x.known.name || x.known.id })
          : s ? `${t(`in.what.${s.what}`)}: ${s.article?.name || s.articleId || ""}${s.qty ? ` × ${s.qty}` : ""}` : t(x.ask ? "in.askNotYet" : "in.notYet");
        return `<li class="intake__item is-${esc(x.status)}" data-id="${esc(x.id)}">
          ${x.photos.length ? `<img src="${esc(photoUrl(x, x.photos[0]))}" alt="" loading="lazy" class="intake__thumb">`
            : `<span class="intake__thumb intake__thumb--none" aria-hidden="true">?</span>`}
          <span class="intake__text"><code>${esc(mark(x))}</code> <b>${esc(what)}</b>
            <small>${esc(x.placeName || "")}${x.note ? ` · ${esc(x.note)}` : ""}${x.qty ? ` · ${x.qty}` : ""}</small></span>
          <button type="button" class="intake-open">${esc(t("in.open"))}</button></li>`;
      }).join("")}</ul>` : `<p class="note">${esc(t("in.empty"))}</p>`}
      ${V.lines.length ? `<h3 class="intake__h">${esc(t("or.expected"))}</h3>
      <ul class="intake__list intake__expected">${V.lines.map((l) => `<li data-line="${esc(l.id)}">
        <span class="intake__text"><b>${esc(l.title)}</b>
          <small>${l.arrived ? `${l.arrived}/${l.qty}` : `× ${l.qty}`} · ${esc(l.orderedAt || "")} · ${esc(l.supplier)} · ${esc(l.articleName || t("or.new"))}</small></span>
      </li>`).join("")}</ul>` : ""}
    </div>`;
    box.querySelector(".intake-reload").onclick = () => draw(true);
    box.querySelector(".intake-ask").onclick = () => ask(t("in.request"));
    box.querySelector(".intake-order").onclick = orderDialog;
    box.querySelectorAll(".intake-usb").forEach((b) => b.onclick = () => {
      const d = V.usb.find((x) => x.port === b.closest("[data-port]").dataset.port);
      if (d) ask(t("in.usbAsk", { name: [d.manufacturer, d.product].filter(Boolean).join(" ") || d.usb_id, port: d.port, id: d.usb_id }));
    });
    box.querySelectorAll(".intake-open").forEach((b) => b.onclick = () => open(b.closest("[data-id]").dataset.id));
  }

  /** A request written into the chat box, for the person to finish and send. */
  function ask(text) {
    const input = document.querySelector("#edge-chat .edge-chat__ask textarea");
    if (!input) { core.toast(t("hw.agentNoChat")); return; }
    input.value = text;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
  }

  async function categories() {
    if (!V.cats) {
      try { V.cats = (await core.api("GET", "/api/catalogue")).map((c) => c.code || c.notation).filter(Boolean); } catch { V.cats = []; }
    }
    return V.cats;
  }

  /** One item: its photos, what it is (as suggested), and Check in or Drop. */
  async function open(id) {
    let got;
    try { got = await core.api("GET", `/api/intake/${encodeURIComponent(id)}`); } catch (err) { core.toast(failed(err), true); return; }
    const x = got.item, s = x.suggestion || {}, a = s.article || {};
    const cats = await categories();
    const known = x.known;
    // a "What is this?" item (ADR-0028) has no place yet: the person picks one at check-in
    let boxes = [];
    if (!x.placeId && !known) { try { boxes = await core.api("GET", "/api/boxes"); } catch { boxes = []; } }
    // what is plugged into this computer now: picking one fills maker, name, serial and a category guess
    let usb = [];
    if (!known) { try { usb = await core.api("GET", "/api/usb"); } catch { usb = []; } }
    const sure = (k) => (s.sure && s.sure[k] ? ` <small class="sure-${esc(s.sure[k])}">${esc(t(`in.sure.${s.sure[k]}`))}</small>` : "");
    const field = (name, label, value, attrs = "") => `<label>${esc(label)}${sure(name)}
      <input name="${name}" value="${esc(value ?? "")}" ${attrs}></label>`;
    core.dialog(`${mark(x)} · ${x.placeName || ""}`, `<div class="intake-form">
      <div class="intake-photos">${got.photos.length ? got.photos.map((p) =>
        `<a href="${esc(photoUrl(x, p))}" target="_blank" rel="noopener"><img src="${esc(photoUrl(x, p))}" alt="${esc(t("in.photo"))}"></a>`).join("")
        : `<p class="note">${esc(t("in.noPhoto"))}</p>`}</div>
      ${x.note || x.qty ? `<p class="note">${esc(t("in.taken"))}: ${esc(x.note || "")}${x.qty ? ` · ${x.qty}` : ""}</p>` : ""}
      ${!x.placeId && !known ? `<label>${esc(t("in.where"))}<select name="placeId">
        <option value="">${esc(t("in.wherePick"))}</option>
        ${boxes.map((b) => `<option value="${esc(b.id)}">${esc(b.name)}${b.kind ? ` · ${esc(b.kind)}` : ""}</option>`).join("")}
      </select></label>` : ""}
      ${known ? `<p>${esc(t("in.knownMove", { name: known.name || known.id, place: x.placeName || "" }))}</p>` : `
      ${V.lines.length ? `<label>${esc(t("or.from"))}<select name="orderLineId">
        <option value="">${esc(t("or.none"))}</option>
        ${V.lines.map((l) => `<option value="${esc(l.id)}" ${s.orderLineId === l.id ? "selected" : ""}>${esc(l.title.slice(0, 60))} × ${l.qty - l.arrived}</option>`).join("")}
      </select></label>` : ""}
      ${usb.length ? `<label>${esc(t("in.usb"))}<select name="usb">
        <option value="">${esc(t("in.usbPick"))}</option>
        ${usb.map((d, i) => `<option value="${i}">${esc([d.manufacturer, d.product].filter(Boolean).join(" ") || d.usb_id)} · ${esc(d.usb_id)}</option>`).join("")}
      </select></label>` : ""}
      <fieldset class="intake-what">${WHAT.map((w) => `<label><input type="radio" name="what" value="${w}" ${(s.what || (x.family === "dhc" ? "device" : "")) === w ? "checked" : ""}>
        ${esc(t(`in.what.${w}`))}</label>`).join("")}</fieldset>
      <label>${esc(t("in.article"))}${sure("articleId")}
        <input name="find" placeholder="${esc(t("in.find"))}" value="${esc(got.article ? got.article.name : "")}" autocomplete="off">
        <input type="hidden" name="articleId" value="${esc(s.articleId || "")}"></label>
      <ul class="intake-found"></ul>
      <div class="intake-new" ${s.articleId ? "hidden" : ""}>
        ${field("name", t("in.name"), a.name, 'maxlength="120"')}
        <label>${esc(t("in.category"))}${sure("category")}<input name="category" list="intake-cats" value="${esc(a.category || "")}">
          <datalist id="intake-cats">${cats.map((c) => `<option value="${esc(c)}">`).join("")}</datalist></label>
        ${field("manufacturer", t("in.maker"), a.manufacturer, 'maxlength="80"')}
        ${field("mpn", t("in.mpn"), a.mpn, 'maxlength="80"')}
      </div>
      ${field("serial", t("in.serial"), s.serial, 'maxlength="80"')}
      ${field("qty", t("in.qty"), s.qty ?? x.qty ?? "", 'type="number" min="1"')}
      ${field("boxName", t("in.boxName"), s.boxName, 'maxlength="120"')}
      ${field("note", t("in.note"), s.note ?? a.note, 'maxlength="500"')}`}
      <div class="actions"><button value="drop" class="danger" formnovalidate>${esc(t("in.drop"))}</button>
        <button value="cancel" formnovalidate>${esc(t("model.cancel"))}</button>
        ${known ? "" : `<button value="save" formnovalidate>${esc(t("in.save"))}</button>`}
        <small class="intake-admin">${esc(t("in.adminonly"))}</small>
        <button value="in" class="primary">${esc(t("in.checkIn"))}</button></div></div>`, (form, dlg) => {
      const q = (n) => form.querySelector(`[name="${n}"]`);
      const shown = () => {
        if (known) return;
        const w = (form.querySelector('[name="what"]:checked') || {}).value;
        q("serial").closest("label").hidden = w !== "device";
        q("qty").closest("label").hidden = w === "device";
        q("boxName").closest("label").hidden = w !== "box";
      };
      if (!known && q("orderLineId")) {
        q("orderLineId").onchange = () => {
          const l = V.lines.find((x) => x.id === q("orderLineId").value);
          if (!l) return;
          const r = form.querySelector(`[name="what"][value="${l.what}"]`);
          if (r) r.checked = true;
          if (l.articleId) {
            q("articleId").value = l.articleId; q("find").value = l.articleName || l.title;
            form.querySelector(".intake-new").hidden = true;
          } else {
            const a = l.article || {};
            q("articleId").value = ""; q("find").value = "";
            form.querySelector(".intake-new").hidden = false;
            q("name").value = a.name || l.title; if (a.category) q("category").value = a.category;
            if (a.manufacturer) q("manufacturer").value = a.manufacturer; if (a.mpn) q("mpn").value = a.mpn;
          }
          q("qty").value = Math.max(1, l.qty - l.arrived);
          shown();
        };
      }
      if (!known && q("usb")) {
        q("usb").onchange = () => {
          const d = usb[Number(q("usb").value)];
          if (!d || q("usb").value === "") return;
          const r = form.querySelector('[name="what"][value="device"]');
          if (r) r.checked = true;
          q("articleId").value = ""; q("find").value = "";
          form.querySelector(".intake-new").hidden = false;
          const maker = (d.manufacturer || "").replace(/\s*(Co\.,?\s*Ltd\.?|Inc\.?|Corp\.?|GmbH)\s*$/i, "").trim();
          q("name").value = [maker, d.product].filter(Boolean).join(" ");
          if (maker) q("manufacturer").value = maker;
          if (d.category) q("category").value = d.category;
          if (d.serial) q("serial").value = d.serial;
          const id = `${t("in.usbNote")} ${d.usb_id}`;
          if (!q("note").value.includes(d.usb_id)) q("note").value = [q("note").value.trim(), id].filter(Boolean).join(" · ");
          shown();
        };
      }
      if (!known) {
        form.querySelectorAll('[name="what"]').forEach((r) => r.onchange = shown);
        shown();
        let timer;
        q("find").oninput = () => {
          q("articleId").value = "";
          form.querySelector(".intake-new").hidden = false;
          clearTimeout(timer);
          timer = setTimeout(async () => {
            const words = q("find").value.trim();
            const list = form.querySelector(".intake-found");
            if (words.length < 2) { list.innerHTML = ""; return; }
            let found = [];
            try { found = await core.api("GET", `/api/stock?q=${encodeURIComponent(words)}`); } catch { /* offline: a new article */ }
            list.innerHTML = found.slice(0, 6).map((f) => `<li><button type="button" data-a="${esc(f.id)}">${esc(f.name)}
              <small>${esc(f.category)} · ${esc(f.tracking)}</small></button></li>`).join("");
            list.querySelectorAll("[data-a]").forEach((b) => b.onclick = () => {
              q("articleId").value = b.dataset.a; q("find").value = found.find((f) => f.id === b.dataset.a).name;
              list.innerHTML = ""; form.querySelector(".intake-new").hidden = true;
            });
          }, 250);
        };
      }
      const suggestion = () => {
        if (known) return null;
        const what = (form.querySelector('[name="what"]:checked') || {}).value;
        const out = { what, sure: s.sure };
        const v = (n) => q(n).value.trim();
        if (q("orderLineId") && v("orderLineId")) out.orderLineId = v("orderLineId");
        if (v("articleId")) out.articleId = v("articleId");
        else out.article = { name: v("name") || v("find"), category: v("category") || "other", manufacturer: v("manufacturer"), mpn: v("mpn") };
        if (what === "device" && v("serial")) out.serial = v("serial");
        if (what !== "device" && v("qty")) out.qty = Number(v("qty"));
        if (what === "box" && v("boxName")) out.boxName = v("boxName");
        if (v("note")) out.note = v("note");
        return out;
      };
      form.onsubmit = async (ev) => {
        const b = ev.submitter && ev.submitter.value;
        if (!b || b === "cancel") { form.onsubmit = null; return; }
        ev.preventDefault();
        const sg = suggestion();
        if (sg && b !== "drop" && !sg.what) { core.toast(t("in.sayWhat"), true); return; }
        try {
          if (b === "drop") await core.api("POST", `/api/intake/${encodeURIComponent(id)}/drop`, {});
          else if (b === "save") await core.api("POST", `/api/intake/${encodeURIComponent(id)}/describe`, { suggestion: sg });
          else {
            const pick = form.querySelector('[name="placeId"]');
            if (pick && !pick.value) { core.toast(t("in.wherePlace"), true); return; }
            const r = await core.api("POST", `/api/intake/${encodeURIComponent(id)}/checkin`,
              { ...(sg ? { suggestion: sg } : {}), ...(pick ? { placeId: pick.value } : {}) });
            const where = pick ? pick.options[pick.selectedIndex].textContent : x.placeName || "";
            core.toast(t(known ? "in.done.moved" : `in.done.${r.kind}`, { place: where }));
          }
        } catch (err) { core.toast(failed(err), true); return; }
        form.onsubmit = null;
        dlg.close();
        await draw(true);
      };
    });
  }

  /**
   * A supplier's document (ADR-0024): an e-mail (.eml) or PDF, dropped,
   * chosen or pasted; each line to expect, link to a part the stock has, or
   * skip; its attachments go onto those parts. The same as the chat's 📎.
   */
  function orderDialog() {
    let pv = null;
    core.dialog(t("or.mail"), `<div class="intake-form order-form">
      <p class="note">${esc(t("or.mailLead"))}</p>
      <label class="order-drop">${esc(t("or.file"))}<input type="file" name="file" accept=".eml,message/rfc822,.pdf,application/pdf,.txt"></label>
      <label>${esc(t("or.paste"))}<textarea name="text" rows="5"></textarea></label>
      <div class="order-preview"></div>
      <div class="actions"><button value="cancel" formnovalidate>${esc(t("model.cancel"))}</button>
        <button value="read" formnovalidate>${esc(t("or.read"))}</button>
        <button value="apply" class="primary" disabled>${esc(t("or.apply"))}</button></div></div>`, (form, dlg) => {
      const zone = form.querySelector(".order-form");
      zone.ondragover = (e) => { e.preventDefault(); };
      zone.ondrop = (e) => {
        e.preventDefault();
        const f = e.dataTransfer && e.dataTransfer.files[0];
        if (f) { const dt = new DataTransfer(); dt.items.add(f); form.querySelector('[name="file"]').files = dt.files; read(); }
      };
      form.querySelector('[name="file"]').onchange = () => read();
      const which = (l, i) => {
        const opts = [];
        if (l.match) opts.push([l.match.id, `${l.match.name} (${t(`or.by.${l.match.by}`)})`]);
        (l.candidates || []).forEach((c) => opts.push([c.id, t("or.maybe", { name: c.name, score: Math.round(c.score * 100) })]));
        if (l.articleId && !opts.some((o) => o[0] === l.articleId)) opts.push([l.articleId, l.articleId]);
        if (!opts.length && !l.known) return esc(t("or.new"));
        return `<select data-a="${i}"><option value="">${esc(t("or.new"))}</option>${opts.map(([id, label]) =>
          `<option value="${esc(id)}" ${id === l.articleId ? "selected" : ""}>${esc(label)}</option>`).join("")}</select>`
          + (l.known ? ` <small>${esc(t("or.known"))}</small>` : "");
      };
      const show = () => {
        const box = form.querySelector(".order-preview");
        const head = [pv.supplier, pv.ref, pv.date, t(`or.kind.${pv.kind}`)].filter(Boolean).map(esc).join(" · ");
        box.innerHTML = `<p><b>${head}</b></p>
          ${pv.lines.length ? "" : `<p class="note">${esc(t("or.noLines"))}</p>`}
          <table class="order-lines"><thead><tr><th>${esc(t("or.do"))}</th><th>${esc(t("or.title"))}</th><th>${esc(t("in.qty"))}</th>
            <th>${esc(t("or.is"))}</th></tr></thead><tbody>
          ${pv.lines.map((l, i) => `<tr class="${l.known ? "is-known" : ""}"><td><select data-do="${i}">${["expect", "link", "skip"].map((a) =>
              `<option value="${a}" ${l.action === a ? "selected" : ""}>${esc(t(`or.act.${a}`))}</option>`).join("")}</select></td>
            <td>${esc(l.title)}${l.unitPrice != null ? ` <small>${esc(l.unitPrice)} ${esc(l.currency || "")}</small>` : ""}</td>
            <td><input type="number" min="1" data-q="${i}" value="${l.qty}" class="order-qty">${l.pack > 1 ? ` <small>${esc(t("or.pack", { n: l.ordered, each: l.pack }))}</small>` : ""}</td>
            <td>${which(l, i)}</td></tr>`).join("")}</tbody></table>
          ${(pv.attachments || []).length ? `<p class="note">${esc(t("or.docs", { list: pv.attachments.map((x) => x.name).join(", ") }))}</p>` : ""}`;
        box.querySelectorAll("[data-do]").forEach((c) => c.onchange = () => { pv.lines[+c.dataset.do].action = c.value; });
        box.querySelectorAll("[data-a]").forEach((c) => c.onchange = () => { pv.lines[+c.dataset.a].articleId = c.value || null; });
        box.querySelectorAll("[data-q]").forEach((c) => c.onchange = () => { pv.lines[+c.dataset.q].qty = Math.max(1, +c.value || 1); });
        form.querySelector('[value="apply"]').disabled = !pv.lines.length;
      };
      async function read() {
        const f = form.querySelector('[name="file"]').files[0];
        const text = form.querySelector('[name="text"]').value;
        let r;
        try {
          if (f) {
            const fd = new FormData(); fd.append("file", f);
            const res = await fetch("/api/suppliers/preview", { method: "POST", body: fd });
            r = await res.json().catch(() => ({}));
            if (!res.ok) throw r;
          } else r = await core.api("POST", "/api/suppliers/preview", { text });
        } catch (err) { core.toast(failed(err), true); return; }
        pv = r; show();
      }
      form.onsubmit = async (ev) => {
        const b = ev.submitter && ev.submitter.value;
        if (!b || b === "cancel") { form.onsubmit = null; return; }
        ev.preventDefault();
        if (b === "read") { await read(); return; }
        const bad = pv.lines.find((l) => l.action === "link" && !l.articleId && !l.known);
        if (bad) { core.toast(t("or.linkWhich", { title: bad.title }), true); return; }
        try {
          const r = await core.api("POST", "/api/suppliers/apply", { preview: pv });
          core.toast(t("or.added", { n: r.added, skipped: r.skipped, linked: r.linked.length, docs: r.documents.length }));
        } catch (err) { core.toast(failed(err), true); return; }
        form.onsubmit = null;
        dlg.close();
        await draw(true);
      };
    });
  }

  window.intakeView = { draw };
})();
