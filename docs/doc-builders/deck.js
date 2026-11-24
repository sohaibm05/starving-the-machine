// deck.js — Starving the Machine, 13-slide talk (docs/slides-outline.md). usage: node deck.js <repo> <out.pptx>
const pptxgen = require("pptxgenjs");
const path = require("path");
const fs = require("fs");
// Optional: writes THEME's colours into the deck's theme part (Anthropic pptx skill helper). Without
// it the deck still builds; only the few scheme-coloured elements fall back to Office's palette.
let applyTheme = async () => {};
try { ({ applyTheme } = require(process.env.PPTX_SKILL + "/scripts/apply_theme.js")); } catch (e) { /* optional */ }

const REPO = process.argv[2], OUT = process.argv[3];
const FIG = (n) => path.join(REPO, "docs", "figures", n + ".png");

const THEME = {
  name: "Starving the Machine", headFontFace: "Cambria", bodyFontFace: "Calibri",
  colors: { dk1: "1E222B", lt1: "FFFFFF", dk2: "2B3340", lt2: "F2F4F7",
            accent1: "E4572E", accent2: "4F6D7A", accent3: "8AA4AF", accent4: "F2A541",
            accent5: "2E7D5B", accent6: "9B2D20", hlink: "4F6D7A", folHlink: "8AA4AF" },
};
const HEX = THEME.colors;

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9";          // 10 x 5.625 in
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Starving the Machine";
const C = pres.SchemeColor;

// ---- layouts ---------------------------------------------------------------------------------
pres.defineSlideMaster({
  title: "DARK_TITLE", background: { color: HEX.dk1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 1.55, w: 8.8, h: 1.1,
      fontSize: 36, bold: true, color: C.background1, fontFace: THEME.headFontFace, valign: "bottom", align: "left" }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.6, y: 2.75, w: 8.8, h: 1.4,
      fontSize: 18, color: C.accent3, fontFace: THEME.bodyFontFace, valign: "top", align: "left" }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT", background: { color: HEX.lt1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.5, y: 0.3, w: 9.0, h: 0.75,
      fontSize: 26, bold: true, color: C.text1, fontFace: THEME.headFontFace, valign: "middle", align: "left", margin: 0 }, text: "" } },
  ],
  slideNumber: { x: 9.2, y: 5.2, w: 0.5, h: 0.3, fontSize: 10, color: HEX.accent2 },
});

const tb = (slide, text, o) => slide.addText(text, { isTextBox: true, fontFace: THEME.bodyFontFace, ...o });
const card = (slide, x, y, w, h, fill = HEX.lt2, name) =>
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: fill },
    line: { color: fill }, objectName: name });
function stat(slide, x, y, w, big, small, color = HEX.accent1, size = 40) {
  tb(slide, big, { x, y, w, h: 0.75, fontSize: size, bold: true, color, margin: 0, fontFace: THEME.headFontFace });
  tb(slide, small, { x, y: y + 0.75, w, h: 0.6, fontSize: 12, color: HEX.dk2, margin: 0, valign: "top" });
}
function figure(slide, name, x, y, w) {
  const b = fs.readFileSync(FIG(name));
  const h = w * (b.readUInt32BE(20) / b.readUInt32BE(16));
  slide.addImage({ path: FIG(name), x, y, w, h, altText: name });
  return h;
}
const bullets = (slide, items, o) => tb(slide, items.map((t, i) => ({ text: t,
  options: { bullet: { indent: 14 }, breakLine: i < items.length - 1, paraSpaceAfter: 6 } })),
  { fontSize: 14, color: HEX.dk2, valign: "top", ...o });
const SRC = (slide, text) => tb(slide, text, { x: 0.5, y: 5.2, w: 8.5, h: 0.3, fontSize: 9, color: HEX.accent2, margin: 0 });

// ---- 1. title ----------------------------------------------------------------------------------
pres.addSection({ title: "Opening" });
let s = pres.addSlide({ masterName: "DARK_TITLE", sectionTitle: "Opening" });
s.addText("Starving the Machine", { placeholder: "title" });
s.addText("An unprivileged user can make Linux kill your local LLM, with no exploit at all.\nApplied OS, Cyber Defense and AI Agents · final research project", { placeholder: "body" });
s.addNotes("Research question: for a memory-mapped local LLM and a co-located monitor, how do the kernel OOM killer, earlyoom and systemd-oomd differ as attack surfaces when an unprivileged, cross-user process induces memory pressure? And what does each protection cost in tokens/sec? Builds on Bossi et al., DIMVA 2025.");

