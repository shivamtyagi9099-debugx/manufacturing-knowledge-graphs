# Rust on body panels

*Technical note for the CastKG project, compiled from the cited sources. It covers the body panel line PL-01 (simulated plant).*

## What it is
Rust is the reddish-brown layer formed by the reaction of iron and oxygen in the presence of water or air moisture; water is the main catalyst [SRC-WIKI-RUST]. Flash rust is a fast form of it on bare steel and shows as a light to reddish-brown discoloration [SRC-ZERUST]. Rust is one of the three panel defect classes in the PanelCheck catalog [SRC-PANELCHECK].

## Why it happens
When water touches bare steel, it removes the protective oils or films that normally slow rusting. High humidity, warm air, poor air circulation, salts and surfaces that stay wet all add to it [SRC-ZERUST]. On the body panel line this means blanks or panels that leave the oiler without an even oil film, and panels that wait in damp storage [SRC-PLANT].

## How to prevent or fix it
For storage or transport, a thin layer of oil or grease gives temporary protection, and rust can be avoided by controlling the moisture in the air [SRC-WIKI-RUST]. Brush washers leave a fresh oil film on the stock, in the amount needed for storing or stamping [SRC-FM-WASHER]. Keep parts dry, limit the time they spend in humid air, and use a rust prevention method such as VCI packaging [SRC-ZERUST]. On the line: restore the oil film at the blank oiler (SOP-12) and keep the panel storage dry (SOP-14) [SRC-PLANT].

## How it is detected
Rust is a visible surface defect. The PanelCheck camera classifier and the end-of-line visual check find it [SRC-PANELCHECK].

## Rework
A rusted panel is reworked at the rework booth with the PanelCheck steps: inspect both sides of the panel, remove the coating and the rust down to sound metal (or replace the panel if the metal is perforated or weakened), and restore primer, paint, seam sealer and cavity protection (SOP-13) [SRC-PANELCHECK].
