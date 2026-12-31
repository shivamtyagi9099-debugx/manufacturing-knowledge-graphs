# Dents and dings on body panels

*Technical note for the CastKG project, compiled from the cited sources. It covers the body panel line PL-01 (simulated plant).*

## What it is
A dent is a local hollow pressed into a body panel. It is one of the three panel defect classes in the PanelCheck catalog [SRC-PANELCHECK]. Small dents made in the press are called dings. A large share of the deformations found on stamped sheet metal are classified as dings, and they usually show as a black spot [SRC-PAT-DING].

## Why it happens
Dings occur in the forming process, caused possibly by defects in the die or the tool [SRC-PAT-DING]. Debris on the steel can also damage the surface during stamping, which is why brush washers clean debris particles off the stock before it is formed [SRC-FM-WASHER].

## How to prevent or fix it
Keep the blanks clean: the brush rolls of the blank washer remove debris before stamping, and worn brush rolls are replaced (SOP-12) [SRC-FM-WASHER] [SRC-PLANT]. Find the spot on the die that matches the dings on the panel, repair and polish it, and stone test panels again (SOP-11) [SRC-PLANT].

## How it is detected
Dings are found by swiping the panel surface with a stone or another screening material, which makes them visible; the stone also shows how big they are [SRC-PAT-DING]. The PanelCheck camera classifier detects dents in photos [SRC-PANELCHECK].

## Why it matters
Dings cause repair work and extra inventory, and sometimes the panel is rejected. Very small dings may not show after painting [SRC-PAT-DING].

## Rework
A dented panel is reworked at the rework booth with the PanelCheck steps: check the dent and the paint, use paintless dent repair only when the paint and metal allow it, otherwise restore the shape and use body filler, then prepare the area for primer and paint (SOP-13) [SRC-PANELCHECK].
