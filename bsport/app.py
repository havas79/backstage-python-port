"""Glue: the Game class (engine + levels), the frame driver and the CLI."""
import argparse
import json
import os
import sys
import time
import traceback

from .data import GameData, GameFolderError, looks_like_game
from .engine import Engine
from .levels import Levels
from .dialog import Dialogue
from .levelcode import LevelCode
from .sequences import Sequences

RETRACE_HZ = 70


class Game(Sequences, LevelCode, Levels, Dialogue, Engine):
    def __init__(self, gamedata, display=None, log=print, mixer=None):
        self.mixer = mixer
        Engine.__init__(self, gamedata, display, log)
        self.code = self.code_table()
        self.code.update(self.level_code_table())
        self.init_dialogue()
        self.init_sequences()

    def new_game(self):
        """F0A224(0): clear the saved areas, start in the flat."""
        for a, n in ((0x2678, 0x22), (0x2640, 0x1A), (0x260C, 0x20)):
            self.ds[a:a + n] = bytes(n)
        self.level = 1
        self.door = 0x3F00

    start_music = True

    def main(self, start_level=None, skip_intro=False):
        if self.mixer and self.mixer.ok:
            self.setw(0xB8, 1)          # music driver present
            self.setw(0xBC, 1)          # digital sound present
            self.music_on = 1 if self.start_music else 0
            self.prefetch_songs()
        yield from self.program(start_level, skip_intro)


class Driver:
    """Runs the game generator once per (simulated) vertical retrace."""
    def __init__(self, game, display, restart=None):
        self.game, self.disp = game, display
        self.restart = restart           # () -> (new game, new generator)
        self.t0 = time.perf_counter()
        self.counts = [0, 0, 0, 0]       # ms, 120 Hz, 100 Hz, 10 Hz

    def timers(self):
        el = time.perf_counter() - self.t0
        # a modal dialog (file chooser, message) stops the world: do not let
        # the game see the time it was open
        last = self.counts[0] / 1000.0
        if el - last > 0.25:
            self.t0 += el - last - 1.0 / RETRACE_HZ
            el = time.perf_counter() - self.t0
        new = [int(el * 1000), int(el * 120), int(el * 100), int(el * 10)]
        d = [n - o for n, o in zip(new, self.counts)]
        self.counts = new
        self.game.advance_timers(*d)

    def run(self, gen):
        disp, g = self.disp, self.game
        period = 1.0 / RETRACE_HZ
        nxt = time.perf_counter()
        while not disp.closed:
            if getattr(disp, 'restart_request', False) and self.restart:
                disp.restart_request = False
                self.game, gen = self.restart()
                g = self.game
                self.t0 = time.perf_counter()
                self.counts = [0, 0, 0, 0]
                nxt = time.perf_counter()
            self.timers()
            try:
                next(gen)
            except StopIteration:
                break
            disp.present(g.screen.buf, g.pal, g.fade)
            disp.pump()
            nxt += period
            delay = nxt - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                nxt = time.perf_counter()


def pick_folder():
    import tkinter as tk
    from tkinter import filedialog
    r = tk.Tk()
    r.withdraw()
    d = filedialog.askdirectory(title='Select the Backstage game folder (with XP00.EXE)')
    r.destroy()
    return d


# ---------------------------------------------------------------- settings file
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # next to backstage.py
SETTINGS = os.path.join(HERE, 'backstage_settings.json')
DEFAULTS = {'game_folder': None, 'scale': 3, 'aspect': False, 'fullscreen': False,
            'music': True, 'sound_effects': True, 'music_type': 'adlib', 'debug': False,
            'text_speed': 1.0, 'save_folder': None, 'audio_lead_ms': 40}


