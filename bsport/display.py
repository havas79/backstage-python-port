"""Tkinter window: presents the 320x200 framebuffer and collects input."""
import os
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox

from . import video

# Tk keysym -> logical key used by the engine (mirrors the DOS scan-code list
# at DS:0x1A79: left right up down space enter F1..F10 Esc)
KEYMAP = {
    'Left': 'left', 'KP_Left': 'left', 'KP_4': 'left',
    'Right': 'right', 'KP_Right': 'right', 'KP_6': 'right',
    'Up': 'up', 'KP_Up': 'up', 'KP_8': 'up',
    'Down': 'down', 'KP_Down': 'down', 'KP_2': 'down',
    'space': 'space', 'Return': 'enter', 'KP_Enter': 'enter',
    'Escape': 'esc',
    'Shift_L': 'shift', 'Shift_R': 'shift',    # port extra: hold to walk faster
}
MODIFIERS = {'shift'}               # held state only: never a key press
for _i in range(1, 11):
    KEYMAP['F%d' % _i] = 'f%d' % _i


class Display:
    def __init__(self, title='Backstage', scale=3, on_close=None, save_dir=None, aspect=False):
        self.root = tk.Tk()
        self.root.title(title)
        self.root.configure(bg='black')
        self.save_dir = save_dir or os.getcwd()
        self.request = None          # ('save'|'load', path) from the Game menu
        self.scale = max(1, min(6, scale))
        self.aspect = bool(aspect)
        self._rows = None            # aspect mode: output row -> game row
        self._build_menu()
        self.label = tk.Label(self.root, bg='black', bd=0, highlightthickness=0)
        self.label.pack(expand=True, fill='both')
        self.down = set()           # keys currently held
        self.stale = set()          # held since before the current screen
        self.hits = set()           # keys pressed since the last poll
        self.typed = []             # (keysym, char) typed since the last poll
        self.mouse = None           # (x, y) in game pixels or None
        self.clicks = []            # (button, x, y)
        self._hdr = b'P6 320 200 255\n'
        self._out = bytearray(len(self._hdr) + video.W * video.H * 3)
        self._out[:len(self._hdr)] = self._hdr
        self._img = None
        self.closed = False
        self._on_close = on_close
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.root.bind('<KeyPress>', self._kdown)
        # F10 is the game's own key (#ShortCut location menu). Tk binds it for all
        # windows to "open the menu bar" (menu.tcl, X11); answer it here and stop it.
        self.root.bind('<F10>', lambda e: (self._kdown(e), 'break')[1])
        self.root.bind('<KeyRelease>', self._kup)
        self.root.bind('<FocusOut>', self._focus_out)
        self.label.bind('<Motion>', self._motion)
        self.label.bind('<Leave>', lambda e: setattr(self, 'mouse', None))
        for b in (1, 2, 3):
            self.label.bind('<Button-%d>' % b, lambda e, b=b: self._click(e, b))
        self.root.bind('<Control-plus>', lambda e: self.set_scale(self.scale + 1))
        self.root.bind('<Control-equal>', lambda e: self.set_scale(self.scale + 1))
        self.root.bind('<Control-minus>', lambda e: self.set_scale(self.scale - 1))
        self.root.bind('<F11>', lambda e: self.toggle_fullscreen())
        self.root.bind('<F12>', lambda e: setattr(self, 'want_shot', True))
        self.fullscreen = False
        self.want_shot = False
        self._last = None
        self.set_scale(scale)

    # ----------------------------------------------------------------- window
    def _build_menu(self):
        """Upgrade: a Game menu outside the game, for any number of saves."""
        bar = tk.Menu(self.root)
        m = tk.Menu(bar, tearoff=0)
        m.add_command(label='Save game...', accelerator='Ctrl+S', command=self.ask_save)
        m.add_command(label='Load game...', accelerator='Ctrl+O', command=self.ask_load)
        m.add_separator()
        m.add_command(label='Restart', command=self.ask_restart)
        self._opt_vars = {'debug': tk.BooleanVar(value=False), 'music': tk.BooleanVar(value=True),
                          'sfx': tk.BooleanVar(value=True), 'synth': tk.StringVar(value='adlib')}
        m.add_checkbutton(label='Debug mode (F3 fast walk, F10 location menu)',
                          variable=self._opt_vars['debug'], command=lambda: self._option('debug'))
        m.add_separator()
        m.add_command(label='Quit', command=self.close)
        bar.add_cascade(label='Game', menu=m)
        snd = tk.Menu(bar, tearoff=0)
        snd.add_checkbutton(label='Music', variable=self._opt_vars['music'],
                            command=lambda: self._option('music'))
        snd.add_checkbutton(label='Sound effects', variable=self._opt_vars['sfx'],
                            command=lambda: self._option('sfx'))
        snd.add_separator()
        snd.add_radiobutton(label='AdLib music', value='adlib', variable=self._opt_vars['synth'],
                            command=lambda: self._option('synth'))
        snd.add_radiobutton(label='Sound Blaster music', value='digital', variable=self._opt_vars['synth'],
                            command=lambda: self._option('synth'))
        self._sound_menu = snd
        v = tk.Menu(bar, tearoff=0)
        sc = tk.Menu(v, tearoff=0)
        self._scale_var = tk.IntVar(value=self.scale)
        for k in range(1, 7):
            sc.add_radiobutton(label='%dx' % k, value=k, variable=self._scale_var,
                               command=lambda k=k: self.set_scale(k))
        v.add_cascade(label='Scaler', menu=sc)
        self._aspect_var = tk.BooleanVar(value=self.aspect)
        v.add_checkbutton(label='Aspect ratio (4:3)', variable=self._aspect_var,
                          command=lambda: self.set_aspect(self._aspect_var.get()))
        v.add_separator()
        v.add_command(label='Fullscreen', accelerator='F11', command=self.toggle_fullscreen)
        bar.add_cascade(label='Graphics', menu=v)
        bar.add_cascade(label='Sound', menu=snd)
        self.root.config(menu=bar)
        self.root.bind('<Control-s>', lambda e: self.ask_save())
        self.root.bind('<Control-o>', lambda e: self.ask_load())

    _types = [('Backstage saves', '*.SAV *.sav'), ('All files', '*')]

    def ask_save(self):
        self.down.clear()
        p = filedialog.asksaveasfilename(parent=self.root, title='Save game',
                                         initialdir=self.save_dir, initialfile='STAGE.SAV',
                                         defaultextension='.SAV', filetypes=self._types)
        if p:
            self.save_dir = os.path.dirname(p)
            self.request = ('save', p)
            self._changed()
        self.flush()

    def ask_load(self):
        self.down.clear()
        p = filedialog.askopenfilename(parent=self.root, title='Load game',
                                       initialdir=self.save_dir, filetypes=self._types)
        if p:
            self.save_dir = os.path.dirname(p)
            self.request = ('load', p)
            self._changed()
        self.flush()

    # ---------------------------------------------------------- options / restart
    on_option = None             # set by the program: on_option(name, value)
    on_change = None             # set by the program: window settings changed (save them)

    def _changed(self):
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                pass
    restart_request = False

    def _option(self, name):
        if self.on_option:
            self.on_option(name, self._opt_vars[name].get())
        self.flush()

    def set_option(self, name, value):
        """Show a setting changed elsewhere (e.g. music via the game's Esc menu)."""
        v = self._opt_vars.get(name)
        if v is not None and v.get() != value:
            v.set(value)

    def sound_available(self, ok):
        state = 'normal' if ok else 'disabled'
        for i in range(self._sound_menu.index('end') + 1):
            if self._sound_menu.type(i) != 'separator':
                self._sound_menu.entryconfigure(i, state=state)

    def ask_restart(self):
        self.down.clear()
        if messagebox.askyesno('Backstage', 'Restart the game from the beginning?\n'
                               'Progress that is not saved will be lost.', parent=self.root):
            self.restart_request = True
        self.flush()

    def take_request(self):
        r, self.request = self.request, None
        return r

    def message(self, text, error=False):
        (messagebox.showerror if error else messagebox.showinfo)('Backstage', text, parent=self.root)
        self.flush()

    def set_scale(self, s):
        self.scale = max(1, min(6, s))
        if hasattr(self, '_scale_var'):
            self._scale_var.set(self.scale)
        self._make_aspect_rows()
        if not getattr(self, 'fullscreen', False):
            self.root.geometry('')       # size to the picture (plus the menu bar)
        self._changed()

    def set_aspect(self, on):
        self.aspect = bool(on)
        if hasattr(self, '_aspect_var'):
            self._aspect_var.set(self.aspect)
        if getattr(self, 'fullscreen', False):
            self._fit_screen()
        self.set_scale(self.scale)

    # DOSBox 0.74 (src/gui/render.cpp): mode 13h has a pixel ratio of 1.2;
    # RENDER_SetSize rounds it to (200 * 1.2 + 0.025) / 200 and, for software
    # output, MakeAspectTable spreads the extra lines by repeating whole
    # lines (no blending). The same accumulator is used here.
    _RATIO = (200 * 1.2 + 0.025) / 200

    def _make_aspect_rows(self):
        if not self.aspect:
            self._rows = None
            return
        scaley, miny = self._RATIO * self.scale, self.scale
        rows, lines = [], 0.0
        for y in range(video.H):
            lines += scaley
            if lines >= miny:
                n = int(lines)
                lines -= n
                rows.extend([y] * n)
        self._rows = rows

    def _fit_screen(self):
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.scale = max(1, min(sw // 320, sh // (240 if self.aspect else 200)))

    def toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        self.root.attributes('-fullscreen', self.fullscreen)
        if self.fullscreen:
            self._win_scale = self.scale
            self._fit_screen()
            self.set_scale(self.scale)
        else:
            self.set_scale(getattr(self, '_win_scale', self.scale))
        self._changed()

    def screenshot(self, buf, palette, level=63):
        import os
        import time as _t
        from bslib import pngimage
        r, g, b = palette.tables(level)
        rgb = bytearray(len(buf) * 3)
        rgb[0::3] = buf.translate(r)
        rgb[1::3] = buf.translate(g)
        rgb[2::3] = buf.translate(b)
        name = os.path.abspath('backstage_%s.png' % _t.strftime('%Y%m%d_%H%M%S'))
        pngimage.Image('RGB', (320, 200), bytes(rgb)).save(name)
        print('screenshot saved:', name)

    def close(self):
        self.closed = True
        if self._on_close:
            self._on_close()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    # ----------------------------------------------------------------- input
    # X11 auto-repeat sends release+press pairs while a key is held. The DOS
    # keyboard handler saw one long press, so a release only counts if no
    # new press of the same key follows within a few milliseconds.
    _pending = None

    def _kdown(self, e):
        k = KEYMAP.get(e.keysym)
        self._note_shift(e, k, True)
        if self._pending is None:
            self._pending = {}
        if k:
            if k in self._pending:                 # auto-repeat: still held
                del self._pending[k]
                return
            if k not in self.down and k not in MODIFIERS:
                self.hits.add(k)
            self.down.add(k)
        self.typed.append((e.keysym, e.char))

    def _kup(self, e):
        k = KEYMAP.get(e.keysym)
        self._note_shift(e, k, False)
        if k:
            if self._pending is None:
                self._pending = {}
            token = object()
            self._pending[k] = token
            self.root.after(40, lambda: self._release(k, token))

    def _focus_out(self, e=None):
        self._shift_bit = False
        self.down.clear()
        self.stale.clear()
        if self._pending:
            self._pending.clear()

    def _release(self, k, token):
        if self._pending.get(k) is token:
            del self._pending[k]
            self.down.discard(k)
            self.stale.discard(k)

    def flush(self):
        """Forget keys pressed so far; keys still held are ignored until
        they are released (they belong to the previous screen)."""
        self.hits = set()
        self.typed = []
        self.clicks = []
        self.stale = set(self.down)

    def _pos(self, e):
        x, y = self._img_xy(e)
        if self._rows is not None:
            y = self._rows[max(0, min(len(self._rows) - 1, y))]
        else:
            y //= self.scale
        return x // self.scale, y

    def _img_xy(self, e):
        """Pointer position relative to the picture (centred in fullscreen)."""
        if self._img is None:
            return e.x, e.y
        ox = (self.label.winfo_width() - self._img.width()) // 2
        oy = (self.label.winfo_height() - self._img.height()) // 2
        return e.x - max(0, ox), e.y - max(0, oy)

    # ----------------------------------------------------------------- Shift
    # Not every Tk sends an event for Shift on its own (Windows and macOS
    # builds differ), so three sources are combined: the Shift key events,
    # the Shift bit that every key / mouse event carries, and on Windows the
    # real key state, polled.
    _shift_bit = False
    try:
        import ctypes
        _GetAsyncKeyState = ctypes.windll.user32.GetAsyncKeyState if sys.platform == 'win32' else None
    except Exception:
        _GetAsyncKeyState = None

    def _note_shift(self, e, k, press):
        if getattr(e, 'keysym', None) in ('Shift_L', 'Shift_R'):
            self._shift_bit = press
        else:
            try:
                self._shift_bit = bool(int(e.state) & 1)
            except (TypeError, ValueError):
                pass

    def shift_held(self):
        if self._GetAsyncKeyState is not None:
            try:
                if self.root.focus_get() is None:      # another window is active
                    return False
                return bool(self._GetAsyncKeyState(0x10) & 0x8000)    # VK_SHIFT
            except Exception:
                pass
        return 'shift' in self.down or self._shift_bit

    def _motion(self, e):
        self._note_shift(e, None, None)
        self.mouse = self._pos(e)

    def _click(self, e, b):
        self._note_shift(e, None, None)
        x, y = self._pos(e)
        self.clicks.append((b, x, y))

    def poll_keys(self):
        """Keys that are held or were tapped since the last poll."""
        k = (self.down | self.hits) - self.stale
        self.hits = set()
        del self.typed[:-32]
        return k

    def take_typed(self):
        t, self.typed = self.typed, []
        return t

    def take_clicks(self):
        c, self.clicks = self.clicks, []
        return c

    # ----------------------------------------------------------------- output
    def present(self, buf, palette, level=63):
        if self.want_shot:
            self.want_shot = False
            self.screenshot(buf, palette, level)
        r, g, b = palette.tables(level)
        n = len(self._hdr)
        out = self._out
        out[n::3] = buf.translate(r)
        out[n + 1::3] = buf.translate(g)
        out[n + 2::3] = buf.translate(b)
        if self._rows is not None:
            # repeat game rows per the aspect table, then widen only
            w3 = video.W * 3
            body = memoryview(out)[n:]
            lines = [body[y * w3:(y + 1) * w3] for y in range(video.H)]
            data = b''.join([b'P6 320 %d 255\n' % len(self._rows)] + [lines[y] for y in self._rows])
            img = tk.PhotoImage(data=data, format='PPM')
            if self.scale > 1:
                img = img.zoom(self.scale, 1)
        else:
            img = tk.PhotoImage(data=bytes(out), format='PPM')
            if self.scale > 1:
                img = img.zoom(self.scale)
        self.label.configure(image=img)
        self._img = img

    def pump(self):
        try:
            self.root.update()
        except tk.TclError:
            self.closed = True


class Clock:
    """The original's PIT-driven counters, derived from wall-clock time."""
    def __init__(self):
        self.t0 = time.perf_counter()
        self._last = {}

    def now(self):
        return time.perf_counter() - self.t0

    def count(self, hz):
        """Total ticks of a `hz` counter since start."""
        return int(self.now() * hz)
