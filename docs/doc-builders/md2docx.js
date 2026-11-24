// md2docx.js — docs/report-draft.md -> a formatted .docx (A4, Arial, figures embedded).
// usage: node md2docx.js <repo-root> <out.docx>
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType, Table, TableRow, TableCell,
  WidthType, ShadingType, BorderStyle, ImageRun, Footer, PageNumber, LevelFormat, PageBreak,
} = require("docx");

const ROOT = process.argv[2];
const OUT = process.argv[3];
const md = fs.readFileSync(path.join(ROOT, "docs", "report-draft.md"), "utf8").split(/\r?\n/);

const FONT = "Arial", MONO = "Consolas";
const CONTENT_W = 9026; // A4 width 11906 - 2 x 1440 margins (DXA)
const CAPTIONS = {
  fig1_kill_rate_heatmap: "LLM killed / runs in every measured cell (rows: manager / protection / oomd topology; columns: attack × swap). “excl.” = excluded as an unmeasurable host DoS.",
  fig2_steering_sweep: "Steering sweep (kernel killer, no protection, swap off, 3 repeats per size): LLM deaths and the LLM's tokens/sec while alive, by attacker child size.",
  fig4_killer_breakdown: "Who made each kill, per manager arm (from the kernel, daemon and systemd logs, never assumed from the armed manager).",
  fig5_h3_signals: "The two signals H3 rests on, measured live during the attack: the LLM's oom_score and its cgroup's pgscan, none vs mlock, by swap setting.",
  fig3_gate1_tokens: "Gate 1: tokens/sec per repeat under a fixed 3000 MB hog (5 per mode); dashed lines are each mode's no-pressure baseline.",
  fig6_oomd_candidate_log: "systemd-oomd's own log in Mode B (many-hog repeat 1): the LLM's cgroup ranked first by pgscan and killed (results/control/evidence-modeB/oomd-journal.txt).",
};
let figNo = 0, tableNo = 0;

// ---- inline: **bold**, *italic*, `code` -----------------------------------------------------
function runs(text, base = {}) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), font: FONT, ...base }));
    const t = m[0];
    if (t.startsWith("**")) out.push(...runs(t.slice(2, -2), { ...base, bold: true }));
    else if (t.startsWith("`")) out.push(new TextRun({ text: t.slice(1, -1), font: MONO, size: 19, ...base }));
    else out.push(...runs(t.slice(1, -1), { ...base, italics: true }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), font: FONT, ...base }));
  return out;
}

const para = (text, opts = {}) => new Paragraph({ children: runs(text), spacing: { after: 120, line: 276 }, ...opts });

function pngSize(file) {
  const b = fs.readFileSync(file);
  return { w: b.readUInt32BE(16), h: b.readUInt32BE(20), data: b };
}

function figure(name) {
  figNo += 1;
  const caption = CAPTIONS[name] || name;
  const blocks = [];
  if (name === "fig6_oomd_candidate_log") {
    const log = fs.readFileSync(path.join(ROOT, "results/control/evidence-modeB/oomd-journal.txt"), "utf8")
      .split(/\r?\n/).slice(27, 37).map((l) => l.replace(/^\S+ starving-vm systemd-oomd\[\d+\]: /, ""));
    for (const l of log) {
      blocks.push(new Paragraph({
        children: [new TextRun({ text: l.replace(/\s+/g, (s) => (s.length > 1 ? "    " : " ")), font: MONO, size: 16 })],
        shading: { type: ShadingType.CLEAR, fill: "F2F2F2", color: "auto" }, spacing: { after: 0 },
      }));
    }
  } else {
    const file = path.join(ROOT, "docs", "figures", name + ".png");
    const { w, h, data } = pngSize(file);
    const width = 600, height = Math.round((h / w) * width);
    blocks.push(new Paragraph({
      alignment: AlignmentType.CENTER, spacing: { before: 120, after: 60 }, keepNext: true,
      children: [new ImageRun({ type: "png", data, transformation: { width, height },
        altText: { title: name, description: caption, name } })],
    }));
  }
  blocks.push(new Paragraph({
    spacing: { before: 60, after: 200 },
    children: [new TextRun({ text: `Figure ${figNo}. `, bold: true, font: FONT, size: 18 }),
               ...runs(caption, { size: 18 })],
  }));
  return blocks;
}

