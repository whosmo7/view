---
name: View
description: A matchday companion that reads like the fan's own knitted scarf.
colors:
  navy: "#0f1a3a"
  navy-deep: "#0a1230"
  navy-2: "#172552"
  cream: "#f4efe2"
  patch-cream: "#fffaf0"
  red: "#d8262f"
  gold: "#f5b700"
  soft: "#b9c2dc"
  soft-ink: "#4a5578"
  good-on-navy: "#7be0a6"
  bad-on-navy: "#ff9a92"
typography:
  display:
    fontFamily: "Stitch lettering (SVG, 5x7 knit-V cells, built in code)"
    fontSize: "score 7px cell · headings 5–6px cell · loader 8px cell"
  title:
    fontFamily: "ui-sans-serif, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "20px"
    fontWeight: 800
    lineHeight: 1.3
  body:
    fontFamily: "ui-sans-serif, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "ui-sans-serif, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "13px"
    fontWeight: 800
    letterSpacing: "0.06em"
rounded:
  patch: "14px"
  tile: "12px"
  pill: "999px"
spacing:
  stitch: "6px"
  gutter: "16px"
  patch-pad: "16px"
components:
  button-primary:
    backgroundColor: "{colors.navy}"
    textColor: "{colors.cream}"
    rounded: "{rounded.pill}"
    padding: "10px 16px"
  button-primary-hover:
    backgroundColor: "{colors.red}"
  button-kickoff:
    backgroundColor: "{colors.gold}"
    textColor: "{colors.navy}"
    rounded: "{rounded.pill}"
    padding: "14px 34px"
  button-mic:
    backgroundColor: "{colors.red}"
    textColor: "{colors.cream}"
    size: "58px"
  chip:
    textColor: "{colors.navy}"
    rounded: "{rounded.pill}"
    padding: "7px 13px"
  patch:
    backgroundColor: "{colors.patch-cream}"
    rounded: "{rounded.patch}"
    padding: "{spacing.patch-pad}"
  patch-navy:
    backgroundColor: "{colors.navy}"
    textColor: "{colors.cream}"
    rounded: "{rounded.patch}"
    padding: "{spacing.patch-pad}"
---

# Design System: View

## Overview

**Creative North Star: "The Terrace Scarf"**

The phone is the fan's scarf: one long knitted strip in club colours with the match stitched into it. The display voice is stitched (every score digit and heading is built from knit-V cells). Surfaces are fabric: a navy jacquard ground, a cream knit body, and sewn patches. Information arrives the way a mate on the terrace would say it: one bold sentence first, detail after, never the machinery.

It is an Operate surface. Scanability and the three jobs (Ask, Predict, Commentary) come before expression. The brand lives in the material and the lettering, not in decoration. It rejects the default sports-app card grid and the pitch-dots dashboard.

**Key Characteristics:**
- A single 480px scarf column. On desktop it hangs on a dark radial ground with fringe at both ends.
- Stitch-built display lettering. The platform sans is used for everything readable.
- Navy and cream fabric, with red/gold accents used as stripes and signals.
- Sewn patches with a dashed inner stitch hold every answer and card.

## Colors

The palette is club colours on wool: navy and cream carry 90% of the surface, while red and gold are signals.

- **Navy** `#0f1a3a`: the scarf ground, header, tab bar, primary buttons and answer patches.
- **Cream** `#f4efe2`: the knitted body behind the panes, and text on navy.
- **Red** `#d8262f`: the mic, points, the tab-bar top stitch, the primary-button hover and stripe bars.
- **Gold** `#f5b700`: the clock, Kick off, the loader trail, goal rows, your league row, links on navy and toasts.
- **Soft / Soft-ink**: secondary text on navy and on cream respectively.
- **Good / bad on navy**: only for the direction of a future (a probability going the fan's way or against it).

Knit textures are 5–6% opacity V-stitch SVG patterns (white on navy, navy on cream). They are never louder than that.

## Typography

There are two voices:
- **Stitch lettering**: a 5x7 glyph grid, with each lit cell drawn as a solid knit chevron in one SVG path. Use it for the score, the pane headings and the loader word. It is display only, never for sentences.
- **Platform sans**: used for all reading. The ramp is 20 / 16 / 13, with an answer lead or card question at 20/800, body at 16, and labels and meta at 13 (labels uppercase at 800 with 0.06em tracking). Keep numbers tabular wherever they tick.

## Layout

- Column: max 480px, centred, at full height. The main pane has 16px gutters and 110px of bottom padding to clear the fixed tab bar.
- Header: three columns (HOME / score + clock / AWAY + half), replay controls under it, then a 30px cream/red/gold/red/cream stripe band.
- One pane at a time, switched by a fixed 3-tab bar (Ask, Predict, Commentary). The bar's top edge is a 6px red stitch.
- The fringe at the scarf ends appears top-only on phones and at both ends at 700px and above.

## Elevation & Depth

Depth is mostly tonal (navy vs cream vs patch-cream). Shadows are neutral black at low alpha and serve only to lift the patches and the mic off the fabric. Never use coloured glows.

## Shapes

- Pills (999px) for anything you tap to choose: chips, options, controls and the Kick off button.
- 14px patches with a dashed inner stitch at 5px inset (cream patches use navy 22%; navy patches use cream 28%).
- 12px tiles for tactic buttons and goal rows.
- Use circles only for the mic, the voice toggle and the loader ring.

## Components

- **Loader**: a dashed stitch ring that gold fills behind an authored football as it rolls one full circle (1.9s). Then VIEW knits in, the status shows "Home v Away · clock", and Kick off appears. It exits with a circular clip reveal.
- **Answer patch** (navy): a bold lead sentence (20px), then a body clamped to three lines behind a "More" link. Futures appear as before → after percentages, coloured by direction. A 13px footnote carries the clock, the machinery in one phrase, and the trace link.
- **Prediction patch** (cream): the question, red points, navy option pills and a fan-language rule ("Settled by…").
- **Feed rows**: the minute in a fixed 54px column. Goal rows are a gold band; insight rows are italic soft-ink; cards and subs carry a small coloured marker.
- **Toast**: a gold pill above the tab bar, for locks and outcomes.

## Do's and Don'ts

- Do lead every answer with one plain sentence a fan would say out loud.
- Do keep the tech as a footnote phrase ("100,000 simulated futures on Modal GPUs"), never as UI.
- Do describe fatigue as a workload estimate, never as an injury.
- Don't use stitch lettering for anything longer than a word or score.
- Don't add a pitch map, player dots or dashboard charts.
- Don't use coloured glow shadows or extra accent hues beyond red and gold.
