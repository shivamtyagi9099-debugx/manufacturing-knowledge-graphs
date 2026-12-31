# Scratches on body panels

*Technical note for the CastKG project, compiled from the cited sources. It covers the body panel line PL-01 (simulated plant).*

## What it is
A scratch is a thin line rubbed or cut into the surface of a body panel. It is one of the three panel defect classes in the PanelCheck catalog, next to dents and rust [SRC-PANELCHECK].

## Why it happens
Galling is a form of wear caused by adhesion between sliding surfaces, and it is a common problem in sheet metal forming [SRC-WIKI-GALL]. In stamping, particles of the sheet cold-weld onto the surface of the stamping die. Galling often is preceded by scratches on the sheet surface, and dry spots without lubricant make it worse [SRC-FAB-GALL].

Scratches also come from handling. When panels are stored and shipped in layers, dunnage that rests on the visible (Class A) surfaces of the panels below can mar them. Dunnage with a slot for each part keeps the parts from rubbing against each other [SRC-PAT-DUNNAGE].

## How to prevent or fix it
Galling is prevented with lubricants such as oil or grease and with harder die surfaces, for example by case hardening [SRC-WIKI-GALL]. In tests, galling started at a lower pressure without lubricant than with it [SRC-FAB-GALL]. On the line, remove the build-up from the die and make sure every blank reaches the die with an even oil film (SOP-11) [SRC-PLANT]. Against handling scratches, replace worn dunnage so that every panel sits in its own slot (SOP-14) [SRC-PAT-DUNNAGE] [SRC-PLANT].

## How it is detected
Scratches are visible surface defects. The PanelCheck camera classifier and the end-of-line visual check find them [SRC-PANELCHECK].

## Rework
A scratched panel is reworked at the rework booth with the PanelCheck steps: check how deep the scratch is, polish out a clear-coat scratch or refinish a deeper one, then check the area under good light (SOP-13) [SRC-PANELCHECK].
