# Scale Smithy
NOTE:  Thus software is BETA level (prerelease)!  Installation methods don't always work right.
I'm only able to test and develop on the Linux operating system (Fedora 44).  While it should work on a properly setup Windows or MacOS machine I have no way of troubleshooting if it does not.

A graphical tool for analysis of musical scales.

![Screenshot.png](scalesmithy_data/help/Screenshot.png)

## Features
<li>Work and display scales on a chromatic circle</li>
<li>Save and load scale families</li>
<li>Enter notes and find the scale Family, mode and key</li>
<li>Edit scale families, create new ones</li>
<li>Select the scale family, mode and key</li>
<li>Set a scale as a reference</li>
<li>Play scale in various patterns to midi
<li>Stredella Bass referennce with relative intervals</li>

## Overview
I wrote this program to help me compose music for the 
bayan (russian Accordion).  I've found it to be very helpful
to look at scales from a family-mode-key perspective on
a chromatic circle.  Chords that fit the notes of a particular 
scale are printed next to each scale degree.  This can be useful
for composing chord progressions. You can control
how many chords, chord symbology and the position of the
scale root via Edit->preferences.  There's a *find the scale* feature
which analizes a series of notes and returns the matching scale 
(if any). Any scale can be set as a reference which is useful
in modal, scale family and/or key changes in a composition.  
Scales can be played via midi output to any instrument including
FluidSynth in one of a few patterns.

## Installation
On Fedora, install the compilers once so `python-rtmidi` can build if pip
has no wheel for your Python. FluidSynth is optional; Scale Smithy can send
MIDI to it when it is installed.

```commandline
sudo dnf install alsa-lib-devel gcc-c++ python3-devel
python3 -m venv ~/.venvs/scalesmithy
source ~/.venvs/scalesmithy/bin/activate
pip install git+https://github.com/KeithSBB/scalesmithy
scalesmithy
```

`pip install .` from a checkout of this repository does the same thing.
Leave the virtual environment with `deactivate`.

`scalesmithy.sh` starts the app from the virtual environment named by
`SCALESMITHY_VENV` (default `~/.venvs/scalesmithy`). If that environment
or the `scalesmithy` command is missing, the launcher creates it and
installs the app. `install-desktop.sh` copies a desktop entry to
`~/.local/share/applications` and the launcher to `~/.local/bin`.

