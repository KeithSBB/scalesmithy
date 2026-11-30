# Scale Smithy

NOTE: This software is BETA level (prerelease)! Installation methods don't
always work right. I'm only able to test and develop on Linux (Fedora).
While it should work on a properly set up Windows or macOS machine, I have
no way of troubleshooting if it does not.

A graphical tool for analysis of musical scales.

![Screenshot.png](scalesmithy_data/help/Screenshot.png)

## Features

- Work and display scales on a chromatic circle
- Save and load scale families
- Enter notes and find the scale family, mode and key
- Edit scale families, create new ones
- Select the scale family, mode and key
- Set a scale as a reference
- Play a scale in various patterns to MIDI
- Stradella Bass reference with relative intervals

## Overview

I wrote this program to help me compose music for the
bayan (Russian accordion).  I've found it to be very helpful
to look at scales from a family-mode-key perspective on
a chromatic circle.  Chords that fit the notes of a particular
scale are printed next to each scale degree.  This can be useful
for composing chord progressions. You can control
how many chords, chord symbology and the position of the
scale root via Edit->preferences.  There's a *find the scale* feature
which analyzes a series of notes and returns the matching scale
(if any). Any scale can be set as a reference which is useful
in modal, scale family and/or key changes in a composition.
Scales can be played via MIDI output to any instrument, including
FluidSynth, in one of a few patterns.

## Installation

The recommended way is to clone this repository, install a few Fedora
packages once, and run `./scalesmithy.sh`. That script creates a virtual
environment (a private Python install) and starts the app. Do not run
`./install-desktop.sh` until after `./scalesmithy.sh` has succeeded once.

### 1. Install build packages (once)

`python-rtmidi` often has no ready-made package for your Python and then
has to compile itself. That compile needs ALSA headers and a C++ compiler.
On Fedora:

```
sudo dnf install alsa-lib-devel gcc-c++ python3-devel
```

On Debian or Ubuntu, the same packages are:

```
sudo apt install libasound2-dev g++ python3-dev
```

If these are missing, the install fails with a message like
`ERROR: Dependency "alsa" not found`.

### 2. Optional: FluidSynth

Playback goes out over MIDI, using `mido` and `python-rtmidi`, to
FluidSynth or any other MIDI instrument. FluidSynth is optional. On Fedora:

```
sudo dnf install fluidsynth fluid-soundfont-gm
```

Start FluidSynth before you want sound, then pick its port in
Scale Smithy under MIDI settings.

### 3. Clone the repository and start the app

```
git clone https://github.com/KeithSBB/scalesmithy.git
cd scalesmithy
./scalesmithy.sh
```

The first run can take a minute. The script:

- creates a virtual environment at `~/.venvs/scalesmithy` (or the path
  in the `SCALESMITHY_VENV` environment variable, if you set one)
- installs Scale Smithy into that environment
- starts the app

Later runs of `./scalesmithy.sh` just start the already-installed app.
They do **not** pick up new code from a `git pull` until you follow the
Upgrade steps below.

### 4. Optional: add a desktop menu entry

Do this only after step 3 has started the app successfully, so the
virtual environment exists. `./install-desktop.sh` only adds a menu
shortcut; it does not build the app. If you run it first, it will stop
and tell you to run `./scalesmithy.sh` first.

```
cd scalesmithy
./install-desktop.sh
```

That copies:

- the launcher to `~/.local/bin/scalesmithy.sh`
- a menu entry to `~/.local/share/applications/scalesmithy.desktop`
- an icon to `~/.local/share/icons/hicolor/256x256/apps/scalesmithy.png`

The menu entry runs `~/.local/bin/scalesmithy.sh`, which uses the same
virtual environment as above.

### Alternative: install with pip from GitHub

If you do not want a git clone, you can install from GitHub after the
Fedora packages in step 1:

```
python3 -m venv ~/.venvs/scalesmithy
~/.venvs/scalesmithy/bin/pip install --upgrade pip
~/.venvs/scalesmithy/bin/pip install git+https://github.com/KeithSBB/scalesmithy
~/.venvs/scalesmithy/bin/scalesmithy
```

This does not install a desktop menu entry. For that, use the git clone
method and `./install-desktop.sh`.

### Your settings and saved scales

These live outside the virtual environment, so upgrading or deleting
the environment does not delete them:

- Settings: `~/.config/santabayanian/ScaleSmithy.conf`
- Your saved scales: `~/.local/share/santabayanian/ScaleSmithy/SavedScales`

The first time you run an installed copy, factory scales from
`scalesmithy_data/SavedScales` in the package are copied into that
saved-scales folder if it does not already exist. After that, the app
reads and writes your copy.

## Upgrade

`git pull` updates the files in your clone, but it does **not** update
the copy of Scale Smithy that actually runs. `./scalesmithy.sh` only
installs when `~/.venvs/scalesmithy/bin/scalesmithy` is missing. If you
skip the `pip install` step, you will keep running the old version.

In the directory where you cloned the repository:

```
git status
```

If that reports local changes and `git pull` is blocked, put those
edits aside with `git stash`, then continue. Leave the stash alone
afterward unless you want those edits back.

```
git checkout master
git pull
~/.venvs/scalesmithy/bin/pip install .
```

Then start the app with `./scalesmithy.sh` as usual.

If something still looks like an old bug, do a clean reinstall of the
virtual environment (this does not delete your settings or saved scales):

```
rm -rf ~/.venvs/scalesmithy
./scalesmithy.sh
```

If you originally installed with pip from GitHub (no clone):

```
~/.venvs/scalesmithy/bin/pip install --upgrade --force-reinstall git+https://github.com/KeithSBB/scalesmithy
```

`--force-reinstall` is needed because the version number in the package
does not always change between updates.

## Uninstall

Remove the virtual environment and, if you ran `./install-desktop.sh`,
the desktop files:

```
rm -rf ~/.venvs/scalesmithy
rm -f ~/.local/bin/scalesmithy.sh
rm -f ~/.local/share/applications/scalesmithy.desktop
rm -f ~/.local/share/icons/hicolor/256x256/apps/scalesmithy.png
```

That leaves your settings and saved scales in place. To remove those
too:

```
rm -f ~/.config/santabayanian/ScaleSmithy.conf
rm -rf ~/.local/share/santabayanian/ScaleSmithy
```

You can also delete the cloned `scalesmithy` folder if you no longer
want the source.

## Troubleshooting

**`ERROR: Dependency "alsa" not found`** (or a similar python-rtmidi
build error). Install the packages from step 1 and run
`./scalesmithy.sh` again. If a half-created environment is in the way,
remove it first with `rm -rf ~/.venvs/scalesmithy`.

**A bug you thought was already fixed is still happening.** You probably
updated the git clone but not the installed copy. Run the Upgrade
`pip install .` step, or the clean reinstall.

**No MIDI ports / cannot play a scale.** Scale Smithy can only play to a
MIDI port that already exists. Start FluidSynth or another MIDI
instrument, then choose its port in MIDI settings. If the list is empty,
the MIDI settings dialog will say that no MIDI output ports were found.

**Need to see an error traceback.** Start the app from a terminal with
`./scalesmithy.sh` (not only from the desktop menu). The menu entry is
set not to open a terminal, so crashes there are easy to miss. Copy the
text from the terminal if you want help.

## License

Scale Smithy is released under the MIT License. See [LICENSE](LICENSE).
