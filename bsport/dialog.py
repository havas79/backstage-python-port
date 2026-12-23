"""Speech bubbles, dialogue trees, the choice menu and the inventory panel.

The original runs dialogue asynchronously: starting a conversation only arms
it (08FB:0AD8/0B81/0C1E), and three hooks drive it every frame:
F09647 (input, before the player moves), F09731 (timing, after) and F09A67
(drawing, from the scene composer). The same structure is kept here.

Dialogue blocks are 'II' structures (bslib.dialog). Node types:
0 = player choice (options are the previous node's list),
1 = player speaks (or a centred system text in menu mode),
2 = the other character speaks. A node's param is reported to the
conversation's callback as DS:2638 with event 4 when the node is left.
Callback events: 1 NPC page shown, 2 player page shown, 3 menu shown,
4 node param, 5 conversation over.
"""
import struct

from bslib import dialog as bdialog
from bslib import gfx
from . import data as gdata
from .video import Sprite, SCENE_H

# colour tables in segment 18B7 (style pointers 18B7:0000/0006/000C/000F)
_STYLES = bytes.fromhex('fbf6f8f8f4f8fcf6f8f8f4f8f9f6f8faf6f8')
ST_MENU, ST_SYS, ST_PLAYER, ST_NPC = 0, 6, 0xC, 0xF
SKIN_PLAYER, SKIN_NPC, SKIN_TALKMENU, SKIN_SYS = 0, 1, 2, 3
MENU_WRAP = 0x118        # DS:1BB4 menu text width
MENU_LINE_H = 0xC        # DS:1BB6
MENU_MAX = 0x10          # DS:1BAC


class Font:
    """A game font. Glyph pixels are added to a base colour: CMBFNT glyphs
    are all 0 (one colour), BIGFNT glyphs use 0-5 (a colour ramp)."""
    def __init__(self, data):
        f = gfx.parse_font(data)
        self.first = f.first
        self.height = f.height          # line height (descriptor +2)
        self.spacing = 1                # descriptor +5
        self.widths = {}
        self.runs = {}
        self._coloured = {}
        for i, g in enumerate(f.glyphs):
            c = f.first + i
            if g is None:
                continue
            self.widths[c] = g.w
            rr = []
            for y in range(g.h):
                row = g.pixels[y * g.w:(y + 1) * g.w]
                x = 0
                while x < g.w:
                    if row[x] < 0:
                        x += 1
                        continue
                    s = x
                    while x < g.w and row[x] >= 0:
                        x += 1
                    rr.append((s, y, bytes(row[s:x])))
            self.runs[c] = rr

    def width(self, c):
        return self.widths.get(c, 0)

    def measure(self, text, pos=0, maxlen=-1):
        """068D:019E - (chars consumed, pixel width) of one line."""
        w = n = 0
        sp = 0
        i = pos
        L = len(text)
        while maxlen != 0 and i < L:
            c = text[i]
            if c > 0x1F:
                i += 1
                n += 1
                cw = self.width(c)
                if cw:
                    w += cw + self.spacing
                    sp = self.spacing
                maxlen -= 1
            elif c == 1 and (maxlen < 0 or maxlen >= 2):   # unsigned in the original (068D:01E4)
                i += 2
                n += 2
                maxlen -= 2
            else:
                break
        return n, w - sp

    def text_width(self, text):
        """0230:1467"""
        return self.measure(text)[1]

    def _glyph(self, c, colour):
        k = (c, colour)
        g = self._coloured.get(k)
        if g is None:
            rr = self.runs.get(c)
            if rr is None:
                return None
            g = [(sx, sy, bytes((p + colour) & 0xFF for p in b)) for sx, sy, b in rr]
            self._coloured[k] = g
        return g

    def draw_char(self, surf, x, y, c, colour, clip=None):
        rr = self._glyph(c, colour)
        if not rr:
            return
        cx0, cy0, cx1, cy1 = clip or (0, 0, surf.w, surf.h)
        buf, pitch = surf.buf, surf.w
        for sx, sy, b in rr:
            yy = y + sy
            if yy < cy0 or yy >= cy1:
                continue
            a = x + sx
            e = a + len(b)
            if a < cx0:
                b = b[cx0 - a:]
                a = cx0
            if e > cx1:
                b = b[:max(0, cx1 - a)]
            if b:
                p = yy * pitch + a
                buf[p:p + len(b)] = b

    def draw_text(self, surf, x, y, text, colour, clip=None):
        """0230:13E9 - a plain string (no control codes)."""
        for c in text:
            if c == 0:
                break
            self.draw_char(surf, x, y, c, colour, clip)
            w = self.width(c)
            if w:
                x += w + self.spacing
        return x