function table(rows) {
  tableNo += 1;
  const cells = rows.map((r) => r.replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
  const header = cells[0], body = cells.slice(2);
  const ncol = header.length;
  // column widths proportional to the longest text in each column (bounded), summing to CONTENT_W
  const lens = header.map((_, i) => Math.min(60, Math.max(6, ...cells.filter((_, k) => k !== 1).map((r) => (r[i] || "").length))));
  const tot = lens.reduce((a, b) => a + b, 0);
  const widths = lens.map((l) => Math.floor((l / tot) * CONTENT_W));
  widths[ncol - 1] += CONTENT_W - widths.reduce((a, b) => a + b, 0);
  const border = { style: BorderStyle.SINGLE, size: 4, color: "BFBFBF" };
  const borders = { top: border, bottom: border, left: border, right: border };
  const mk = (r, isHead) => new TableRow({
    tableHeader: isHead,
    children: r.map((c, i) => new TableCell({
      width: { size: widths[i], type: WidthType.DXA }, borders,
      shading: isHead ? { type: ShadingType.CLEAR, fill: "E7EEF7", color: "auto" } : undefined,
      margins: { top: 60, bottom: 60, left: 100, right: 100 },
      children: [new Paragraph({ children: runs(c, { size: 18, bold: isHead || undefined }) })],
    })),
  });
  return new Table({ width: { size: CONTENT_W, type: WidthType.DXA }, columnWidths: widths,
                     rows: [mk(header, true), ...body.map((r) => mk(r, false))] });
}

// ---- block parse ------------------------------------------------------------------------------
const children = [];
let title = "";
let i = 0;
while (i < md.length) {
  const line = md[i];
  if (!line.trim()) { i++; continue; }
  if (line.startsWith("# ")) { title = line.slice(2); i++; continue; }
  // The Markdown draft's editorial note (about [FIGURE] markers) has no place in the document.
  if (line.startsWith("*2026-")) { while (i < md.length && md[i].trim()) i++; continue; }
  if (line.startsWith("## ")) {
    children.push(new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text: line.slice(3), font: FONT })] }));
    i++; continue;
  }
  if (line.startsWith("### ")) {
    children.push(new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun({ text: line.slice(4), font: FONT })] }));
    i++; continue;
  }
  const fig = line.match(/^\[FIGURE: ([A-Za-z0-9_]+)/);
  if (fig) { children.push(...figure(fig[1])); i++; continue; }
  if (line.startsWith("|")) {
    const rows = [];
    while (i < md.length && md[i].startsWith("|")) rows.push(md[i++]);
    children.push(table(rows));
    children.push(new Paragraph({ children: [], spacing: { after: 120 } }));
    continue;
  }
  if (line.startsWith("- ")) {
    while (i < md.length && md[i].startsWith("- ")) {
      let item = md[i++].slice(2);
      while (i < md.length && /^ {2}\S/.test(md[i])) item += " " + md[i++].trim();
      children.push(new Paragraph({ numbering: { reference: "bullets", level: 0 }, children: runs(item), spacing: { after: 80, line: 276 } }));
    }
    continue;
  }
  let text = line;
  i++;
  while (i < md.length && md[i].trim() && !/^(#|\||- |\[FIGURE)/.test(md[i])) text += " " + md[i++].trim();
  children.push(para(text));
}

// ---- title page -------------------------------------------------------------------------------
const titleBlock = [
  new Paragraph({ spacing: { before: 2400, after: 240 }, alignment: AlignmentType.CENTER,
    children: [new TextRun({ text: "Starving the Machine", font: FONT, size: 52, bold: true })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 600 },
    children: [new TextRun({ text: title.replace(/^Starving the Machine:\s*/, ""), font: FONT, size: 30 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: "Applied OS, Cyber Defense and AI Agents — final research project", font: FONT, size: 24 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: "Group of two · November 2026", font: FONT, size: 24 })] }),
  new Paragraph({ children: [new PageBreak()] }),
];

const doc = new Document({
  creator: "Starving the Machine", title: "Starving the Machine",
  styles: {
    default: { document: { run: { font: FONT, size: 21 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 30, bold: true, color: "1F3864" },
        paragraph: { spacing: { before: 360, after: 160 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 24, bold: true, color: "2E5395" },
        paragraph: { spacing: { before: 240, after: 120 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: { config: [{ reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•",
    alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] }] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
      children: [new TextRun({ children: [PageNumber.CURRENT], font: FONT, size: 18 })] })] }) },
    children: [...titleBlock, ...children],
  }],
});

Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(OUT, buf); console.log(`wrote ${OUT}: ${figNo} figures, ${tableNo} tables`); });
