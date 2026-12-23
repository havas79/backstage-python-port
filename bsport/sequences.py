"""Full-screen parts of the program: the startup logos and credits (F052DA),
the title menu (F04CDF) with its help pages and the name entry, the
interludes after the first and third task (F04BC9/F04C54), the ending
(F044FC) and the "leave the game" screen (F048EF), plus save/load
(F0A3CC/F0A224) and the main loop (004D:0004).

All of these draw straight into the 320x200 screen buffer; `yield` shows a
frame, as everywhere else.
"""
import os
import struct

from bslib import rib
from .dialog import Font
from .video import Sprite
from .engine import SAVE_BLINK_FRAMES

SAVE_NAME = 'STAGE.SAV'


class _LCG:
    """179C:000A/0028 - the random generator used to scramble saves."""
    def __init__(self, seed):
        self.s = seed & 0xFFFFFFFF

    def rnd(self, lo, hi):
        self.s = (self.s * 0x19660D + 0x36191149) & 0xFFFFFFFF
        lo &= 0xFFFF
        hi &= 0xFFFF
        if lo >= hi:
            return lo
        return (self.s >> 16) % (hi - lo + 1) + lo


def _s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


class Sequences:
    _load_path = None

    # ================================================================ helpers
    def init_sequences(self):
        g = self.g
        self.base_pal = self.pal.copy()
        e = g.entries('BIGFNT.DAT')
        self.bigfont = [Font(e[0]), Font(e[1])]
        self.bigfont_pal = e[2]
        self.text_font = self.font            # CMBFNT, colour = base
        self.skip_intro = False

    def restore_palette(self):
        self.pal = self.base_pal.copy()
        self.pal._tables = None

    def keys_hit(self):
        """Keys pressed since the last call: game keys by name, any other key
        as 'other', a mouse click as 'enter'. Consumes everything queued."""
        d = self.disp
        if d is None:
            return set()
        k = set(d.hits)
        d.poll_keys()
        if hasattr(d, 'take_typed') and d.take_typed() and not k:
            k.add('other')
        if hasattr(d, 'take_clicks') and d.take_clicks():
            k.add('enter')
        return k

    def hover(self, rects):
        """Index of the rectangle under the mouse - only when the mouse has
        moved, so a resting pointer does not fight the arrow keys."""
        pos = getattr(self.disp, 'mouse', None)
        if pos == getattr(self, '_last_mouse', None):
            return None
        self._last_mouse = pos
        if pos:
            for i, (x, y, w, h) in enumerate(rects):
                if x <= pos[0] < x + w and y <= pos[1] < y + h:
                    return i
        return None

    def typed(self):
        if self.disp is None or not hasattr(self.disp, 'take_typed'):
            return []
        return self.disp.take_typed()

    def picture(self, ents, i):
        return Sprite.from_data(ents[i])

    def show(self, spr, pal_chunk=None, dy=0):
        s = self.screen
        s.clear(0)
        if spr is not None:
            s.blit(spr, 0, dy)
        if pal_chunk is not None:
            self.pal.set_chunk(pal_chunk)

    def pal_fade(self, frm, to, step):
        """044F:1284 - palette fade, levels 0..0x100, `step` per retrace."""
        lvl = frm
        while True:
            self.fade = max(0, min(63, lvl * 63 // 0x100))
            yield
            if lvl == to:
                break
            lvl = min(to, lvl + step) if to > frm else max(to, lvl - step)
        self.flush_keys()

    def wait(self, ticks=None):
        """037E:00FE - wait for a key (or `ticks` of the 100 Hz counter).
        Returns True when a key ended the wait."""
        self.setw(0x2596, 0)
        self.flush_keys()                  # 037E:0021 - flush the keyboard first
        while True:
            yield
            if self.keys_hit():
                return True
            if ticks is not None and self.uw(0x2596) >= ticks:
                return False

    def flush_keys(self):
        if self.disp is not None and hasattr(self.disp, 'flush'):
            self.disp.flush()

    def far_lines(self, ds_off):
        """A null-terminated table of far pointers to strings (text pages)."""
        out = []
        while True:
            off, seg = struct.unpack_from('<HH', self.ds, ds_off)
            if not off and not seg:
                return out
            try:
                out.append(self.g.far_bytes(seg, off, self.ds))
            except ValueError:
                out.append(b'')
            ds_off += 4

    def song_blob(self, name, idx=None):
        try:
            if idx is None:
                return self.g.payload(name)
            return rib.unpack_file(self.g.entries(name)[idx])
        except Exception:
            return None

    def play_song(self, blob, loop=True):
        # remembered even while music is off, so switching it on plays it
        self._want_song = (blob, loop) if blob else None
        if self.mixer and self.music_on and blob:
            self.mixer.play_song(blob, loop)

    def music_fade(self, ms):
        self._want_song = None
        if self.mixer:
            self.mixer.fade_out(ms)

    def music_stop(self):
        self._want_song = None
        if self.mixer:
            self.mixer.stop_song()

    # ---------------------------------------------------------------- Sound / Game menu
    _want_song = None

    def set_music(self, on):
        """Music on/off (the window's Sound menu and the game's Esc menu)."""
        on = 1 if on else 0
        if on == (1 if self.music_on else 0):
            return
        self.music_on = on
        k = 0x1A53 + 4 * on                       # the Esc menu's on/off text (DS:1A5F)
        self.setw(0x1A5F, self.uw(k))
        self.setw(0x1A61, self.uw(k + 2))
        if self.mixer:
            if on and self._want_song:
                self.mixer.play_song(*self._want_song)
            else:
                self.mixer.stop_song()
        self.notify_option('music', bool(on))

    def set_sfx(self, on):
        self.sfx_on = 1 if on else 0

    def set_synth(self, mode):
        """'adlib' or 'digital' (Sound Blaster) arrangement; restarts the song."""
        if self.mixer and mode != self.mixer.mode:
            self.mixer.mode = mode
            if self.music_on and self._want_song:
                self.mixer.play_song(*self._want_song)
            self.prefetch_songs()

    def all_song_blobs(self):
        """Every song the game plays, roughly in the order they are needed."""
        out = [self.song_blob('ADLOGO.DAT', 0), self.song_blob('BSMENU.DAT', 1)]
        try:
            n = len(self.g.entries('ONGAME.DAT'))
        except Exception:
            n = 0
        order = []
        for lv in (1, 10, 7, 3, 4, 2, 12, 11, 6, 5, 8, 9, 0):     # roughly the story's order
            k = self.w(0x1982 + 2 * lv)
            if 0 <= k < n and k not in order:
                order.append(k)
        order += [k for k in range(n) if k not in order]
        out += [self.song_blob('ONGAME.DAT', k) for k in order]
        out.append(self.song_blob('MUSIC2.DAT'))
        try:
            o = self.g.entries('OUTRO2.DAT')[0]
            out.append(rib.unpack_file(o) if o[:4] == b'RIB\0' else o)
        except Exception:
            pass
        return [b for b in out if b]

    def prefetch_songs(self):
        """Render the Sound Blaster arrangement of every song ahead, in memory."""
        if self.mixer and self.mixer.mode == 'digital' and hasattr(self.mixer, 'prefetch'):
            self.mixer.prefetch(self.all_song_blobs())

    def set_debug(self, on):
        self.debug = 1 if on else 0
        if not on and self._f3_fast:              # leave the debug fast walk too
            self.toggle_fast_walk()

    def notify_option(self, name, value):
        d = self.disp
        if d is not None and hasattr(d, 'set_option'):
            d.set_option(name, value)

    # ---------------------------------------------------------------- text
    def draw_page(self, lines, y0=None, font=None):
        """044F:16E3 - centred block of lines with a black outline. Each line
        starts with an alignment code: c centred, f justified, u left."""
        f = font or self.text_font
        lh = f.height + 2
        h = sum(lh if ln else lh >> 1 for ln in lines)
        if y0 is None:
            y0 = (200 - h) >> 1
        widths = [f.text_width(ln[1:]) if ln else 0 for ln in lines]
        bw = max(widths or [0])
        left = (320 - bw) >> 1 if bw < 320 else 0
        for colour, offs in ((0, [(dx, dy) for dx in (0, 1, 2) for dy in (-1, 0, 1)]),
                             (2, [(1, 0)])):
            for dx, dy in offs:
                y = y0
                flip = False
                for ln, w in zip(lines, widths):
                    if not ln:
                        y += lh >> 1
                        continue
                    self._draw_aligned(f, left + dx, y + dy, ln, w, bw, colour, flip)
                    flip = not flip
                    y += lh

    def _draw_aligned(self, f, x, y, ln, w, bw, colour, flip):
        """037E:05CA"""
        code, text = ln[:1], ln[1:]
        s = self.screen
        if w >= bw or code == b'u':
            f.draw_text(s, x, y, text, colour)
        elif code in (b'c', b'C'):
            f.draw_text(s, x + ((bw - w) >> 1), y, text, colour)
        elif code in (b'f', b'F'):
            extra = bw - w
            gaps = [i for i, c in enumerate(text) if c == 0x20]
            add = {}
            order = gaps if not flip else gaps[::-1]
            while extra > 0 and order:
                for i in order:
                    if extra <= 0:
                        break
                    d = 2 if extra > 1 else 1
                    add[i] = add.get(i, 0) + d
                    extra -= d
            for i, c in enumerate(text):
                f.draw_char(s, x, y, c, colour)
                cw = f.width(c)
                if cw:
                    x += cw + f.spacing
                x += add.get(i, 0)

    def draw_centred(self, y, text, font=None):
        """044F:17B2 - one centred line with an outline."""
        f = font or self.text_font
        w = f.text_width(text)
        x = 0xA0 - (w >> 1)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                f.draw_text(self.screen, x + dx, y + dy, text, 0)
        f.draw_text(self.screen, x, y, text, 2)

    # ================================================================ startup
    def intro(self):
        """F052DA - two logos, then the credits."""
        ad = self.g.entries('ADLOGO.DAT')
        self.fade = 0
        self.show(self.picture(ad, 1), ad[2])
        yield from self.pal_fade(0, 0x100, 2)
        if (yield from self.wait(0x12C)):
            return
        yield from self.pal_fade(0x100, 0, 2)
        self.play_song(self.song_blob('ADLOGO.DAT', 0))
        self.show(self.picture(ad, 3), ad[4])
        yield from self.pal_fade(0, 0x100, 2)
        if (yield from self.wait(0x1F4)):
            return
        yield from self.pal_fade(0x100, 0, 2)
        yield from self.credits()

    def credits(self):
        """044F:0F8B - BIGFNT credits scrolling up with cycling colours."""
        styles = {0x23: (0xC0, 1, 0x16), 0x25: (0xC6, 1, 0x16), 0x2A: (0xC6, 0, 0xD),
                  0x3F: (0xCC, 0, 0xF), 0x5E: (0xD8, 1, 0x16)}
        lines = self.far_lines(0x89D)
        items = []
        y = 0xC8
        for ln in lines:
            st = styles.get(ln[0] if ln else 0)
            if st:
                items.append((y, ln[1:], st[0], self.bigfont[st[1]]))
                y += st[2]
            else:
                y += 0xF
        end = min(y, 0x26A)
        tall = self.screen.__class__(320, end + 200)
        for yy, text, col, f in items:
            w = f.text_width(text)
            f.draw_text(tall, (320 - w) >> 1, yy, text, col)
        self.pal.set_chunk(self.bigfont_pal)
        ramp1 = [self.pal.vga[0xC0 + i] for i in range(6)] * 2
        ramp2 = [self.pal.vga[0xC6 + i] for i in range(6)] * 2
        self.fade = 63
        self.setw(0x2596, 0)
        k1 = k2 = 0
        pos = 0
        while pos < end:
            self.screen.copy_from(tall, 0, pos, 320, 200, 0, 0)
            yield
            pos += 1
            if self.keys_hit():
                break
            if self.uw(0x2596) >= 0xA:
                self.setw(0x2596, 0)
                self.pal.set_range(0xC0, ramp1[k1:k1 + 6])
                self.pal.set_range(0xC6, ramp2[k2:k2 + 6])
                k1 = (k1 + 1) % 6
                k2 = (k2 + 1) % 6
        self.screen.clear(0)
        yield

    # ================================================================ title menu
    def main_menu(self):
        """F04CDF - returns 0 new game, 1 continue, 3 quit (2 = help, handled here)."""
        bs = self.g.entries('BSMENU.DAT')
        bg = self.picture(bs, 2)
        buttons = [self.picture(bs, 4 + i) for i in range(4)]
        ys = [self.w(0x19FE + 2 * i) for i in range(4)]
        thump = bs[0]
        self.restore_palette()
        self.fade = 0
        yield
        self.pal.set_chunk(bs[3])
        self.fade = 63
        yield from self.menu_drop(bg, thump)
        self.play_song(self.song_blob('BSMENU.DAT', 1))
        sel = 0

        def draw():
            self.show(bg)
            self.screen.blit(buttons[sel], 0x59, ys[sel])
        draw()
        yield
        rects = [(0x59, y, 153, 17) for y in ys]
        self._last_mouse = getattr(self.disp, 'mouse', None)
        self.flush_keys()
        while True:
            yield
            lp = self.menu_request()
            if lp:
                self._load_path = lp
                self.music_fade(0x9C4)
                yield from self.pal_fade(0x100, 0, 2)
                return 1
            h = self.hover(rects)
            if h is not None and h != sel:
                sel = h
                draw()
            k = self.keys_hit()
            chosen = False
            if k & {'enter', 'space'}:
                chosen = True
            elif 'esc' in k:
                sel, chosen = 3, True
            elif k & {'up', 'left'}:
                sel = (sel - 1) % 4
                draw()
            elif k & {'down', 'right'}:
                sel = (sel + 1) % 4
                draw()
            if not chosen:
                continue
            if sel == 1 and not self.save_exists():
                sel = 0
                draw()
            if sel == 2:
                draw()
                yield from self.help_pages()
                self.pal.set_chunk(bs[3])
                draw()
                yield from self.pal_fade(0, 0x100, 8)
                continue
            draw()
            yield
            if sel == 0:
                yield from self.pal_fade(0x100, 0, 8)
                yield from self.name_entry()
                self.flush_keys()
            else:
                self.flush_keys()
                self.music_fade(2500 if sel == 3 else 0x9C4)
                yield from self.pal_fade(0x100, 0, 2)
            return sel

    def menu_drop(self, bg, thump):
        """044F:1AA1 - the menu falls in from the top and bounces."""
        def frame(off):
            self.show(bg, dy=-off)
            yield

        n = 0x1B
        for i in range(n, 0, -1):            # fall 200 lines, accelerating
            yield from frame(0xC8 * i * i // (n * n))
            if self.keys_hit():
                break
        else:
            h = 0xC8
            for _ in range(11):
                if self.mixer:
                    self.mixer.play_sfx(thump)
                h = h * 3 // 5
                steps = (h >> 3) + 2
                for i in range(1, steps):
                    yield from frame(h * (2 * i * steps - i * i) // (steps * steps))
                for i in range(steps, 0, -1):
                    yield from frame(h * (2 * i * steps - i * i) // (steps * steps) if i < steps else h)
                if h <= 1 or self.keys_hit():
                    break
        yield from frame(0)

    def help_pages(self):
        """The three help pages of the title menu (DS:0849)."""
        bg_e = self.g.entries('BACKGR.DAT')
        bg = self.picture(bg_e, 0)
        yield from self.pal_fade(0x100, 0, 8)
        k = 0
        while True:
            off, seg = struct.unpack_from('<HH', self.ds, 0x849 + 4 * k)
            if not off:
                break
            self.show(bg, bg_e[1])
            self.draw_page(self.far_lines(off))
            if k == 0:
                yield from self.pal_fade(0, 0x100, 8)
            yield from self.wait()
            k += 1
        yield from self.pal_fade(0x100, 0, 8)

    def name_entry(self):
        """044F:0BB4 - type the player's name (up to 16 characters)."""
        bg_e = self.g.entries('BACKGR.DAT')
        bg = self.picture(bg_e, 0)
        prompt = self.g.far_bytes(self.g.dgroup, 0x774, self.ds)
        name = bytearray()

        def draw():
            self.show(bg, bg_e[1])
            self.draw_centred(0x50, prompt)
            self.draw_centred(0x64, bytes(name) + b'_')
        draw()
        yield from self.pal_fade(0, 0x100, 8)
        self.flush_keys()
        while True:
            yield
            if self.disp is not None:
                self.disp.poll_keys()
            for keysym, ch in self.typed():
                if keysym in ('Return', 'KP_Enter'):
                    if name:
                        self.ds[0x1A1E:0x1A1E + 0x11] = bytes(0x11)
                        self.ds[0x1A1E:0x1A1E + len(name)] = name
                        self.music_fade(1500)
                        yield from self.pal_fade(0x100, 0, 8)
                        return
                elif keysym == 'BackSpace':
                    if name:
                        name.pop()
                else:
                    try:
                        b = ch.encode('cp437')
                    except (UnicodeEncodeError, AttributeError):
                        continue
                    if len(b) == 1 and b[0] >= 0x20 and self.text_font.width(b[0]) and len(name) < 0x10:
                        name += b
                draw()

    # ================================================================ interludes and endings
    def picture_page(self, fname):
        """044F:1838 - a picture file: fade in, wait for a key, fade out."""
        e = self.g.entries(fname)
        self.show(self.picture(e, 0), e[1])
        yield from self.pal_fade(0, 0x100, 8)
        yield from self.wait()
        yield from self.pal_fade(0x100, 0, 8)

    def text_page(self, bg, bgpal, ds_off):
        """044F:18AB"""
        self.show(bg, bgpal)
        self.draw_page(self.far_lines(ds_off))
        yield from self.pal_fade(0, 0x100, 8)
        yield from self.wait()
        yield from self.pal_fade(0x100, 0, 8)

    def adverts(self, bg_e):
        """044F:1915 - the LIVECLUB CD and video pages."""
        bg = self.picture(bg_e, 0)
        yield from self.picture_page('CDPICT.DAT')
        yield from self.text_page(bg, bg_e[1], 0x710)
        yield from self.picture_page('VDPICT.DAT')
        yield from self.text_page(bg, bg_e[1], 0x73C)
        yield from self.text_page(bg, bg_e[1], 0x684)
        yield from self.text_page(bg, bg_e[1], 0x6C8)
        self.music_fade(1000)

    def interlude(self, which):
        """F04BC9 / F04C54 - after the first and third solved task."""
        yield from self.pal_fade(0x100, 0, 0x20)
        self.play_song(self.song_blob('MUSIC2.DAT'))
        yield from self.picture_page('SOLVE1.DAT' if which == 1 else 'SOLVE3.DAT')
        yield from self.adverts(self.g.entries('BACKGR.DAT'))
        self.music_stop()
        self.restore_palette()

    def ending(self):
        """F044FC - the radio show, the concert and the final pictures."""
        yield from self.pal_fade(0x100, 0, 0x100)
        e = self.g.entries('OUTRO1.DAT')
        self.show(self.picture(e, 0), e[1])
        yield from self.pal_fade(0, 0x100, 8)
        yield from self.wait(0x1F4)
        yield from self.pal_fade(0x100, 0, 8)
        o = self.g.entries('OUTRO2.DAT')
        bg = self.picture(o, 1)
        spr = [Sprite.from_data(x) for x in o]
        self.show(bg, o[2])
        xs = [self.w(0x1A0C + 2 * i) for i in range(4)]
        ys = [self.w(0x1A14 + 2 * i) for i in range(4)]
        self.play_song(rib.unpack_file(o[0]) if o[0][:4] == b'RIB\0' else o[0])
        frame = 0
        flash = None
        self.setw(0x2590, 0x16)
        self.setw(0x2592, 0x28)
        self.setw(0x2598, 0)
        lvl = 0
        while True:
            if self.uw(0x2590) >= 0x16:
                self.setw(0x2590, 0)
                frame = (frame + 1) % 7
            if self.uw(0x2592) >= 0x28:
                self.setw(0x2592, self.random(0, 0xA))
                flash = spr[0x1F + self.random(0, 5)]
            self.show(bg)
            for i in range(4):
                self.screen.blit(spr[3 + i * 7 + frame], xs[i], ys[i])
            if flash is not None:
                self.screen.blit(flash, 0x20, 0x9E)
            if lvl <= 0x100:
                self.fade = lvl * 63 // 0x100
                lvl += 1
            yield
            if self.uw(0x2598) >= 0xC8 and self.keys_hit():
                break
        self.music_fade(3000)
        yield from self.pal_fade(0x100, 0, 8)
        self.music_stop()
        self.play_song(self.song_blob('MUSIC2.DAT'))
        for f in ('OUTRO4.DAT', 'OUTRO5.DAT', 'OUTRO6.DAT'):
            yield from self.picture_page(f)
        self.music_fade(1000)
        self.restore_palette()

    def escape_screen(self):
        """F048EF - leaving the game: three buttons, the middle one selected."""
        yield from self.pal_fade(0x100, 0, 0x100)
        self.play_song(self.song_blob('MUSIC2.DAT'))
        e = self.g.entries('ESCAPE.DAT')
        bg = self.picture(e, 0)
        btn = [self.picture(e, 2 + i) for i in range(3)]
        xs = [self.w(0x1A06 + 2 * i) for i in range(3)]
        sel = 1

        def draw():
            self.show(bg, e[1])
            self.screen.blit(btn[sel], xs[sel], 0xA8)
        draw()
        yield from self.pal_fade(0, 0x100, 8)
        rects = [(xs[i], 0xA8, btn[i].w, btn[i].h) for i in range(3)]
        self._last_mouse = getattr(self.disp, 'mouse', None)
        self.flush_keys()
        while True:
            yield
            h = self.hover(rects)
            if h is not None and h != sel:
                sel = h
                draw()
            k = self.keys_hit()
            if k & {'enter', 'space'}:
                break
            if 'esc' in k:
                sel = 0
                break
            if k & {'left', 'up'}:
                sel = (sel - 1) % 3
                draw()
            elif k & {'right', 'down'}:
                sel = (sel + 1) % 3
                draw()
        if sel == 1:
            yield from self.pal_fade(0x100, 0, 4)
            yield from self.adverts(self.g.entries('BACKGR.DAT'))
        self.music_fade(2500)
        yield from self.pal_fade(0x100, 0, 4)

    # ================================================================ saving
    def save_path(self):
        return os.path.join(self.g.root, SAVE_NAME)

    def save_exists(self):
        return os.path.exists(self.save_path())

    def save_game(self, path=None):
        """F0A3CC - STAGE.SAV, byte compatible with the original."""
        import time
        rec = bytearray(0x7C)
        struct.pack_into('<H', rec, 0, 0x434C)
        seed = int(time.time() * 18.2) & 0xFFFFFFFF
        struct.pack_into('<I', rec, 2, seed)
        rec[0x0C:0x1D] = self.ds[0x1A1E:0x1A1E + 0x11]
        rec[0x1D:0x3D] = self.ds[0x260C:0x260C + 0x20]
        rec[0x3D:0x5F] = self.ds[0x2678:0x2678 + 0x22]
        rec[0x5F:0x79] = self.ds[0x2640:0x2640 + 0x1A]
        struct.pack_into('<H', rec, 0x79, self.level)
        rng = _LCG(seed)
        total = _s16(rng.rnd(1, -2))
        x = rng.rnd(1, -2)
        for i in range(0x37):
            o = 0x0C + 2 * i
            wv = struct.unpack_from('<H', rec, o)[0]
            total += _s16(wv)
            x ^= wv
            struct.pack_into('<H', rec, o, wv ^ rng.rnd(1, -2))
        struct.pack_into('<iH', rec, 6, total, x & 0xFFFF)
        try:
            with open(path or self.save_path(), 'wb') as f:
                f.write(bytes(rec))
            return True
        except OSError as ex:
            self.log('cannot save: %s' % ex)
            return False

    def load_game(self, path=None):
        """F0A224(1)"""
        rec = self.read_save(path)
        if rec is None:
            return False
        self.level = struct.unpack_from('<H', rec, 0x79)[0]
        self.door = 0xFFFE
        self.ds[0x2678:0x2678 + 0x22] = rec[0x3D:0x5F]
        self.ds[0x2640:0x2640 + 0x1A] = rec[0x5F:0x79]
        self.ds[0x260C:0x260C + 0x20] = rec[0x1D:0x3D]
        self.ds[0x1A1E:0x1A1E + 0x11] = rec[0x0C:0x1D]
        self.mirror = 0
        self.facing = 2
        self.pframe = 0
        return True

    def read_save(self, path=None):
        """Decoded save record, or None (also checks the original's checksums)."""
        try:
            with open(path or self.save_path(), 'rb') as f:
                rec = bytearray(f.read())
        except OSError:
            return None
        if len(rec) != 0x7C:
            return None
        seed = struct.unpack_from('<I', rec, 2)[0]
        rng = _LCG(seed)
        total = _s16(rng.rnd(1, -2))
        x = rng.rnd(1, -2)
        for i in range(0x37):
            o = 0x0C + 2 * i
            wv = struct.unpack_from('<H', rec, o)[0] ^ rng.rnd(1, -2)
            struct.pack_into('<H', rec, o, wv)
            total += _s16(wv)
            x ^= wv
        st, sx = struct.unpack_from('<iH', rec, 6)
        lvl = struct.unpack_from('<H', rec, 0x79)[0]
        if rec[:2] != b'LC' or st != total or sx != (x & 0xFFFF) or lvl > 12:
            return None
        return rec

    # ---------------------------------------------------------------- Game menu (window)
    def window_request(self):
        r = getattr(self.disp, 'request', None)
        return r

    def notify(self, text, error=False):
        if self.disp is not None and hasattr(self.disp, 'message'):
            self.disp.message(text, error)
        else:
            self.log(text)

    def game_menu_hook(self):
        """Save/Load from the window's Game menu while a room is running.
        Saving waits until the player stands idle (as the in-game menu
        does); loading ends the room cleanly and restarts in the save."""
        r = self.window_request()
        if not r or self.exit_state:
            return
        kind, path = r
        if kind == 'save':
            if self.pstate != 0 or self.dlg or self.demo_on or self.dl_pending:
                return                                  # try again next frame
            self.disp.take_request()
            if self.save_game(path):
                self.flash_icon = SAVE_BLINK_FRAMES
            else:
                self.notify('Could not write %s' % path, True)
        else:
            self.disp.take_request()
            if self.read_save(path) is None:
                self.notify('%s is not a valid Backstage save game.' % path, True)
                return
            self._load_path = path
            self.exit_state = 7

    def menu_request(self):
        """In the title menu: Load starts the chosen save, Save is refused."""
        r = self.window_request()
        if not r:
            return None
        self.disp.take_request()
        kind, path = r
        if kind == 'save':
            self.notify('There is no game in progress to save.')
            return None
        if self.read_save(path) is None:
            self.notify('%s is not a valid Backstage save game.' % path, True)
            return None
        return path

    # ================================================================ main loop
    def program(self, start_level=None, skip_intro=False):
        """004D:0004 - intro, title menu, the game, the endings."""
        if start_level is None and not skip_intro:
            yield from self.intro()
        while True:
            if start_level is None:
                d = yield from self.main_menu()
                if d == 3:
                    break
                self.music_stop()
                lp, self._load_path = self._load_path, None
                if d == 1 and self.load_game(lp):
                    pass
                else:
                    self.new_game()
            else:
                self.new_game()
                self.level = start_level
                self.door = 0xFFFF
                self.setb(0x2612, 4)
                start_level = None
            self.restore_palette()
            self.fade = 63
            self.panel_init()
            self.flush_keys()
            self.inp_mask = 0          # keys still held from the menu need a release first
            while True:
                yield from self.handler()
                st = self.exit_state
                if st == 5 or st == 6:
                    yield from self.interlude(1 if st == 5 else 3)
                    self.fade = 63
                    self.panel_init()
                    self.door = 0xFFFE
                    self.exit_state = 0
                elif st == 4:
                    yield from self.ending()
                    self.exit_state = 1
                elif st == 7:                     # quick load (F9) / Game menu load
                    self.dl_reset_all()
                    lp, self._load_path = self._load_path, None
                    if self.load_game(lp):
                        self.panel_init()
                    self.exit_state = 0
                if self.exit_state == 1:
                    break
            self.music_stop()
            self.dl_reset_all()
        if self.b(0x2620) > 0:
            yield from self.escape_screen()
