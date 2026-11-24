# Building the report and slides

`docs/Starving-the-Machine-report.docx` and `docs/Starving-the-Machine-slides.pptx` are generated
from the repo, so a change to `docs/report-draft.md` or the figures can be carried over:

```
npm install docx pptxgenjs          # in any scratch folder; then point NODE_PATH at its node_modules
python3 docs/make_figures.py        # figures first (they are embedded)
node docs/doc-builders/md2docx.js . docs/Starving-the-Machine-report.docx
node docs/doc-builders/deck.js    . docs/Starving-the-Machine-slides.pptx
```

`md2docx.js` converts `docs/report-draft.md` (headings, paragraphs, bullets, tables, `[FIGURE: …]`
markers → the PNGs in `docs/figures/`, the Mode B oomd log excerpt) into an A4 Word file.
`deck.js` is the 13-slide talk from `docs/slides-outline.md`; its numbers are written in the script,
so update them there if the analysis changes. Both outputs were checked by opening them in Word and
PowerPoint and rendering every page.
