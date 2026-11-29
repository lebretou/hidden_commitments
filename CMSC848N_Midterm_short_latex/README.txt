CMSC848N midterm report (short version), self-contained LaTeX project.

Compile: pdflatex main && bibtex main && pdflatex main && pdflatex main
(or upload the zip to Overleaf; main.tex is the main document).

Files:
  main.tex                      the report (edit freely)
  neurips_2026.sty              course template style
  references_v2.bib             bibliography
  figures/methods_diagram.tex   Figure 3, drawn in TikZ (edit the text in the boxes directly)
  figures/worked_example.tex    Figure 2, plain LaTeX text (edit directly)
  figures/*.pdf                 Figures 1 and 4, generated images
  tables/short_main.tex         Table 2, generated

Generated files (figures/*.pdf, tables/short_main.tex) come from scripts in the
hidden_commitments repository (hc2/figures.py, report/figures/make_pilot_figures_short.py).
Edits made here by hand are overwritten if those scripts are rerun and the files copied back.
The numbers in Table 2 and Figure 4 come from results_v2/scores/*.json.
