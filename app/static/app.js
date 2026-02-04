/* global fetch */

const state = {
  projectId: null,
  audioId: null,
  audioFilename: null,
  stripeSec: 10,
  spans: [],
  rules: [],
  hyperparameters: null,
  showSpectrogram: false,
  activeSpanId: null,
  stripeCanvases: new Map(), // stripeIndex -> { base, overlay, width, height }
};

function qs(sel) {
  const el = document.querySelector(sel);
  if (!el) throw new Error(`Missing element: ${sel}`);
  return el;
}

function toast(msg) {
  const el = qs("#toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), 1500);
}

function msToTime(ms) {
  const s = Math.floor(ms / 1000);
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

function spanText(span) {
  if (span.type === "common") return (span.selected && span.selected.text) || "";
  const vId = span.selected_variant_id;
  const v = (span.variants || []).find((x) => x.variant_id === vId) || (span.variants || [])[0];
  return v ? v.text : "";
}

function setActiveSpan(spanId) {
  state.activeSpanId = spanId;
  document.querySelectorAll(".spanBlock").forEach((el) => el.classList.toggle("active", el.dataset.spanId === spanId));
}

function audioEl() {
  return qs("#audio");
}

async function apiJson(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${txt}`);
  }
  return await res.json();
}

function enableControls(enabled) {
  const ids = [
    "#runAsrBtn",
    "#playPauseBtn",
    "#prevBtn",
    "#nextBtn",
    "#exportJsonBtn",
    "#exportSrtBtn",
    "#exportVttBtn",
    "#exportTxtBtn",
    "#undoBtn",
    "#redoBtn",
    "#applyAllPreviewBtn",
    "#applyAllBtn",
    "#hpSaveBtn",
  ];
  ids.forEach((id) => (qs(id).disabled = !enabled));
}

function updateStatus() {
  qs("#statusProject").textContent = `Project: ${state.projectId || "—"}`;
  const name = state.audioFilename ? ` (${state.audioFilename})` : "";
  qs("#statusAudio").textContent = `Audio: ${state.audioId || "—"}${name}`;
}

function groupSpansByStripe() {
  const stripeMs = state.stripeSec * 1000;
  const maxEnd = state.spans.reduce((m, s) => Math.max(m, s.end_ms), 0);
  const stripeCount = Math.max(1, Math.floor(maxEnd / stripeMs) + 1);
  const stripes = Array.from({ length: stripeCount }, (_, i) => ({ index: i, spans: [] }));
  for (const s of state.spans) {
    const idx = Math.floor(s.start_ms / stripeMs);
    if (!stripes[idx]) continue;
    stripes[idx].spans.push(s);
  }
  return stripes;
}

function renderRules() {
  const list = qs("#rulesList");
  list.innerHTML = "";

  if (!state.rules.length) {
    const empty = document.createElement("div");
    empty.className = "preview";
    empty.textContent = "No rules yet. Edits and swaps will create rules here.";
    list.appendChild(empty);
    return;
  }

  for (const r of state.rules) {
    const card = document.createElement("div");
    card.className = "rule";
    card.dataset.ruleId = r.rule_id;

    const row1 = document.createElement("div");
    row1.className = "row";
    const left = document.createElement("div");
    left.innerHTML = `<div class="fromto"><span class="meta">${r.type}</span><br><span class="meta">from</span> <code>${escapeHtml(
      r.from,
    )}</code><br><span class="meta">to</span> <code>${escapeHtml(r.to)}</code></div>`;
    const right = document.createElement("div");
    right.style.display = "flex";
    right.style.gap = "8px";
    right.style.alignItems = "center";

    const enabled = document.createElement("input");
    enabled.type = "checkbox";
    enabled.checked = !!r.enabled;
    enabled.addEventListener("change", async () => {
      await apiJson(`/api/project/${state.projectId}/rule/update`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rule_id: r.rule_id, enabled: enabled.checked }),
      }).then((d) => {
        state.rules = d.rules;
        renderRules();
      });
    });

    const enabledLabel = document.createElement("label");
    enabledLabel.className = "inline";
    enabledLabel.appendChild(enabled);
    enabledLabel.appendChild(document.createTextNode("enabled"));

    right.appendChild(enabledLabel);
    row1.appendChild(left);
    row1.appendChild(right);
    card.appendChild(row1);

    const row2 = document.createElement("div");
    row2.className = "row";
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `min_len=${r.min_len} hits=${r.hit_count}`;
    const actions = document.createElement("div");
    actions.className = "actions";
    const previewBtn = document.createElement("button");
    previewBtn.textContent = "Preview";
    previewBtn.addEventListener("click", async () => {
      const out = await apiJson(`/api/audio/${state.audioId}/apply_rules`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preview_only: true, rule_ids: [r.rule_id] }),
      });
      renderPreview(out.preview, `Preview: rule ${r.rule_id}`);
    });
    const applyBtn = document.createElement("button");
    applyBtn.textContent = "Apply";
    applyBtn.addEventListener("click", async () => {
      const out = await apiJson(`/api/audio/${state.audioId}/apply_rules`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preview_only: false, rule_ids: [r.rule_id] }),
      });
      state.spans = out.spans;
      state.rules = out.rules;
      renderAll();
      toast(`Applied rule (${out.changed_count} spans). Ctrl+Z to undo.`);
    });
    actions.appendChild(previewBtn);
    actions.appendChild(applyBtn);
    row2.appendChild(meta);
    row2.appendChild(actions);
    card.appendChild(row2);

    list.appendChild(card);
  }
}

function renderPreview(preview, title) {
  const box = qs("#rulesPreview");
  if (!preview) {
    box.textContent = "";
    return;
  }
  let out = `${title}\nAffected: ${preview.affected_count}\n\n`;
  for (const s of preview.samples || []) {
    out += `- ${s.span_id}: "${s.before}" -> "${s.after}"\n`;
  }
  box.textContent = out.trimEnd();
}

function renderStats() {
  const total = state.spans.length;
  const conflict = state.spans.filter((s) => s.type === "conflict").length;
  const unconfirmed = state.spans.filter((s) => s.state === "unconfirmed" || s.state === "auto_applied").length;
  const confirmed = state.spans.filter((s) => s.state === "confirmed" || s.state === "edited").length;
  qs("#statsBox").textContent = `spans: ${total}\nconflicts: ${conflict}\nunconfirmed/auto_applied: ${unconfirmed}\nconfirmed/edited: ${confirmed}\nrules: ${state.rules.length}`;
}

function renderHyperparameters() {
  if (!state.hyperparameters) return;
  qs("#hpMinEdit").value = String(state.hyperparameters.min_len_for_edit_rules ?? 2);
  qs("#hpMinSwap").value = String(state.hyperparameters.min_len_for_swap_rules ?? 1);
  qs("#hpMatchMode").value = state.hyperparameters.match_mode ?? "whole_word";
  qs("#hpSubstringFallback").checked = !!state.hyperparameters.allow_substring_fallback;
}

function renderAll() {
  updateStatus();
  renderStripes();
  renderRules();
  renderHyperparameters();
  renderStats();
}

function renderStripes() {
  const container = qs("#stripes");
  container.innerHTML = "";
  state.stripeCanvases.clear();

  const stripes = groupSpansByStripe();
  const stripeMs = state.stripeSec * 1000;

  for (const stripe of stripes) {
    const stripeStart = stripe.index * stripeMs;
    const stripeEnd = stripeStart + stripeMs;

    const wrap = document.createElement("div");
    wrap.className = "stripe";
    wrap.dataset.stripeIndex = String(stripe.index);

    const header = document.createElement("div");
    header.className = "stripeHeader";
    header.innerHTML = `<div class="t">Stripe ${stripe.index} • ${msToTime(stripeStart)} - ${msToTime(
      stripeEnd,
    )}</div><div class="t">${stripe.spans.length} spans</div>`;
    wrap.appendChild(header);

    const wavBar = document.createElement("div");
    wavBar.className = "wavBar";
    wavBar.textContent = "wav";
    const cursor = document.createElement("div");
    cursor.className = "cursor";
    wavBar.appendChild(cursor);
    wavBar.addEventListener("click", (e) => {
      const rect = wavBar.getBoundingClientRect();
      const ratio = clamp((e.clientX - rect.left) / rect.width, 0, 1);
      const tMs = stripeStart + ratio * stripeMs;
      seekAndPlay(tMs);
    });
    wrap.appendChild(wavBar);

    const body = document.createElement("div");
    body.className = "stripeBody";

    const specArea = document.createElement("div");
    specArea.className = "specArea";
    if (state.showSpectrogram) specArea.classList.add("visible");
    const specWrap = document.createElement("div");
    specWrap.className = "specWrap";
    const baseCanvas = document.createElement("canvas");
    baseCanvas.className = "specBase";
    baseCanvas.width = 1200;
    baseCanvas.height = 200;
    const overlayCanvas = document.createElement("canvas");
    overlayCanvas.className = "specOverlay";
    overlayCanvas.width = 1200;
    overlayCanvas.height = 200;
    specWrap.appendChild(baseCanvas);
    specWrap.appendChild(overlayCanvas);
    specArea.appendChild(specWrap);
    body.appendChild(specArea);

    state.stripeCanvases.set(stripe.index, {
      base: baseCanvas,
      overlay: overlayCanvas,
      width: baseCanvas.width,
      height: baseCanvas.height,
      stripeStart,
      stripeEnd,
      cursorEl: cursor,
    });

    overlayCanvas.addEventListener("click", (e) => {
      const rect = overlayCanvas.getBoundingClientRect();
      const ratio = clamp((e.clientX - rect.left) / rect.width, 0, 1);
      const tMs = stripeStart + ratio * stripeMs;
      seekAndPlay(tMs);
    });

    const lane = document.createElement("div");
    lane.className = "spanLane";

    for (const s of stripe.spans) {
      const spanEl = document.createElement("div");
      spanEl.className = `spanBlock ${s.type}`;
      spanEl.dataset.spanId = s.span_id;
      spanEl.dataset.state = s.state;

      const clippedStart = Math.max(stripeStart, s.start_ms);
      const clippedEnd = Math.min(stripeEnd, s.end_ms);
      const leftRatio = clamp((clippedStart - stripeStart) / stripeMs, 0, 1);
      const rightRatio = clamp((clippedEnd - stripeStart) / stripeMs, 0, 1);
      const widthRatio = Math.max(0.02, rightRatio - leftRatio);
      spanEl.style.left = `${leftRatio * 100}%`;
      spanEl.style.width = `${widthRatio * 100}%`;

      spanEl.addEventListener("click", () => {
        setActiveSpan(s.span_id);
      });

      const meta = document.createElement("div");
      meta.className = "meta";
      meta.textContent = `${msToTime(s.start_ms)} - ${msToTime(s.end_ms)}`;
      spanEl.appendChild(meta);

      if (s.type === "common") {
        const text = document.createElement("div");
        text.className = "spanText";
        text.textContent = spanText(s);
        spanEl.appendChild(text);
      } else {
        const list = document.createElement("div");
        list.className = "candList";

        const allVariants = s.variants || [];
        let displayVariants = allVariants;
        if (s.state === "confirmed" || s.state === "edited") {
          const selId = s.selected_variant_id;
          const selected = selId ? allVariants.find((x) => x.variant_id === selId) : null;
          if (selected) {
            displayVariants = [selected, ...allVariants.filter((x) => x.variant_id !== selId)];
          }
        }
        displayVariants = displayVariants.slice(0, 3);

        displayVariants.forEach((v, idx) => {
          const cand = document.createElement("div");
          cand.className = "cand";
          if (v.variant_id === s.selected_variant_id) cand.classList.add("selected");
          cand.addEventListener("click", async (e) => {
            e.stopPropagation();
            setActiveSpan(s.span_id);
            const locked = s.state === "confirmed" || s.state === "edited";
            const isSelected = v.variant_id === s.selected_variant_id;

            if (e.altKey) {
              await openEditor(s.span_id, locked);
              return;
            }
            if (locked && isSelected) {
              await openEditor(s.span_id, true);
              return;
            }
            await chooseVariant(s.span_id, v.variant_id, locked || e.shiftKey, true);
          });
          cand.innerHTML = `<div class="candName">Cand_${idx + 1}</div><div class="candText">${escapeHtml(v.text)}</div>`;
          list.appendChild(cand);
        });
        spanEl.appendChild(list);
      }

      const locked = s.state === "confirmed" || s.state === "edited";
      if (locked) {
        const note = document.createElement("div");
        note.className = "lockedNote";
        note.textContent = "Locked. Hold Shift when confirming/changing.";
        spanEl.appendChild(note);
      }

      lane.appendChild(spanEl);
    }

    body.appendChild(lane);
    wrap.appendChild(body);
    container.appendChild(wrap);
  }

  if (state.showSpectrogram) {
    loadAllSpectrogramTiles().catch((e) => toast(String(e)));
  }

  if (state.activeSpanId) {
    setActiveSpan(state.activeSpanId);
  }
}

async function loadAllSpectrogramTiles() {
  if (!state.audioId) return;
  const entries = Array.from(state.stripeCanvases.entries());
  for (const [stripeIndex, obj] of entries) {
    const url = `/api/audio/${state.audioId}/spectrogram_tile?stripe_index=${stripeIndex}&width=${obj.width}&height=${obj.height}`;
    const res = await fetch(url);
    if (!res.ok) continue;
    const blob = await res.blob();
    const img = await blobToImage(blob);
    const ctx = obj.base.getContext("2d");
    ctx.clearRect(0, 0, obj.width, obj.height);
    ctx.drawImage(img, 0, 0, obj.width, obj.height);
  }
}

function blobToImage(blob) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = (e) => reject(e);
    img.src = url;
  });
}

function clamp(v, a, b) {
  return Math.max(a, Math.min(b, v));
}

function seekAndPlay(tMs) {
  const a = audioEl();
  a.currentTime = tMs / 1000;
  a.play().catch(() => {});
}

async function refreshSpans() {
  if (!state.audioId) return;
  const d = await apiJson(`/api/audio/${state.audioId}/spans`);
  state.projectId = d.project_id;
  state.audioId = d.audio_id;
  state.stripeSec = d.stripe_sec;
  state.spans = d.spans || [];
  state.rules = d.rules || [];
  state.hyperparameters = d.hyperparameters || null;
  renderAll();
}

async function chooseVariant(spanId, variantId, force, confirm) {
  try {
    await apiJson(`/api/audio/${state.audioId}/edit_span`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ span_id: spanId, selected_variant_id: variantId, confirm: !!confirm, force }),
    }).then((d) => {
      // update local span and rules quickly
      state.rules = d.rules || state.rules;
      const idx = state.spans.findIndex((s) => s.span_id === spanId);
      if (idx >= 0) state.spans[idx] = d.span;
      renderAll();
    });
    toast(confirm ? `Confirmed variant ${variantId}. Ctrl+Z to undo.` : `Selected variant ${variantId}.`);
  } catch (e) {
    toast(String(e.message || e));
  }
}

function findActiveSpan() {
  if (!state.activeSpanId) return null;
  return state.spans.find((s) => s.span_id === state.activeSpanId) || null;
}

function findSpanAtTime(tMs) {
  return state.spans.find((s) => tMs >= s.start_ms && tMs < s.end_ms) || null;
}

function jumpUnconfirmed(direction) {
  const currentIdx = state.activeSpanId ? state.spans.findIndex((s) => s.span_id === state.activeSpanId) : -1;
  const spans = state.spans;
  const isTarget = (s) =>
    (s.state === "unconfirmed" || s.state === "auto_applied") && (s.type === "conflict" || spans.filter((x) => x.type === "conflict").length === 0);

  if (direction > 0) {
    for (let i = currentIdx + 1; i < spans.length; i++) {
      if (isTarget(spans[i])) return spans[i];
    }
  } else {
    for (let i = (currentIdx >= 0 ? currentIdx - 1 : spans.length - 1); i >= 0; i--) {
      if (isTarget(spans[i])) return spans[i];
    }
  }
  return null;
}

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

async function openEditor(spanId, force) {
  const span = state.spans.find((s) => s.span_id === spanId);
  if (!span) return;

  const host = document.querySelector(`.spanBlock[data-span-id="${spanId}"]`);
  if (!host) return;

  if (host.querySelector(".editor")) return;

  const input = document.createElement("input");
  input.type = "text";
  input.value = spanText(span);
  input.placeholder = "Edit text…";

  const saveBtn = document.createElement("button");
  saveBtn.textContent = "Save";
  const cancelBtn = document.createElement("button");
  cancelBtn.textContent = "Cancel";

  const editor = document.createElement("div");
  editor.className = "editor";
  editor.appendChild(input);
  editor.appendChild(saveBtn);
  editor.appendChild(cancelBtn);
  host.appendChild(editor);

  const cleanup = () => {
    editor.remove();
  };

  const save = async () => {
    try {
      const d = await apiJson(`/api/audio/${state.audioId}/edit_span`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ span_id: spanId, new_text: input.value, confirm: true, force }),
      });
      state.rules = d.rules || state.rules;
      const idx = state.spans.findIndex((s) => s.span_id === spanId);
      if (idx >= 0) state.spans[idx] = d.span;
      cleanup();
      renderAll();
      toast("Saved edit. Ctrl+Z to undo.");
    } catch (e) {
      toast(String(e.message || e));
    }
  };

  saveBtn.addEventListener("click", save);
  cancelBtn.addEventListener("click", cleanup);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      save();
    } else if (e.key === "Escape") {
      e.preventDefault();
      cleanup();
    }
  });
  input.focus();
  input.select();
}

function wireTabs() {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
    });
  });
}

function wireToolbar() {
  qs("#showSpecToggle").addEventListener("change", async (e) => {
    state.showSpectrogram = !!e.target.checked;
    renderStripes();
    if (state.showSpectrogram) {
      await loadAllSpectrogramTiles();
      toast("Spectrogram ON");
    } else {
      toast("Spectrogram OFF");
    }
  });

  qs("#speedSelect").addEventListener("change", (e) => {
    audioEl().playbackRate = parseFloat(e.target.value);
  });

  qs("#playPauseBtn").addEventListener("click", () => {
    const a = audioEl();
    if (a.paused) a.play().catch(() => {});
    else a.pause();
  });

  qs("#prevBtn").addEventListener("click", () => {
    const target = jumpUnconfirmed(-1);
    if (!target) return toast("No previous unconfirmed span.");
    setActiveSpan(target.span_id);
    seekAndPlay(target.start_ms);
  });
  qs("#nextBtn").addEventListener("click", () => {
    const target = jumpUnconfirmed(+1);
    if (!target) return toast("No next unconfirmed span.");
    setActiveSpan(target.span_id);
    seekAndPlay(target.start_ms);
  });

  qs("#undoBtn").addEventListener("click", async () => {
    const out = await apiJson(`/api/audio/${state.audioId}/undo`, { method: "POST" });
    state.spans = out.spans || state.spans;
    renderAll();
    toast(out.ok ? "Undo." : "Nothing to undo.");
  });
  qs("#redoBtn").addEventListener("click", async () => {
    const out = await apiJson(`/api/audio/${state.audioId}/redo`, { method: "POST" });
    state.spans = out.spans || state.spans;
    renderAll();
    toast(out.ok ? "Redo." : "Nothing to redo.");
  });

  qs("#applyAllPreviewBtn").addEventListener("click", async () => {
    const out = await apiJson(`/api/audio/${state.audioId}/apply_rules`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preview_only: true, apply_all_enabled: true }),
    });
    renderPreview(out.preview, "Preview: all enabled rules");
  });

  qs("#applyAllBtn").addEventListener("click", async () => {
    const out = await apiJson(`/api/audio/${state.audioId}/apply_rules`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preview_only: false, apply_all_enabled: true }),
    });
    state.spans = out.spans;
    state.rules = out.rules;
    renderAll();
    toast(`Applied all enabled rules (${out.changed_count} spans). Ctrl+Z to undo.`);
  });

  qs("#hpSaveBtn").addEventListener("click", async () => {
    const payload = {
      min_len_for_edit_rules: parseInt(qs("#hpMinEdit").value || "0", 10),
      min_len_for_swap_rules: parseInt(qs("#hpMinSwap").value || "0", 10),
      match_mode: qs("#hpMatchMode").value,
      allow_substring_fallback: qs("#hpSubstringFallback").checked,
    };
    const out = await apiJson(`/api/project/${state.projectId}/hyperparameters/update`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.hyperparameters = out.hyperparameters;
    renderHyperparameters();
    toast("Saved hyperparameters.");
  });

  qs("#exportJsonBtn").addEventListener("click", () => exportFormat("json"));
  qs("#exportTxtBtn").addEventListener("click", () => exportFormat("txt"));
  qs("#exportSrtBtn").addEventListener("click", () => exportFormat("srt"));
  qs("#exportVttBtn").addEventListener("click", () => exportFormat("vtt"));

  qs("#uploadBtn").addEventListener("click", uploadFlow);
  qs("#runAsrBtn").addEventListener("click", runAsrFlow);
}

async function exportFormat(fmt) {
  const res = await fetch(`/api/audio/${state.audioId}/export?format=${fmt}`, { method: "POST" });
  if (!res.ok) return toast("Export failed.");
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${state.audioId}.${fmt}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

async function uploadFlow() {
  const file = qs("#fileInput").files[0];
  if (!file) return toast("Pick an audio file first.");

  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch("/api/audio/upload", { method: "POST", body: fd });
  if (!res.ok) return toast("Upload failed.");
  const d = await res.json();

  state.projectId = d.project_id;
  state.audioId = d.audio_id;
  state.audioFilename = file.name || null;
  state.activeSpanId = null;
  updateStatus();

  const audio = audioEl();
  audio.src = d.stream_url;
  audio.load();
  enableControls(true);
  toast("Uploaded. Run ASR next.");
}

async function runAsrFlow() {
  if (!state.audioId) return;
  await apiJson(`/api/audio/${state.audioId}/run_asr`, { method: "POST" });
  await refreshSpans();
  toast("ASR done. Use N/P and 1/2/3 to confirm.");
}

function wireKeyboard() {
  document.addEventListener("keydown", async (e) => {
    const a = audioEl();

    // Undo/redo
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      qs("#undoBtn").click();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === "y" || (e.shiftKey && e.key.toLowerCase() === "z"))) {
      e.preventDefault();
      qs("#redoBtn").click();
      return;
    }

    if (e.key === " " && !isTypingTarget(e.target)) {
      e.preventDefault();
      qs("#playPauseBtn").click();
      return;
    }

    if (!state.audioId) return;

    if (!isTypingTarget(e.target) && (e.key === "n" || e.key === "N")) {
      e.preventDefault();
      qs("#nextBtn").click();
      return;
    }
    if (!isTypingTarget(e.target) && (e.key === "p" || e.key === "P")) {
      e.preventDefault();
      qs("#prevBtn").click();
      return;
    }

    if (!isTypingTarget(e.target) && (e.key === "e" || e.key === "E")) {
      e.preventDefault();
      const s = findActiveSpan();
      if (!s) return toast("No active span (click a span first).");
      await openEditor(s.span_id, e.shiftKey);
      return;
    }

    if (!isTypingTarget(e.target) && e.key === "Enter") {
      e.preventDefault();
      const s = findActiveSpan();
      if (!s) return toast("No active span (click a span first).");
      await apiJson(`/api/audio/${state.audioId}/edit_span`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ span_id: s.span_id, confirm: true, force: e.shiftKey }),
      }).then((d) => {
        const idx = state.spans.findIndex((x) => x.span_id === s.span_id);
        if (idx >= 0) state.spans[idx] = d.span;
        state.rules = d.rules || state.rules;
        renderAll();
      });
      toast("Confirmed span. Ctrl+Z to undo.");
      return;
    }

    // Number keys: confirm variants for active conflict span
    if (!isTypingTarget(e.target) && ["1", "2", "3"].includes(e.key)) {
      const s = findActiveSpan();
      if (!s) return toast("No active span (click a conflict span first).");
      if (s.type !== "conflict") return toast("Active span is not a conflict.");
      const idx = parseInt(e.key, 10) - 1;
      const v = (s.variants || [])[idx];
      if (!v) return toast("Variant does not exist.");
      await chooseVariant(s.span_id, v.variant_id, e.shiftKey, true);
      return;
    }

    // Swap (S) for 2-variant conflicts
    if (!isTypingTarget(e.target) && (e.key === "s" || e.key === "S")) {
      const s = findActiveSpan();
      if (!s || s.type !== "conflict") return;
      const vars = s.variants || [];
      if (vars.length !== 2) return toast("Swap only works for 2 variants.");
      const next = vars[0].variant_id === s.selected_variant_id ? vars[1] : vars[0];
      await chooseVariant(s.span_id, next.variant_id, e.shiftKey, true);
    }
  });
}

function isTypingTarget(el) {
  return el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable);
}

function startRafLoop() {
  const a = audioEl();
  function tick() {
    const tMs = a.currentTime * 1000;
    const stripeMs = state.stripeSec * 1000;
    for (const [idx, obj] of state.stripeCanvases.entries()) {
      // timeline cursor
      if (obj.cursorEl) {
        const inStripe = tMs >= obj.stripeStart && tMs < obj.stripeEnd;
        obj.cursorEl.style.opacity = inStripe ? "1" : "0";
        if (inStripe) {
          const ratio = (tMs - obj.stripeStart) / stripeMs;
          obj.cursorEl.style.left = `${ratio * 100}%`;
        }
      }

      // spectrogram cursor
      const octx = obj.overlay.getContext("2d");
      octx.clearRect(0, 0, obj.width, obj.height);
      if (state.showSpectrogram && tMs >= obj.stripeStart && tMs < obj.stripeEnd) {
        const x = ((tMs - obj.stripeStart) / stripeMs) * obj.width;
        octx.strokeStyle = "rgba(78,161,255,0.95)";
        octx.lineWidth = 2;
        octx.beginPath();
        octx.moveTo(x, 0);
        octx.lineTo(x, obj.height);
        octx.stroke();
      }
    }

    // active span auto-follow (soft)
    const current = findSpanAtTime(tMs);
    if (current && current.span_id !== state.activeSpanId) {
      setActiveSpan(current.span_id);
    }

    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

async function init() {
  wireTabs();
  wireToolbar();
  wireKeyboard();
  updateStatus();
  enableControls(false);
  startRafLoop();

  // Default demo: load repo `test.wav` (server-side) and show spans immediately.
  try {
    const boot = await apiJson("/api/demo/bootstrap?force_asr=true", { method: "POST" });
    state.projectId = boot.project_id;
    state.audioId = boot.audio_id;
    state.audioFilename = boot.filename || "test.wav";
    const audio = audioEl();
    audio.src = boot.stream_url;
    audio.load();
    audio.playbackRate = parseFloat(qs("#speedSelect").value);
    enableControls(true);
    await refreshSpans();
    if (!state.spans.length) {
      await runAsrFlow();
    }
    toast("Loaded default test.wav.");
  } catch (e) {
    // Demo is best-effort; user can still upload manually.
    toast("Demo load failed; please Upload an audio file.");
  }
}

init().catch((e) => toast(String(e)));
