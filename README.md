# Backstage – Python Port: User Manual

*Backstage* is a 1993 DOS adventure by LIVECLUB and The Art Department (version 1.02). This port is a re-implementation of the game in Python: it runs the original game files directly, without DOSBox. It plays like the original, has the same timing, and uses the same save format. It also adds a few conveniences: window menus, mouse walking over stairs, scaling, aspect correction, multiple saves and more.

No game data is included. You need your own copy of the game, either the original release or a translated build made with the [**Backstage Translation Toolkit**](https://github.com/havas79/backstage-translation-toolkit).

---

## Contents

1. [Requirements](#1-requirements)
2. [Starting the game](#2-starting-the-game)
3. [Command-line options](#3-command-line-options)
4. [The settings file](#4-the-settings-file)
5. [Controls](#5-controls)
6. [The window menus](#6-the-window-menus)
7. [Saving and loading](#7-saving-and-loading)
8. [Sound and music](#8-sound-and-music)
9. [Graphics: scaling, aspect ratio, fullscreen, screenshots](#9-graphics-scaling-aspect-ratio-fullscreen-screenshots)
10. [Debug mode](#10-debug-mode)
11. [Differences from the original](#11-differences-from-the-original)
12. [Problems fixed during development](#12-problems-fixed-during-development)
13. [Troubleshooting](#13-troubleshooting)
14. [Reference](#14-reference)

---

## 1. Requirements

| | |
|---|---|
| **Python** | 3.8 or newer. On Windows, 3.11 or newer is recommended: from 3.11 on, Python's sleep timer is precise, which keeps the frame timing even. |
| **Tkinter** | Included in the Python installers for Windows and macOS. On Linux, install it with `sudo apt install python3-tk` (or your distribution's equivalent). |
| **Sound** | The bundled library in `bslib/miniaudio/` (miniaudio + Nuked-OPL3), loaded automatically. Prebuilt for Windows (x86, x64, ARM64) and Linux (x86-64, ARM64). On macOS, build it once with `sh bslib/miniaudio/src/build_macos.sh`; without it the game runs silently. |
| **Game files** | A Backstage game folder containing `XP00.EXE` and the `RESOURCE` folder. |

Nothing else needs to be installed: apart from the bundled sound library, the port uses only Python's standard library.

---

## 2. Starting the game

```
python backstage.py [GAME_FOLDER] [options]
```

On Windows you can also double-click `backstage.py`, if `.py` files are associated with Python.

### Finding the game folder

The port looks for the game in this order:

1. The folder given on the command line.
2. The folder saved in the settings file from the last run, if it still contains the game.
3. The current folder, the folder of `backstage.py`, and a `game` subfolder next to it.
4. If none of these contains the game, a folder picker opens.

The folder that was used is saved, so from the second start on you normally don't need to give it again. A folder counts as a game folder if it contains `XP00.EXE` and `RESOURCE\`.

### What you see first

As in the original, the port shows the startup logos and credits, then the title menu (*Neues Spiel*, *Altes Spiel fortsetzen*, *Hilfe*, *Spiel verlassen*, or the translated equivalents). Press any key to skip the logos, or use `--no-intro`.

---

## 3. Command-line options

| Option | Effect | Saved? |
|---|---|---|
| `GAME_FOLDER` | The game folder (original or translated build). | yes |
| `--scale N` | Window size, 1 to 6 times 320×200. Default 3. | yes |
| `--aspect` / `--no-aspect` | 4:3 aspect correction on / off (see section 9). | yes |
| `--music adlib` | AdLib music, synthesised live (default). | yes |
| `--music digital` | The Sound Blaster arrangement of the music. | yes |
| `--music off` | Start with music and sound effects switched off. | yes |
| `--text-speed X` | How long speech bubbles stay: 1 = original timing, 0.5 = half as long, 2 = twice as long. | yes |
| `--debug` / `--no-debug` | The original's debug keys (`#ShortCut`) on / off. | yes |
| `--no-intro` | Skip the logos and credits. | no (this run only) |
| `--level N` | Start a new game directly in location N (0–12, see [section 14](#locations)), without the title menu and name screen. | no (this run only) |
| `-h`, `--help` | Show the options and exit. | – |

"Saved" means the option is also written to the settings file, so it applies on the next start too. Anything you change in the window menus is saved the same way.

### The original's switches, compared

The DOS game understands four switches of its own (`START <switch>` or `XP00 <switch>`). The port doesn't read these, but offers equivalents:

| Original switch | What it does in DOS | In the port |
|---|---|---|
| `#ShortCut` (exact capitalisation) | Debug keys: F3 fast walk, F10 location menu | `--debug`, or *Game → Debug mode* |
| `#DEBUG` (any capitalisation) | Starts without setting up the music driver | `--music off`, or the *Sound* menu |
| `#Memory` | Shows the free memory when you quit | not needed |
| `/VERSION` | Prints the version line | not needed |

---

## 4. The settings file

The port keeps its settings in **`backstage_settings.json`, next to `backstage.py`**. The file is created on the first run and updated whenever a setting changes, and once more when you quit. To return to the defaults, delete it.

| Key | Meaning | Default |
|---|---|---|
| `game_folder` | Game folder used last time | none |
| `scale` | Window scale 1–6 (in fullscreen, the window scale to return to) | 3 |
| `aspect` | 4:3 aspect correction | false |
| `fullscreen` | Start in fullscreen | false |
| `music` | Music on | true |
| `sound_effects` | Sound effects on | true |
| `music_type` | `"adlib"` or `"digital"` (Sound Blaster) | `"adlib"` |
| `debug` | Debug keys (`#ShortCut`) | false |
| `text_speed` | Speech bubble duration factor | 1.0 |
| `save_folder` | Folder last used in the save/load dialogs | the game folder |
| `audio_lead_ms` | How much sound is buffered ahead, 15–125 ms (see [section 8](#sound-delay)) | 40 |

You can edit the file with any text editor while the port isn't running. If the port's folder isn't writable, it prints a one-time message and runs without saving settings.

---

## 5. Controls

### Keyboard

| Key | Action |
|---|---|
| Arrow keys | Walk; climb stairs (press up or down just before a staircase); go through doors |
| **Shift** (held while walking) | Walk fast (port extra, see below) |
| Space | Look at / use / talk; get into the car |
| Enter | Open the inventory; arrows browse, Enter or Space closes |
| F1 | Help (the game's own help) |
| Esc | Game menu (scroll mode, music, leave the game) |
| F2 | Toggle fast scrolling (port extra; the original only had it in the Esc menu) |
| F5 / F9 | Quick save / quick load, using `STAGE.SAV` in the game folder (port extra) |
| Ctrl+S / Ctrl+O | Save / load any save file (window *Game* menu) |
| Ctrl + / Ctrl − | Larger / smaller window |
| F11 | Fullscreen on / off |
| F12 | Screenshot |
| F3, F10 | Debug keys, only in debug mode (see [section 10](#10-debug-mode)) |

In speech bubbles, Space or Enter (or a left click) skips to the next page; otherwise each page stays for the time set by the text speed. In choice menus, the arrow keys select and Enter or Space chooses. In the title menu, the arrow keys move, Enter chooses, and Esc selects *Spiel verlassen*.

### Mouse (port extra)

| Mouse action | Effect |
|---|---|
| Left click in the room | Walk to that spot |
| Left click above the player's head | Walk that way and **take a staircase up**, if one leads in that direction |
| Left click below the player's feet | Walk that way and **take a staircase down**, if one leads in that direction |
| Left click on a bubble or menu | Skip the bubble / pick the choice under the pointer |
| Left click on the bottom panel | Open the inventory |
| Right click | Use / talk (like Space) |
| Pointer over the title menu | Selects the button under it; click to choose |

After a staircase, the walk carries on towards the point you clicked. If that point is still above or below the player, further stairs are taken the same way. Clicking at the player's own height walks past stairs. A click less than about 8 pixels to the side of the player doesn't start a walk.

### Walking fast with Shift (port extra)

Hold **Shift** while the player walks, by keyboard or mouse, to use the debug mode's fast walking speed (about four times as fast). Normal speed returns as soon as you release Shift or the walk ends. Shift on its own does nothing, and it never counts as a key press, so it can't skip intro screens or speech bubbles. While a special scene plays (sofa, toilet, car, the department-store lift, conversations), Shift has no effect.

On Windows, the port reads the real state of the Shift key every frame, but only while the game window has focus.

### The game's own menus

- **Esc menu:** *Back to the game*; the two scroll modes (the port uses them to switch between normal and fast scrolling); the joystick items; music on/off; leave the game (with or without saving to `STAGE.SAV`). The port has no joystick support, so the joystick items do nothing.
- **F1 help:** the game's own help on keyboard and joystick controls.
- **Inventory (Enter):** browse the items you carry with the arrow keys; the hero describes the selected item.

---

## 6. The window menus

These are part of the port's window, not of the game, and never change the game's own screens.

### Game

| Item | Effect |
|---|---|
| Save game… (Ctrl+S) | Save to a file of your choice (see [section 7](#7-saving-and-loading)) |
| Load game… (Ctrl+O) | Load any save file, in a room or from the title menu |
| Restart | Start the program over as if just launched: logos, credits, title menu. Asks first, because unsaved progress is lost. Command-line options and menu settings carry over; `--level` doesn't. |
| Debug mode | The original's `#ShortCut` keys on / off while playing (see [section 10](#10-debug-mode)). Switching it off also ends F3 fast walking. |
| Quit | Close the port |

### Graphics

| Item | Effect |
|---|---|
| Scaler → 1x … 6x | Window size (also Ctrl + / Ctrl −) |
| Aspect ratio (4:3) | Aspect correction on / off (see [section 9](#9-graphics-scaling-aspect-ratio-fullscreen-screenshots)) |
| Fullscreen (F11) | Fullscreen on / off |

### Sound

| Item | Effect |
|---|---|
| Music | Music on / off. This is the same switch as the game's own "music on/off" item in the Esc menu; changing either one updates the other. |
| Sound effects | Sound effects on / off, independently of the music |
| AdLib music | The FM arrangement, synthesised live |
| Sound Blaster music | The digital arrangement; switching restarts the current song in that version |

If no sound device is available, the *Sound* menu is greyed out.

---

## 7. Saving and loading

The port reads and writes the original **`STAGE.SAV` format** (124 bytes). Saves made by the port load in the DOS game and vice versa.

- **The game's own way:** *Altes Spiel fortsetzen* in the title menu loads `STAGE.SAV` from the game folder; the Esc menu's "save and leave" writes it. This works exactly as in the original.
- **Quick save / quick load (F5 / F9):** also uses `STAGE.SAV` in the game folder.
- **Window menu (Ctrl+S / Ctrl+O):** save to or load from any file and folder, under any name, so you can keep as many saves as you like. To use one in the DOS game, copy it to the game folder as `STAGE.SAV`.

Saving waits until the player stands still, as the game's own menu does. Loading works in a room and from the title menu. The save/load dialogs remember the folder you used last.

---

## 8. Sound and music

### AdLib and Sound Blaster

Every song in Backstage comes in two arrangements, and the port plays either:

- **AdLib (default):** the FM arrangement, turned into OPL chip commands exactly as the original sound driver does, and synthesised live with the Nuked-OPL3 emulator.
- **Sound Blaster:** the digital arrangement, which triggers the song's own instrument samples. The port renders these songs in a separate background process as soon as this arrangement is selected (all songs, the current one first), and keeps them in memory only. Nothing is written to disk. This keeps room changes smooth. The first song can start a fraction of a second later than with AdLib, and the rendered songs use about 50 MB of memory.

You can switch arrangements at any time in the *Sound* menu.

### Music and sound effects

*Music* and *Sound effects* switch independently in the *Sound* menu. In the original, the Esc menu's "music off" also silenced the sound effects; in the port that Esc menu item controls the music only.

The port keeps a song playing when you go through a door into a room with the same song; the original restarted it at every door.

<a id="sound-delay"></a>
### Sound delay (`audio_lead_ms`)

The port keeps a small amount of sound buffered ahead, 40 ms by default. A sound effect is heard that much after the moment it happens on screen; for example, the thump when the title menu bounces is about 2–3 frames behind. If the sound crackles or drops out on your PC, raise `audio_lead_ms` in the settings file (up to 125). Lower values (down to 15) make effects follow the picture more closely but need a fast, steady PC.

---

## 9. Graphics: scaling, aspect ratio, fullscreen, screenshots

### Scaling

The game picture is 320×200 pixels. The window shows it 1 to 6 times larger, with sharp pixels: there is no smoothing. Use *Graphics → Scaler*, Ctrl + / Ctrl −, or `--scale`.

### Aspect ratio (4:3)

On a 1990s VGA monitor, the 320×200 picture filled a 4:3 screen, so its pixels were 20% taller than wide. With *Aspect ratio (4:3)* on, the port restores that shape the same way DOSBox does with `aspect=true` and `output=surface`: it repeats whole picture lines with DOSBox's own distribution, without blending. The window becomes 4:3:

| Scale | Window (without / with aspect) |
|---|---|
| 1x | 320×200 / 320×240 (every fifth line drawn twice) |
| 3x | 960×600 / 960×720 (each line 3 or 4 times) |
| 5x | 1600×1000 / 1600×1200 (each line exactly 6 times, perfectly even) |

The mouse is mapped back to the right game pixels in both modes.

### Fullscreen

F11 or *Graphics → Fullscreen*. The port picks the largest whole-number scale that fits the screen (taking aspect correction into account) and centres the picture. F11 again returns to the window and its previous scale.

### Screenshots

F12 saves the current game picture as a PNG file, at the game's native 320×200, in the current working folder. The file is named `backstage_YYYYMMDD_HHMMSS.png`, and the full path is printed in the console.

---

## 10. Debug mode

Debug mode corresponds to the original's `#ShortCut` switch. Turn it on with `--debug` or *Game → Debug mode*.

| Key | Effect |
|---|---|
| F3 | Fast walking on / off (the same speed that Shift gives while held) |
| F10 | Opens the **location menu**: a list of all 13 locations. Pick one to go there at once, at its normal entrance. Works only while the player stands still. |

The location menu is the original's: its texts are DIALOG.DAT block 18, so they appear translated in a translated build. F10 no longer also opens the window's menu bar, which Tk otherwise does by default.

---

## 11. Differences from the original

The port follows the original's code closely: the same game logic, dialogue, timing (70 frames per second, the game's timers at their original rates), animations, scrolling and save format. Everything not listed here behaves as in 1993.

### Additions

- Window menus *Game*, *Graphics* and *Sound* ([section 6](#6-the-window-menus))
- Any number of save files with a file chooser; quick save and quick load (F5 / F9)
- Restart from the window menu
- Debug mode switchable while playing, instead of only by a start switch
- Mouse control, including walking over stairs
- Shift to walk fast
- F2 to toggle fast scrolling
- Window scaling (1–6x), DOSBox-style 4:3 aspect correction, fullscreen, screenshots
- Text speed option
- Separate switches for music and sound effects; AdLib / Sound Blaster switchable while playing
- A settings file that remembers the game folder and all options

### Deliberate changes in behaviour

| Original | Port |
|---|---|
| Music restarts at every door | Music keeps playing between rooms that share a song |
| "Music off" in the Esc menu also silences the sound effects | That item controls the music only; effects have their own switch |
| Joystick support (detection, calibration) | No joystick; the joystick items in the Esc menu do nothing, and the joystick set-up screens are not shown |
| Sound card set-up via `START S` / `PSMCFG3.DAT` | Not needed; the port uses your PC's normal sound output |

### Original quirks kept on purpose

- **A help-page line the game never shows:** on the second title-menu help page, "Der Rechtsweg ist ausgeschlossen." doesn't appear. The game reads the first character of each page line as a layout code; this line has none, so the original skips it. The port does the same.
- **The default player name** "Reiner Unsinn" is the starting value of the name memory. The game always replaces it with the typed name or the name from a save, so it's never seen. It only appears in the port when you start with `--level`, which skips the name screen.
- **The name screen** needs at least one character; pressing Enter alone doesn't continue, as in the original.

---

## 12. Problems fixed during development

For reference, these problems were found and fixed in the port while it was developed. They are listed so you know which behaviour is intended; all of them are fixed in the current version.

| Problem | Cause and fix |
|---|---|
| Speech bubbles too fast; intro lines skipped | Default text speed corrected to the original timing (measured against DOSBox); Enter from the name screen no longer leaks into the game |
| Key presses carried over into the next screen or menu (skipping help pages, blocking keys) | Keys are cleared after every screen change and fade; a resting mouse pointer no longer fights the arrow keys |
| Car drove off the screen with the view lagging behind | The original updates the scroll target every frame while scrolling; the port now does too |
| Hi-fi display in the flat blinked far too fast | The original only advances that animation when a random pick matches the current frame; ported exactly |
| Wrong icon when saving | Now the floppy disk (PANELS.DAT entry 12), blinking 5 times |
| Crash when opening the wardrobe (and at the hi-fi, the post, the pool's lifeguard room) | Two routines shared one name; renamed |
| Shift stopped working after the toilet, sofa, subway, car and similar scenes | The check now looks at the current scene state only |
| Speech bubbles starting with a highlight colour were too narrow | The original measures through colour codes; the port now does too |
| F10 also opened the window's menu bar | F10 is now reserved for the game |
| Panel jitter at room changes with Sound Blaster music | Songs are now rendered in a separate process, ahead of time, and recognised by content so they're rendered only once |
| Sound effects about 100 ms behind the picture (e.g. the title bounce) | The sound buffer is now kept at about 40 ms (`audio_lead_ms`) |

---

## 13. Troubleshooting

| Problem | What to do |
|---|---|
| "No game folder" or the folder picker keeps appearing | Choose the folder that contains `XP00.EXE` and `RESOURCE\`. If the game has moved, pass the new folder once on the command line. |
| No sound | Check that the *Sound* menu isn't greyed out (no sound device found) and that *Music* / *Sound effects* are ticked. On macOS, build the sound library first (see [section 1](#1-requirements)). |
| Sound crackles | Raise `audio_lead_ms` in `backstage_settings.json`, e.g. to 60 or 80. |
| Slides or scrolling stutter at large sizes | At 5x, 6x or fullscreen, drawing each frame takes most of the time a frame has. Use a smaller scale. On Windows, Python 3.11 or newer also helps. |
| Slight judder in slides on a 60 Hz monitor | The game runs at 70 frames per second, as on VGA; a 60 Hz screen can't show every frame. DOSBox shows the same effect. |
| Shift does nothing (Windows) | Make sure the game window has focus. If pressing Shift repeatedly opened Windows' *Sticky Keys* prompt, turn that shortcut off in Windows' accessibility keyboard settings. |
| Settings aren't remembered | The port's folder must be writable; otherwise a one-time message appears in the console. |
| Back to the defaults | Delete `backstage_settings.json`. |

---

## 14. Reference

<a id="locations"></a>
### Locations (for `--level` and the F10 menu)

| N | Location |
|---|---|
| 0 | Subway |
| 1 | The hero's flat |
| 2 | Garage |
| 3 | LIVECLUB magazine |
| 4 | Pizzeria (Ristorante Italia) |
| 5 | LIVECLUB shop |
| 6 | Kaufrausch department store |
| 7 | Radio station |
| 8 | Concert hall |
| 9 | Swimming pool |
| 10 | Street: flat / garage / magazine |
| 11 | Street: pizzeria / shop / department store |
| 12 | Street: radio station / concert hall / swimming pool |

### Files the port creates

| File | Where | Content |
|---|---|---|
| `backstage_settings.json` | Next to `backstage.py` | Settings ([section 4](#4-the-settings-file)) |
| `STAGE.SAV` | Game folder | The game's own save (title menu, Esc menu, F5) |
| your save files | Wherever you choose | Saves from *Game → Save game…*, same format |
| `backstage_YYYYMMDD_HHMMSS.png` | Current working folder | Screenshots (F12) |

The port never changes the game's own files.

### Program structure (for the curious)

The original program was unpacked and disassembled, and the port translates it routine by routine. The original's global variables are kept at their original memory addresses in a 64 KB mirror, which keeps the code checkable against the disassembly and the save games compatible. Every routine that waits for the next frame in the original is a Python generator: `yield` means "show this frame and wait for the next screen refresh" (70 Hz). The `README.md` in the port's folder lists which module corresponds to which original routine.

| Module | Content |
|---|---|
| `backstage.py` | Start script |
| `bsport/app.py` | Start-up, options, settings file, frame timing |
| `bsport/engine.py` | Rooms, walking, stairs, doors, scrolling, transitions, input |
| `bsport/dialog.py` | Speech bubbles, conversations, choice menus, inventory, Esc menu |
| `bsport/levels.py`, `bsport/levelcode.py` | The 13 locations and every room's logic |
| `bsport/sequences.py` | Intro, title menu, help pages, name screen, interludes, ending, save/load |
| `bsport/sound.py` | Music and sound effects |
| `bsport/display.py` | Window, keyboard, mouse, scaling, menus |
| `bslib/` | File formats, shared with the [**Backstage Translation Toolkit**](https://github.com/havas79/backstage-translation-toolkit) |

### Licences

The bundled sound library in `bslib/miniaudio/` contains miniaudio (public domain / MIT-0) and Nuked-OPL3 (GNU LGPL 2.1 or later). Source and licence texts are in `bslib/miniaudio/src/`.