class Dialogue:
    # ================================================================ setup
    def init_dialogue(self):
        g = self.g
        cmb = g.entries('CMBFNT.DAT')
        self.font = Font(cmb[0])
        self.pal.set_chunk(cmb[1])
        self.skins = [[Sprite.from_data(cmb[2 + 9 * k + i]) for i in range(9)] for k in range(4)]
        self.global_blocks = gdata.sprite_group(g.payload('DIALOG.DAT'))
        self._parsed = {}
        self.dl_reset_all()
        self.panel_init()

    def dl_reset_all(self):
        self.dl_block = None          # DS:2738 (parsed nodes) / None
        self.dl_cur = None            # DS:2730
        self.dl_next = None           # DS:272C
        self.dl_list = None           # DS:2734
        self.dl_cb = None             # DS:2720
        self.dl_pending = 0           # DS:2764
        self.dl_mode = 0              # DS:2770
        self.dl_timeout = 0           # DS:276E
        self.dl_pause = 0             # DS:276C
        self.dl_presses = 0           # DS:2714
        self.dl_prev_inp = 0          # DS:2716
        self.dl_choice = 0            # DS:2760
        self.dl_text = b''            # DS:2634 buffer
        self.dl_pos = 0               # DS:2724
        self.npc_anchor = (0, 0)      # DS:2754/2752
        self.pl_anchor = (0, 0)       # DS:2768/2766
        self.anchor = (0, 0)          # DS:275C/2758
        self.bubble = None            # DS:273C
        self.menu = None              # DS:1BAC
        self.menu_skin = SKIN_SYS     # DS:2718
        self.bubble_skin = SKIN_PLAYER
        self.style = ST_PLAYER

    def block_nodes(self, blk):
        """F08FC7: blk >= 0 is DIALOG.DAT, blk < 0 the level's block -blk-1."""
        key = (self.level_loaded if blk < 0 else None, blk)
        if key not in self._parsed:
            if blk < 0:
                src = gdata.sprite_group(self.dialog_blob)[-blk - 1]
            else:
                src = self.global_blocks[blk]
            self._parsed[key] = bdialog.parse(src)
        return self._parsed[key]

    def dl_var(self, n):
        """Dialogue variable table DS:1A5B (far pointers)."""
        off, seg = struct.unpack_from('<HH', self.ds, 0x1A5B + 4 * n)
        try:
            return self.g.far_bytes(seg, off, self.ds)
        except ValueError:
            return b''

    def expand(self, text):
        """068D:002B - substitute 02 xx variables (01 xx codes are kept)."""
        out = bytearray()
        i = 0
        while i < len(text):
            c = text[i]
            if c == 0:
                break
            if c == 1 and i + 1 < len(text):
                out += text[i:i + 2]
                i += 2
            elif c == 2 and i + 1 < len(text):
                out += self.dl_var(text[i + 1])
                i += 2
            else:
                out.append(c)
                i += 1
        return bytes(out[:0x1000])

    # ================================================================ starting
    def _player_anchor_x(self):
        f = self.facing
        if f == 1:
            return self.px + (self.pw << 1)
        if f == 3:
            return self.px - self.pw
        return self.px + (self.pw >> 1)

    def _dl_start(self, blk, mode, cb, menu_skin):
        self.dl_block = self.block_nodes(blk)
        if self.dlg == 0:
            self.dlg = 2
        self.dl_cb = cb
        self.dl_next = 0
        self.dl_pending = mode
        self.pl_anchor = (self._player_anchor_x(), self.py)
        self.menu_skin = menu_skin
        self.dl_timeout = 0

    def talk(self, blk, x, y, cb=None):
        """08FB:0AD8 - conversation with a character anchored at (x, y)."""
        self.npc_anchor = (x, y)
        self._dl_start(blk, 1, cb, SKIN_TALKMENU)

    def system_dialog(self, blk, cb=None):
        """08FB:0B81 - centred system dialogue (help, menu)."""
        self._dl_start(blk, 4, cb, SKIN_SYS)

    def describe(self, blk):
        """08FB:0C1E - item description while browsing the inventory."""
        self._dl_start(blk, 6, None, SKIN_SYS)

    def dl_stop(self):
        """08FB:0D0F"""
        self.dl_pending = 0
        self.dl_timeout = 0

    def npc_say(self, blk, facing=-1, rec=0, cb=None, *_):
        cb = cb if callable(cb) else None
        """F0A111: talk to record `rec`; the player turns to `facing`."""
        if facing >= 0:
            self.set_facing(facing)
        a = self.rec(rec)
        x, y, w = self.w(a + 2), self.w(a + 4), self.w(a + 6)
        if facing == 3:
            ax = x + w
        elif facing == 1:
            ax = x
        else:
            ax = x + (w >> 1)
        self.talk(blk, ax, y, cb)
        return iter(())

    def player_say(self, blk, facing=-1, cb=None, *_):
        """F0A0DD: the player says something."""
        cb = cb if callable(cb) else None
        if facing >= 0:
            self.set_facing(facing)
        self.talk(blk, self.px + (self.pw >> 1), self.py, cb)
        return iter(())

    def dl_callback(self, ev):
        if self.dl_cb:
            r = self.dl_cb(ev)
            if hasattr(r, '__next__'):
                self.dl_deferred.append(r)

    dl_deferred = ()

    # ================================================================ paging
    def dl_page(self):
        """F0906B - lay out the next page of the text buffer."""
        self.setw(0x258E, 0)
        self.dl_pause = 0
        t, p = self.dl_text, self.dl_pos
        if p >= len(t) or t[p] == 0:
            return 0
        if t[p] == 0x0D:
            p += 1
            self.dl_pos = p
            if p >= len(t) or t[p] == 0:
                return 0
            self.dl_pause = 1
            self.dl_timeout = 0xB4
            return 1
        b = self.layout_bubble(t, p, self.anchor[0], self.anchor[1])
        cam = self.cam_target                      # F0601C
        if b['x'] < cam:
            b['x'] = cam
        elif b['x'] + b['w'] > cam + 320:
            b['x'] = cam + 320 - b['w']
        if b['y'] < 0:
            b['y'] = 0
        elif b['y'] + b['h'] > SCENE_H:
            b['y'] = SCENE_H - b['h']
        self.bubble = b
        n = self._page_len(t, p)
        if self.dl_mode < 3:
            to = b['chars'] * 10 + (n * 3 >> 3) + 0xB4
            self.dl_timeout = int(min(to, 0x708) * getattr(self, 'text_speed', 1.0))
        else:
            self.dl_timeout = 0x7FFF
        p += n
        if p < len(t) and t[p] == 0x0D:
            p += 1
        self.dl_pos = p
        return n

    def _page_len(self, t, p):
        """08FB:0084"""
        si = -1
        while True:
            n, _ = self.font.measure(t, p)
            p += n
            si += n + 1
            c = t[p] if p < len(t) else 0
            p += 1
            if c != 0x0A:
                return si

    def layout_bubble(self, t, p, ax, ay):
        """0601:0103"""
        f = self.font
        w = h = 0
        chars = 0
        lines = []
        while True:
            n, lw = f.measure(t, p)
            lines.append((p, n))
            p += n
            chars += n
            h += f.height
            w = max(w, lw)
            chars += 1
            c = t[p] if p < len(t) else 0
            p += 1
            if c != 0x0A:
                break
        W = (w + 0x17) & ~7
        H = (h + 0x13) & ~7
        b = {'w': W, 'h': H, 'padx': (W - w) >> 1, 'pady': (H - h) >> 1,
             'lines': lines, 'text': t, 'style': self.style, 'skin': self.bubble_skin,
             'chars': chars - 1}
        if (H + 8 > ay or ay <= 0x30) and ay <= 0x58:
            b['y'] = ay + 0x28
        else:
            b['y'] = ay - H - 4
        b['x'] = ax - (W >> 1)
        return b

    # ================================================================ node walker
    def dl_advance(self):
        """F09154 - walk the tree until something is shown; returns the mode."""
        shown = False
        nodes = self.dl_block
        while not shown:
            cur = self.dl_cur
            if cur is not None and nodes and nodes[cur]['param']:
                self.misc = nodes[cur]['param']
                self.dl_callback(4)
            self.dl_cur = self.dl_next
            if self.dl_cur is None or not nodes:
                return 0
            node = nodes[self.dl_cur]
            lst = node['list']
            text = node['text']
            if text is not None or node['type'] == 0:
                t = node['type']
                if t == 2 and self.dl_mode >= 4:
                    t = 1
                if t == 0:
                    if self.dl_list is None:
                        self.dl_block = None
                        return 0
                    if len(self.dl_list) > 1:
                        self.build_menu([nodes[k]['text'] or b'' for k in self.dl_list])
                        self.dl_callback(3)
                        return self.dl_mode
                    t = 1
                if t == 1:
                    self.dl_text = self.expand(text or b'')
                    if self.dl_mode in (4, 5):
                        self.style, self.bubble_skin, self.dl_mode = ST_SYS, SKIN_SYS, 4
                        self.anchor = (self.cam_target + 0xA0, 0)
                    else:
                        if self.dl_mode != 6:
                            self.dl_mode = 1
                        self.style, self.bubble_skin = ST_PLAYER, SKIN_PLAYER
                        ax = self._player_anchor_x()
                        self.anchor = (ax, self.py)
                    self.dl_pos = 0
                    if self.dl_page():
                        self.dl_callback(2)
                        shown = True
                elif t == 2:
                    self.dl_text = self.expand(text)
                    self.style, self.bubble_skin = ST_NPC, SKIN_NPC
                    self.dl_mode = 2
                    self.anchor = self.npc_anchor
                    self.dl_pos = 0
                    if self.dl_page():
                        self.dl_callback(1)
                        shown = True
            self.dl_list = lst
            if lst:
                self.dl_next = lst[0]
            else:
                self.dl_next = None
        return self.dl_mode

    def build_menu(self, texts):
        f = self.font
        lines = []
        for k, raw in enumerate(texts):
            s = self.expand(raw)
            s = _normalise(s)
            while s and len(lines) < MENU_MAX:
                n = _fit(f, s, MENU_WRAP)
                if n <= 0:
                    n = len(s)
                lines.append((k + 1, s[:n]))
                s = s[n:]
                if s[:1] == b' ':
                    s = s[1:]
        mode = 5 if self.dl_mode >= 4 else 3
        self.dl_mode = mode
        self.dl_choice = 0
        if mode == 5:
            style, ax, ay = ST_SYS, self.cam_target + 0xA0, 0
        else:
            style, ax, ay = ST_MENU, self._player_anchor_x(), self.py
        w = max([f.measure(t)[1] for _, t in lines] or [0])
        h = len(lines) * MENU_LINE_H
        W = (w + 0x17) & ~7
        H = (h + 0x17) & ~7
        m = {'lines': lines, 'count': len(texts), 'sel': 1, 'w': W, 'h': H,
             'padx': (W - w) >> 1, 'pady': (H - h) >> 1, 'style': style}
        if (H + 8 > ay or ay <= 0x30) and ay <= 0x58:
            m['y'] = ay + 0x28
        else:
            m['y'] = ay - H - 4
        m['x'] = ax - (W >> 1)
        cam = self.cam_target
        if m['x'] - 8 < cam:
            m['x'] = cam
        elif m['x'] - 8 + W > cam + 320:
            m['x'] = cam + 320 - W
        if m['y'] - 4 < 0:
            m['y'] = 0
        elif m['y'] - 4 + H > SCENE_H:
            m['y'] = SCENE_H - H
        self.menu = m

    def dl_choose(self):
        """F0959D - follow the chosen option."""
        self.setw(0x258E, 0)
        nodes = self.dl_block
        k = self.dl_list[self.dl_choice - 1]
        self.dl_cur = k
        node = nodes[k]
        if node['param']:
            self.misc = node['param']
            self.dl_callback(4)
        if node['list']:
            self.dl_list = node['list']
            self.dl_next = node['list'][0]
            return self.dl_advance()
        self.dl_block = None
        return 0

    def dl_end(self):
        self.dl_mode = 0
        self.dl_pending = 0
        self.dl_cur = self.dl_next = None
        self.dl_timeout = 0
        self.bubble = self.menu = None
        self.dl_callback(5)
        if self.dlg == 2:
            self.dlg = 0

    # ================================================================ hooks
    def ui_hook_pre(self):
        """F09647 - dialogue input (runs after the input is read)."""
        dx = self.dl_prev_inp ^ self.inp
        if dx & 0x300 and not self.inp & 0x300:
            self.dl_presses += 1
        self.dl_prev_inp = self.inp
        m = self.dl_mode
        if m == 0:
            return iter(())
        if m in (1, 2, 4):
            if self.dl_presses > 0:
                self.dl_presses = 0
                if self.uw(0x258E) > 0x1E:
                    self.dl_timeout = 0
        elif m in (3, 5):
            self.inp = self.inp & dx
            mn = self.menu
            if self.dl_presses > 0:
                self.dl_choice = mn['sel']
                self.dl_presses = 0
            elif self.inp & 5:
                mn['sel'] -= 1
                if mn['sel'] <= 0:
                    mn['sel'] = mn['count']
                self.dl_presses = 0
            elif self.inp & 0xA:
                mn['sel'] += 1
                if mn['sel'] > mn['count']:
                    mn['sel'] = 1
                self.dl_presses = 0
            if self.dl_choice:
                p = self.dl_block[self.dl_list[self.dl_choice - 1]]['param']
                if p:
                    self.misc = p
        self.inp = 0
        return iter(())

    def ui_hook_post(self, ticks):
        """F09731 - timeouts, paging and starting armed conversations."""
        self.dl_deferred = []
        self.dl_timeout -= ticks
        if self.dl_timeout <= 0:
            self.setw(0x258E, 0)
            m = self.dl_mode
            if m == 0:
                self.dl_timeout = 0
            elif m in (1, 2, 4, 6):
                self.bubble = None
                if not self.dl_pending:
                    if not self.dl_page() and not self.dl_advance():
                        self.dl_end()
            elif m in (3, 5):
                self.dl_timeout = 0x7FFF
                if self.dl_choice:
                    self.menu = None
                    if not self.dl_choose():
                        self.dl_end()
        elif self.dl_mode in (3, 5) and self.dl_choice:
            self.menu = None
            if not self.dl_choose():
                self.dl_end()
            self.setw(0x258E, 0)
        if self.dl_pending:
            if self.dlg == 0:
                self.dlg = 2
            self.setw(0x258E, 0)
            self.dl_presses = -1 if self.dl_prev_inp & 0x300 else 0
            self.dl_mode = self.dl_pending
            self.dl_pending = 0
            self.anchor = self.pl_anchor
            self.dl_text, self.dl_pos = b'', 0
            if self.dl_mode in (1, 2, 4, 6):
                self.dl_cur = None
                self.dl_advance()
            else:
                self.dl_timeout = 0
                self.dl_mode = 0
        for r in self.dl_deferred:
            yield from r

    # ================================================================ drawing
    def draw_frame(self, sc, x, y, w, h, skin):
        """0601:0326 x3 - 8x8 tiles: corners, edges, fill."""
        t = self.skins[skin]
        cols = (w >> 3) - 2
        rows = [(y, 0)]
        for r in range((h >> 3) - 2):
            rows.append((y + 8 + 8 * r, 3))
        rows.append((y + h - 8, 6))
        for yy, k in rows:
            sc.blit(t[k], x, yy)
            xx = x + 8
            for _ in range(cols):
                sc.blit(t[k + 1], xx, yy)
                xx += 8
            sc.blit(t[k + 2], xx, yy)

    def draw_dialogue(self, sc, cam):
        """F09A67"""
        if self.dl_pending or not self.dl_mode:
            return
        if self.dl_mode in (3, 5):
            if self.menu:
                self.draw_menu(sc, cam, self.menu)
        elif self.bubble and not self.dl_pause:
            self.draw_bubble(sc, cam, self.bubble)

    def draw_bubble(self, sc, cam, b):
        """0601:039F"""
        x, y = b['x'] - cam, b['y']
        self.draw_frame(sc, x, y, b['w'], b['h'], b['skin'])
        st = b['style']
        colour = _STYLES[st]
        clip = (0, 0, sc.w, sc.h)
        f = self.font
        ty = y + b['pady']
        t = b['text']
        for p, n in b['lines']:
            tx = x + b['padx']
            i, e = p, p + n
            while i < e:
                c = t[i]
                if c >= 0x20:
                    f.draw_char(sc, tx, ty, c, colour, clip)
                    cw = f.width(c)
                    if cw:
                        tx += cw + f.spacing
                    i += 1
                elif c == 1:
                    colour = _STYLES[st + t[i + 1]]
                    i += 2
                else:
                    break
            ty += f.height

    def draw_menu(self, sc, cam, m):
        """0601:0564 - the selected option uses style colour 3."""
        x, y = m['x'] - cam, m['y']
        self.draw_frame(sc, x, y, m['w'], m['h'], self.menu_skin)
        st = m['style']
        clip = (0, 0, sc.w, sc.h)
        f = self.font
        ty = y + m['pady']
        last = 0
        colour = _STYLES[st]
        for oid, t in m['lines']:
            tx = x + m['padx']
            if oid != last:
                last = oid
                colour = _STYLES[st + 3] if oid == m['sel'] else _STYLES[st]
            i = 0
            while i < len(t):
                c = t[i]
                if c >= 0x20:
                    f.draw_char(sc, tx, ty, c, colour, clip)
                    tx += f.width(c) + f.spacing
                    i += 1
                elif c == 1:
                    colour = _STYLES[st + t[i + 1]]
                    i += 2
                else:
                    break
            ty += MENU_LINE_H

    # ================================================================ Esc menu
    def esc_menu(self):
        """07E3:043C - set the music on/off text, then system dialogue 0."""
        k = 0x1A53 + 4 * (1 if self.music_on else 0)
        self.setw(0x1A5F, self.uw(k))
        self.setw(0x1A61, self.uw(k + 2))
        self.set_facing(2)
        self.system_dialog(0, self.esc_menu_cb)

    def esc_menu_cb(self, ev):
        """07E3:02C9 - menu actions arrive as node params 1000-1011."""
        if ev != 4:
            return
        m = self.misc - 1000
        if m == 1:
            self.fast_scroll = 0
        elif m == 2:
            self.fast_scroll = 1
        elif m == 5:
            self.toggle_music()
        elif m == 7:
            self.save_game()
            self.exit_state = 1
        elif m == 8:
            self.exit_state = 1
        # 0, 3, 4, 9, 10, 11: joystick detection and calibration (not needed)
        self.misc = 0

    def toggle_music(self):
        self.set_music(not self.music_on)

    def save_game(self):
        pass

    # ================================================================ inventory
    def panel_init(self):
        ps = self.panel_sprites
        self.panel_base = self.panel.__class__(320, 24)
        self.panel_base.blit(ps[26], 0, 0)
        self.panel_base.blit(ps[7], 48, 0)
        self.panel_base.blit(ps[9], 304, 0)
        self.redraw_panel()

    def redraw_panel(self):
        """0073:028A/0267/0176/01BE - INFO lamps, arrows and item slots."""
        ps = self.panel_sprites
        p = self.panel
        p.buf[:] = self.panel_base.buf
        lamps = self.uw(0x2640) & 0x1F
        for k in range(5):
            if lamps & (1 << k):
                p.blit(ps[1 + k], 4 + 8 * k, 11)
        a = self.uw(0x2648)
        if a & 0x8000:
            if a & 1:
                p.blit(ps[6], 48, 0)
            if a & 2:
                p.blit(ps[8], 304, 0)
        n, top = self.inv_count, self.inv_scroll
        for i in range(max(0, min(10, n - top))):
            item = self.ds[0x264A + top + i]
            p.blit(ps[11 + item] if 11 + item < len(ps) else None, 64 + 24 * i, 2)
        if a & 0x8000:
            k = self.inv_sel - top
            if 0 <= k < 10:
                p.blit(ps[10], 64 + 24 * k, 2)
                p.blit(ps[10], 64 + 24 * k, 21)

    def panel_update(self):
        """0073:03B2 - apply arrow movement, keep the selection visible."""
        a = self.uw(0x2648)
        sel = self.inv_sel
        if a & 0x4000:
            if a & 1 and sel > 0:
                sel -= 1
            elif a & 2:
                sel += 1
        if sel < 0:
            sel = 0
        if sel >= self.inv_count:
            sel = self.inv_count - 1
        self.inv_sel = sel
        d = sel - self.inv_scroll
        if d < 0:
            self.inv_scroll = 0
        elif d >= 10:
            self.inv_scroll = 10
        self.redraw_panel()

    def inv_has(self, item):
        """F08E7A"""
        return any(self.ds[0x264A + i] == item for i in range(self.inv_count))

    def inv_add(self, item):
        """F08DA8 - insert keeping the list sorted; selects the new item."""
        if self.inv_has(item):
            return 0
        lst = [self.ds[0x264A + i] for i in range(self.inv_count)]
        lst.append(item)
        lst.sort()
        for i, v in enumerate(lst):
            self.ds[0x264A + i] = v
        self.inv_count = len(lst)
        self.inv_sel = lst.index(item)
        self.panel_update()
        return 1

    def inv_remove(self, item):
        """F08DF7"""
        if not self.inv_has(item):
            return 0
        lst = [self.ds[0x264A + i] for i in range(self.inv_count) if self.ds[0x264A + i] != item]
        for i in range(self.inv_count):
            self.ds[0x264A + i] = lst[i] if i < len(lst) else 0
        self.inv_count = len(lst)
        self.panel_update()
        return 1

    def ui_inventory(self):
        """F08EB0 - Enter: browse the inventory."""

        if self.inv_count == 0:
            self.talk(0x11, self.px, self.py)
            return iter(())
        self.dlg = 1
        self.setw(0x26CE, self.inp & 0x203)
        self.setw(0x26CC, self.inp & 0x200)
        self.setw(0x26CA, 0xFFFE)
        self.setw(0x2648, 0x8000 | self.uw(0x26CE))
        self.panel_update()
        self.setw(0x258C, 0)
        return iter(())

    def ui_hook_dlg1(self):
        """F08F03 - inventory browsing, once per frame."""
        self.inp &= 0x303
        bx = self.uw(0x26CE) ^ self.inp
        self.setw(0x26CE, self.inp)
        if bx or self.uw(0x258C) > 0x1E:
            if bx & 0x300:
                if not self.inp & 0x300:
                    if self.uw(0x26CC):
                        self.setw(0x26CC, 0)
                    else:
                        self.dlg = 0
                        self.setw(0x2648, 0)
                        self.panel_update()
                        self.setw(0x26CA, self.inv_sel)
                        self.dl_stop()
                        self.dl_mode = 0
                        self.bubble = None
            elif ((self.uw(0x258C) > 0x28 and (self.uw(0x2648) & 3) == (self.inp & 3))
                  or self.inp & bx):
                self.setw(0x2648, 0xC000 | self.inp)
                self.panel_update()
                self.setw(0x258C, 0)
        if self.w(0x26CA) != self.inv_sel and self.dlg == 1:
            self.describe(self.ds[0x264A + self.inv_sel] + 2)
            self.setw(0x26CA, self.inv_sel)
        self.inp = 0
        return iter(())


def _normalise(s):
    """068D:01F5 - line breaks become spaces, runs of spaces collapse."""
    s = s.replace(b'\r', b' ').replace(b'\n', b' ')
    out = bytearray()
    for c in s:
        if c == 0x20 and (not out or out[-1] == 0x20):
            continue
        out.append(c)
    while out and out[-1] == 0x20:
        out.pop()
    return bytes(out)


def _fit(font, s, width):
    """0601:07F8 - how many characters of whole words fit in `width`."""
    space = font.width(0x20) + font.spacing
    i = 0
    used = 0
    left = width
    while True:
        j = i
        while j < len(s) and s[j] != 0x20:
            j += 2 if s[j] == 1 else 1
        _, w = font.measure(s, i, j - i)
        left -= w
        if left <= 0:
            break
        used = j
        i = j
        if i < len(s) and s[i] == 0x20:
            i += 1
            left -= space
            if left <= 0:
                break
        else:
            break
    return used