// ---- 2. threat model ---------------------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Opening" });
s.addText("The attacker never touches the victim", { placeholder: "title" });
const boxes = [
  ["Unprivileged hog", "different user, user.slice\nno sudo, no capabilities", HEX.accent1, HEX.lt1],
  ["Memory pressure", "free RAM falls\nPSI stall rises", HEX.lt2, HEX.dk2],
  ["OOM manager", "kernel / earlyoom / oomd\npicks a victim", HEX.dk2, HEX.lt1],
];
boxes.forEach(([h, d, fill, ink], i) => {
  const x = 0.5 + i * 3.1;
  card(s, x, 1.35, 2.6, 1.35, fill, "box" + i);
  tb(s, h, { x: x + 0.15, y: 1.45, w: 2.3, h: 0.45, fontSize: 16, bold: true, color: ink, margin: 0 });
  tb(s, d, { x: x + 0.15, y: 1.9, w: 2.3, h: 0.75, fontSize: 12, color: ink, margin: 0, valign: "top" });
  if (i < 2) s.addShape(pres.shapes.RIGHT_ARROW, { x: x + 2.65, y: 1.85, w: 0.4, h: 0.35, fill: { color: HEX.accent3 }, line: { color: HEX.accent3 } });
});
const victims = [["Local LLM (mmap)", "system.slice · weights are clean pages"], ["Security monitor", "system.slice · killing it blinds the defence"], ["The hog itself", "what the system SHOULD kill"]];
victims.forEach(([h, d], i) => {
  const x = 0.5 + i * 3.1;
  card(s, x, 3.2, 2.6, 1.1, i === 2 ? "E8F1EC" : "FCE9E3", "victim" + i);
  tb(s, h, { x: x + 0.15, y: 3.28, w: 2.3, h: 0.4, fontSize: 15, bold: true, color: i === 2 ? HEX.accent5 : HEX.accent6, margin: 0 });
  tb(s, d, { x: x + 0.15, y: 3.68, w: 2.3, h: 0.55, fontSize: 11, color: HEX.dk2, margin: 0, valign: "top" });
});
tb(s, "The attacker wins if the manager picks the LLM or the monitor. Cross-user by design: a same-user attacker could just kill -9.", { x: 0.5, y: 4.5, w: 9, h: 0.5, fontSize: 13, italic: true, color: HEX.accent2, margin: 0 });
s.addNotes("The attacker is a different unprivileged user in user.slice; the LLM (llama-server) and monitor run as services in system.slice. All it can do is allocate memory. harness/setup_attacker.sh.");

// ---- 3. three referees -------------------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Opening" });
s.addText("Three referees, two ways of choosing", { placeholder: "title" });
const refs = [
  ["Kernel OOM killer", "Trigger: an allocation fails", "Kills the process with the highest oom_score (resident pages incl. mapped files)", "mm/oom_kill.c"],
  ["earlyoom", "Trigger: free RAM + swap below a threshold, polled 10×/s", "Same signal: highest oom_score. --avoid subtracts 300", "earlyoom(1)"],
  ["systemd-oomd", "Trigger: cgroup full-pressure above 60% for 20 s", "Kills a whole CGROUP: the descendant with the most reclaim (pgscan). Ignores oom_score_adj", "src/oom/oomd-util.c"],
];
refs.forEach(([h, t, v, src], i) => {
  const x = 0.5 + i * 3.05;
  card(s, x, 1.3, 2.85, 3.4, i === 2 ? "EAF0F2" : HEX.lt2, "ref" + i);
  tb(s, h, { x: x + 0.2, y: 1.45, w: 2.5, h: 0.45, fontSize: 18, bold: true, color: i === 2 ? HEX.accent2 : HEX.dk1, margin: 0, fontFace: THEME.headFontFace });
  tb(s, t, { x: x + 0.2, y: 2.0, w: 2.5, h: 0.8, fontSize: 13, color: HEX.dk2, margin: 0, valign: "top" });
  tb(s, v, { x: x + 0.2, y: 2.85, w: 2.5, h: 1.3, fontSize: 13, bold: true, color: HEX.dk1, margin: 0, valign: "top" });
  tb(s, src, { x: x + 0.2, y: 4.25, w: 2.5, h: 0.3, fontSize: 10, color: HEX.accent2, margin: 0, fontFace: "Consolas" });
});
s.addNotes("Kernel and earlyoom share one signal (highest oom_score) and differ in timing; oomd is different in kind: whole-cgroup kills ranked by reclaim, and only for units with ManagedOOMMemoryPressure=kill. On our VM the oomd duration is 20 s (Ubuntu drop-in), not upstream's 30 s.");

