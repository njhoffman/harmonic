# Harmonic wiki

Harmonic turns a recording into time-aligned features and plays them back as visuals. It also
separates recordings into instrument stems so that scenes can react to the voice, the drums or
the bass on their own. This wiki explains the project, the science behind stem separation, and
how the project measures whether a separated stem can be trusted.

The same pages are readable on GitHub under `docs/wiki/` and inside the web interface
(`just web`, then the Wiki tab).

## Pages

| Page | What it covers |
| --- | --- |
| [Project basics](basics.md) | The pipeline from recording to player, bundles, the SAM worker, commands and data layout |
| [How stem separation works](separation-science.md) | Mixtures, spectrograms, masks, generative and prompted separation, presence detection |
| [What makes a target accurate](accuracy.md) | The measures Harmonic uses: stem gain, leakage, fill-in, presence accuracy, consistency, listening |
| [What makes it hard](difficulties.md) | Overlapping spectra, absent targets, prompt meaning, context and seams, quiet passages, labels |
| [Measures that increase accuracy](improving-accuracy.md) | Prompts, the presence gate, thresholds, context and chunking, stitching, listening checks |
| [Using the explorer](explorer-guide.md) | Running the web interface and reading its views |
| [Glossary](glossary.md) | Every term used in the explorer and the evidence notes |

## Where the evidence lives

Measurements quoted in these pages come from runs recorded in `CHANGELOG.md`, `TODO.md` and
`workers/sam_audio/README.md`. The raw results stay under `data/` (ignored by Git) and are
never modified in place. The explorer reads them through `web/sources.json`.
