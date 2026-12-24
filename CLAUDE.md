# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Source of Luis Pedro Coelho's CV (published at https://luispedro.org/vita.pdf). The document is `vita.tex` (XeLaTeX); Python scripts generate some of the pieces it includes. There is no test suite: check a change by rebuilding the PDF and looking at the pages it affects.

## Commands

Everything is installed and run through [pixi](https://pixi.sh) (`pixi.toml`):

```bash
pixi run pdf                      # citations figure + vita.pdf
pixi run two-pages                # the same, then vita-2pages.pdf
pixi run citations                # citations-h-index.pdf/.svg only (needed by vita.tex, not tracked)

pixi run talks                    # talks-summary.tex + talks-by-year.pdf/.svg
pixi run software                 # software-table.tex from the stored counts
pixi run software --refresh       # fetch download counts first (PyPI needs PEPY_API_KEY in the environment)

pixi run paper DOI                # print a publication \item to paste into vita.tex
pixi run paper --regen --cache DIR   # rewrite all publication entries in vita.tex in place
```

- `pixi run pdf` does not run `talks` or `software`: run those yourself after changing their sources, and commit the output.
- The talks task passes `--style figure`; the script's own default is `table`, which replaces the layout.
- The PDF is built with `tectonic` (a XeTeX engine), which downloads LaTeX packages on first use. It panics on the `/I`, `/B` style suffixes in `\font` names: write "Linux Libertine O Italic" instead. Plain `xelatex vita.tex` (twice) also works if the fonts are installed.
- Fonts: Linux Libertine O, Gentium Book Basic and TeX Gyre Heros must be installed on the system (TeX Live's copies in `/usr/share` are found too), or their files placed in `fonts/` (gitignored there); Qlassik is tracked in `fonts/`. `fonts/fonts.conf` (set through `FONTCONFIG_FILE`) makes both places visible to the build.

## Generated files and their sources

Edit the source and rerun the script, never the output.

| Output | Source | Script |
| --- | --- | --- |
| `talks-summary.tex`, `talks-by-year.{pdf,svg}` (tracked) | `talks.yaml` | `make-talks-summary.py` |
| `software-table.tex` (tracked) | `software.yaml`, `software-counts.csv` | `make-software-table.py` |
| `citations-h-index.{pdf,svg}` (ignored) | `citations.csv`, `h-index.csv` | `citations.py` |
| `\item … \showdoi{…}` entries in `vita.tex` | Crossref, `paper-overrides.yaml` | `add-paper-stub.py` |

- **`talks.yaml` is private** and deliberately gitignored; only the aggregates in `talks-summary.tex` are public. Do not commit it. The individual talks listed in `vita.tex` ("Selected recent/earlier talks") are maintained by hand, separately.
- The SVGs are the web versions of the figures, for luispedro.org. Figure output is kept reproducible (no dates in the metadata, fixed SVG hash salt), so an unchanged input should give no diff.
- Google Scholar citations in `software-counts.csv` are entered by hand (Scholar blocks automated fetches), as are `citations.csv` and `h-index.csv`. In `citations.csv`, only the last row may cover a partial year (`Months` < 12).

## Publication entries

- Fix a wrong title, author list, year, etc. in `paper-overrides.yaml` (fields are documented at its top), not in `vita.tex`, where the next `--regen` would overwrite it.
- The exception is the co-first/co-senior markers (`\costar`, `\cosenior`): these live only in `vita.tex`, and `--regen` carries them over by matching author names. Add them by hand to a new entry.
- Papers with a consortium need their byline in the overrides, since Crossref mixes consortium members into the author list.
- `--regen` reports changed authors, unplaced markers and missing metadata on stderr; read that and the diff.
- *Highlighted publications* entries are `\cvitem`s, written by hand and untouched by `--regen`.

## Layout constraints

- Pages 1–2 are a self-contained summary (`vita-2pages.pdf`) and must stay two pages; *Publications* starts on page 3 after a `\pagebreak`. Page 2 is full, so after changing anything before *Publications* (including the size of the citations figure, `FIG_SIZE` in `citations.py`), check that "Language skills" still ends page 2.
- `\section`, `\subsection` and `\subsubsection` are redefined in the preamble and emit the PDF bookmarks themselves.
- The date shown on the CV is `\UpdatedDate`, at the top of `vita.tex`; it is set by hand.

## Commit messages

Subjects usually start with `ENH` (new content or features) or `MIN` (minor changes).