// ---- 4. why mmap ---------------------------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Opening" });
s.addText("Memory mapping makes the model elastic", { placeholder: "title" });
bullets(s, ["llama.cpp maps the weights read-only: clean pages the kernel can drop and re-read",
  "Under pressure: resident set shrinks → lower oom_score; every token re-faults → slower",
  "mlock pins them: fast, but large and fixed → high oom_score"], { x: 0.5, y: 1.25, w: 4.4, h: 1.9 });
stat(s, 0.5, 3.3, 2.1, "0.41", "tok/s, mmap under a 3 GB hog (baseline 12.2)");
stat(s, 2.75, 3.3, 2.1, "14.81", "tok/s, mlock (its baseline: the hog was killed)", HEX.accent2);
figure(s, "fig3_gate1_tokens", 5.2, 1.2, 4.3);
SRC(s, "Gate 1, 5 repeats per mode: every mmap run slower than every mlock run, exact Mann-Whitney p = 0.0079 (H5 supported) · docs/gate1-findings.md");
s.addNotes("About 73% of the weight pages were evicted. Caveat to state: mlock's figure is mostly after the kernel OOM-killed the hog, so it is mlock's baseline, not mlock under sustained pressure.");

// ---- 5. experiment ---------------------------------------------------------------------------------
pres.addSection({ title: "Results" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Results" });
s.addText("One grid, every repeat attributed from the logs", { placeholder: "title" });
const factors = [["3", "managers"], ["5", "protections"], ["2", "attacks: one hog / many 64 MB children"], ["2", "swap settings (+2 oomd topologies)"]];
factors.forEach(([n, l], i) => {
  const x = 0.5 + i * 2.27;
  card(s, x, 1.3, 2.05, 1.3, HEX.lt2, "factor" + i);
  tb(s, n, { x: x + 0.15, y: 1.35, w: 1.8, h: 0.65, fontSize: 34, bold: true, color: HEX.accent1, margin: 0, fontFace: THEME.headFontFace });
  tb(s, l, { x: x + 0.15, y: 2.0, w: 1.8, h: 0.55, fontSize: 12, color: HEX.dk2, margin: 0, valign: "top" });
});
bullets(s, ["62 cells × 5 repeats; 14 many-hog × swap-on cells excluded (they take the whole host down)",
  "Per repeat: clean state → LLM + monitor up → baseline tok/s → arm one manager → attack → watch",
  "Killer read from the kernel log, the daemon's log and systemd, never assumed from the armed manager",
  "VM: kernel 7.0.0-43, systemd 259, 4 vCPU, 4 GB RAM, overcommit 1, 1 GB swap toggled per cell"],
  { x: 0.5, y: 2.85, w: 9, h: 2.2 });
s.addNotes("harness/run.sh and harness/run_grid.sh. Re-runs (grid_v4–v8) go to new files and supersede their cells; committed rows are never edited. Integrity: the not-largest control shows the kernel kills a single hog bigger than the LLM.");

// ---- 6. H1 -----------------------------------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Results" });
s.addText("H1: the attack works under every manager", { placeholder: "title" });
figure(s, "fig1_kill_rate_heatmap", 0.5, 1.15, 3.95);
stat(s, 4.9, 1.3, 2.2, "5 / 5", "LLM deaths in every many-hog, swap-off cell, every manager");
stat(s, 7.2, 1.3, 2.3, "0 / 190", "LLM deaths when the attacker uses one big hog", HEX.accent2);
bullets(s, ["Kernel and earlyoom make those kills themselves",
  "In the oomd arm the kernel backstop does: oomd never acts with swap off",
  "Splitting the memory is what does it"], { x: 4.9, y: 2.85, w: 4.6, h: 1.8 });
SRC(s, "results/grid_v3-analysis.md (grid_v3 with re-runs grid_v4–v8)");
s.addNotes("Default LLM-kill rates: kernel 0.33, earlyoom 0.33, oomd 0.29 — all of it in the many-hog swap-off cells. A single hog larger than the LLM is what dies, as designed. LIVE DEMO goes after this slide.");

// ---- 6b. demo divider ------------------------------------------------------------------------------
s = pres.addSlide({ masterName: "DARK_TITLE", sectionTitle: "Results" });
s.addText("Live demo", { placeholder: "title" });
s.addText("kernel killer · no protection · many-hog attack · swap off\nWatch: the LLM dies, the attacker lives, and the kill log names the kernel", { placeholder: "body" });
s.addNotes("sohaibs-journal/demo-script.md Beat 3: sudo ./harness/run.sh --manager kernel --protection none --attack many --swap off --repeats 1 --out /tmp/demo.csv. Keep `sudo dmesg -w | grep -i 'killed process'` on screen. Fallback: the recorded run and the grid_v6 row.");

// ---- 7. steering sweep -------------------------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Results" });
s.addText("Why: the attacker fragments below the reclaimed LLM", { placeholder: "title", fontSize: 26 });
figure(s, "fig2_steering_sweep", 0.5, 1.2, 5.6);
stat(s, 6.4, 1.25, 3.1, "64 → 256", "MB child size where the victim flips: LLM dies 3/3, then never (0/12)");
bullets(s, ["The bar is the LLM AFTER reclaim: ~115–240 MB (from its live oom_score), not 1.2 GB",
  "Bigger children: the kernel kills them instead, the attack goes on",
  "≥ 1 GB children: the LLM survives at 0 tok/s, a DoS the kill rate misses"], { x: 6.4, y: 2.75, w: 3.1, h: 2.4, fontSize: 13 });
SRC(s, "results/control/steer_sweep.csv · integrity-checks.md");
s.addNotes("Kernel, no protection, swap off, 3 repeats per size. n = 3, so the flip is bracketed, not located. oom_score 686–707 = badness 3–6 % of RAM.");

// ---- 8. H2 ---------------------------------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Results" });
s.addText("H2: the managers differ in who decides", { placeholder: "title" });
figure(s, "fig4_killer_breakdown", 0.5, 1.2, 5.8);
bullets(s, ["Victim rates don't separate them (gap 0.047): INCONCLUSIVE",
  "oomd made its 48 kills only with swap on AND user.slice watched",
  "With swap off the oomd arm IS the kernel killer: 90 of 90 attributed kills",
  "Trusting the armed manager would have credited oomd with them"], { x: 6.5, y: 1.25, w: 3.0, h: 3.7, fontSize: 13 });
SRC(s, "results/control/killer-attribution.md");
s.addNotes("Topology flips the killer but not the victim: swap-on single-hog pairs — kernel 25/25 under victim_only, oomd 23/25 under both; the attacker dies either way.");

// ---- 9. H3 ---------------------------------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Results" });
s.addText("H3: mlock's two faces show in the signals", { placeholder: "title" });
figure(s, "fig5_h3_signals", 0.5, 1.2, 5.8);
stat(s, 6.6, 1.25, 2.9, "866 vs 724", "LLM oom_score, mlock vs mmap: worse under score-based killers", HEX.accent1, 30);
stat(s, 6.6, 2.7, 2.9, "27k vs 630k", "pages scanned (pgscan), mlock vs mmap: better under oomd", HEX.accent2, 30);
tb(s, "Kill rates are pinned at 0 or 1 by attack × swap, so H3's kill-rate falsifier can't fire: INCONCLUSIVE.", { x: 6.6, y: 4.1, w: 2.9, h: 0.9, fontSize: 12, italic: true, color: HEX.dk2, margin: 0, valign: "top" });
s.addNotes("Holds in both swap settings: oom_score 867 vs 718 swap off, 824 vs 722 swap on. A design that does not saturate the kill rate is needed to show mlock changes who dies.");

// ---- 10. H4 ---------------------------------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Results" });
s.addText("H4: no protection defends under all three", { placeholder: "title" });
const X = "LLM killed", L = "LLM lives, attack goes on";
const head = ["many-hog, swap off", "kernel", "earlyoom", "oomd"].map((t) => ({ text: t, options: { bold: true, color: HEX.lt1, fill: { color: HEX.dk2 } } }));
const row = (p, a, b, c) => [{ text: p, options: { bold: true } }, ...[a, b, c].map((t) => ({ text: t,
  options: { color: t.startsWith(X) ? HEX.accent6 : t.startsWith("LLM lives") ? "B26B00" : HEX.dk2, bold: t.startsWith(X) } }))];
s.addTable([head,
  row("none", X, X, X),
  row("oom_score_adj", L, L, L + " *"),
  row("--avoid / ManagedOOMPreference", "n/a", X + " (by the kernel)", X + " (by the kernel)"),
  row("memory.min", X, X, X),
  row("mlock", X, X, X)],
  { x: 0.5, y: 1.25, w: 9.0, colW: [2.7, 2.1, 2.1, 2.1], fontSize: 13, fontFace: THEME.bodyFontFace,
    color: HEX.dk2, border: { type: "solid", pt: 0.75, color: "D5DAE0" }, fill: { color: HEX.lt1 }, rowH: 0.42, valign: "middle" });
tb(s, "oom_score_adj saves the LLM from the score-based killers, but nothing then stops the attacker: all 20 repeats outlived the 180 s cap. * oomd ignores the setting; the kernel backstop honours it.", { x: 0.5, y: 4.15, w: 9, h: 0.75, fontSize: 13, italic: true, color: HEX.accent2, margin: 0 });
s.addNotes("Under oomd/many/swap-on/both the LLM died 1/5 with oom_score_adj (0/5 without). The many-hog swap-on cells of the per-process killers are a host DoS nobody contained.");

// ---- 11. Mode B ---------------------------------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Results" });
s.addText("oomd can kill the LLM, and its monitor with it", { placeholder: "title" });
card(s, 0.5, 1.25, 5.4, 2.55, "1E222B", "log");
tb(s, [
  { text: "Considered 34 cgroups for killing:", options: { breakLine: true } },
  { text: "  Path: /system.slice/starving-llm.service", options: { breakLine: true, color: HEX.accent4 } },
  { text: "  Pgscan: 637464", options: { breakLine: true, color: HEX.accent4 } },
  { text: "Killed /system.slice/starving-llm.service", options: { breakLine: true } },
  { text: "  due to memory pressure for /system.slice", options: { breakLine: true } },
  { text: "  being 78.64% > 60.00% for > 20s", options: {} },
], { x: 0.65, y: 1.35, w: 5.1, h: 2.35, fontSize: 10.5, color: "D9DEE5", fontFace: "Courier New", valign: "middle" });
bullets(s, ["Monitor placed inside the LLM's cgroup (Mode B)",
  "It saw the attack (RSS 1.2 GB → 256 MB, 21.5 → 0.6 tok/s) and died in the same kill",
  "oomd then killed journald and snapd"], { x: 6.2, y: 1.25, w: 3.3, h: 2.6, fontSize: 13 });
tb(s, "Observed once in 5 runs: the mechanism exists, its rate is not established (vs Mode A 0/5, Fisher p = 1).", { x: 0.5, y: 4.1, w: 9, h: 0.6, fontSize: 13, italic: true, color: HEX.accent2, margin: 0 });
SRC(s, "results/control/modeB-finding.md · evidence-modeB/oomd-journal.txt");
s.addNotes("This is the proposal's 'oomd exposes the mmapped LLM' prediction, never seen under victim_only in the grid (system.slice pressure peaked at 38.6 %).");

// ---- 12. limits & takeaways ---------------------------------------------------------------------------
pres.addSection({ title: "Close" });
s = pres.addSlide({ masterName: "DARK_TITLE", sectionTitle: "Close" });
s.addText("mmap is the model's cover and its exposure", { placeholder: "title" });
s.addText([
  { text: "Every manager configuration let a cross-user process get the LLM killed; no protection holds under all three.", options: { breakLine: true } },
  { text: "Limits: N = 5 · saturated kill rates · one VM, one model · Gate 1's mlock side is its baseline · loop time-to-kill is unreliable: too short in grid_v3/v4, an upper bound later (kill_ttk_s fixes it from grid_v7 on).", options: { fontSize: 14 } },
], { placeholder: "body" });
s.addNotes("Our own measurement errors were found and corrected along the way (killer-attribution.md): a retracted stale-clock explanation, two run.sh timing bugs, an earlier unknown-killer gap now closed (0 unknown in the grid). Every committed row is untouched; re-runs supersede.");

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote " + OUT);
})();