def load_settings(path=SETTINGS):
    s = dict(DEFAULTS)
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        if isinstance(d, dict):
            s.update({k: v for k, v in d.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return s


_save_warned = False


def save_settings(s, path=SETTINGS):
    global _save_warned
    try:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(s, f, indent=2)
        os.replace(tmp, path)
    except OSError as ex:
        if not _save_warned:
            print('Cannot save the settings to %s: %s' % (path, ex))
            _save_warned = True


def main(argv=None):
    ap = argparse.ArgumentParser(
        description='Backstage (1993) - Python port. Settings are kept in %s; options given '
                    'here are used and saved.' % os.path.basename(SETTINGS))
    ap.add_argument('game', nargs='?', help='game folder (original or translated build)')
    ap.add_argument('--scale', type=int, help='window size 1-6 (default 3)')
    ap.add_argument('--aspect', action='store_true', default=None,
                    help='4:3 aspect correction (as DOSBox aspect=true)')
    ap.add_argument('--no-aspect', dest='aspect', action='store_false', help='square pixels')
    ap.add_argument('--level', type=int, help='start directly in level 0-12 (this run only)')
    ap.add_argument('--debug', action='store_true', default=None,
                    help="the original's #ShortCut debug keys (F3 fast walk, F10 location menu)")
    ap.add_argument('--no-debug', dest='debug', action='store_false', help='debug keys off')
    ap.add_argument('--no-intro', action='store_true', help='skip the logos and credits (this run only)')
    ap.add_argument('--music', choices=('adlib', 'digital', 'off'),
                    help='AdLib (OPL) or Sound Blaster arrangement of the music, or no sound '
                         '(all can be changed in the Sound menu)')
    ap.add_argument('--text-speed', type=float,
                    help='how long speech bubbles stay (0.5 = half as long, 2 = twice)')
    a = ap.parse_args(argv)
    S = load_settings()
    if a.scale is not None:
        S['scale'] = max(1, min(6, a.scale))
    if a.aspect is not None:
        S['aspect'] = a.aspect
    if a.debug is not None:
        S['debug'] = a.debug
    if a.text_speed is not None:
        S['text_speed'] = a.text_speed
    if a.music == 'off':
        S['music'] = S['sound_effects'] = False
    elif a.music:
        S['music'] = S['sound_effects'] = True
        S['music_type'] = a.music
    # game folder: command line, then the saved one, then next to the script; ask otherwise
    folder = a.game
    if not folder and S['game_folder'] and looks_like_game(S['game_folder']):
        folder = S['game_folder']
    if not folder:
        for cand in (os.getcwd(), HERE, os.path.join(HERE, 'game')):
            if looks_like_game(cand):
                folder = cand
                break
    if not folder:
        folder = pick_folder()
    if not folder:
        return 1
    try:
        gd = GameData(folder)
    except GameFolderError as e:
        print(e)
        return 1
    S['game_folder'] = os.path.abspath(folder)
    save_settings(S)
    from .display import Display
    sd = S['save_folder'] if S['save_folder'] and os.path.isdir(S['save_folder']) else gd.root
    disp = Display(scale=S['scale'], save_dir=sd, aspect=S['aspect'])
    mixer = None
    from .sound import Mixer
    try:
        mixer = Mixer('digital' if S['music_type'] == 'digital' else 'adlib')
    except Exception:
        mixer = None
    if mixer is not None and not mixer.ok:
        mixer = None
    if mixer is not None:
        try:
            mixer.lead_ms = max(15, min(125, int(S['audio_lead_ms'])))
        except (TypeError, ValueError):
            pass
    # window menu settings; they carry over a Restart
    opts = {'music': bool(S['music']), 'sfx': bool(S['sound_effects']),
            'synth': 'digital' if S['music_type'] == 'digital' else 'adlib', 'debug': bool(S['debug'])}
    for k, v in opts.items():
        disp.set_option(k, v)
    disp.sound_available(mixer is not None)
    if S['fullscreen']:
        disp.toggle_fullscreen()

    def store():
        """Write everything the window and its menus currently hold."""
        S['scale'] = getattr(disp, '_win_scale', disp.scale) if disp.fullscreen else disp.scale
        S['aspect'] = bool(disp.aspect)
        S['fullscreen'] = bool(disp.fullscreen)
        S['save_folder'] = disp.save_dir
        S['music'], S['sound_effects'] = bool(opts['music']), bool(opts['sfx'])
        S['music_type'], S['debug'] = opts['synth'], bool(opts['debug'])
        save_settings(S)
    disp.on_change = store

    a.text_speed = S['text_speed']

    def make_game():
        g = Game(gd, disp, mixer=mixer)
        g.text_speed = a.text_speed
        g.debug = 1 if opts['debug'] else 0
        g.start_music = opts['music']
        g.sfx_on = 1 if opts['sfx'] else 0
        return g

    g = make_game()
    driver = Driver(g, disp)

    def restart():
        if mixer:
            mixer.stop_song()
        ng = make_game()
        disp.flush()
        return ng, ng.main(None, a.no_intro)
    driver.restart = restart

    def on_option(name, value):
        opts[name] = value
        store()
        cur = driver.game
        if name == 'music':
            cur.set_music(value)
        elif name == 'sfx':
            cur.set_sfx(value)
        elif name == 'synth':
            cur.set_synth(value)
        elif name == 'debug':
            cur.set_debug(value)
    disp.on_option = on_option

    def game_music_changed(name, value, _orig=disp.set_option):
        if name == 'music' and opts['music'] != value:
            opts['music'] = value             # the Esc menu changed it
            store()
        _orig(name, value)
    disp.set_option = game_music_changed
    try:
        driver.run(g.main(a.level, a.no_intro))
    except Exception:
        traceback.print_exc()
        return 2
    finally:
        store()
        if mixer:
            mixer.close()
    return 0
