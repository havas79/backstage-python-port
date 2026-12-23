"""Core engine: level loading, the player's movement state machine, scene
composition and scrolling. Function names in docstrings refer to the
original program (segment:offset in the unpacked XP00.EXE).

Everything that can block in the original (dialogues, waits, transitions) is
a generator here; `yield` means "show this frame and wait for the next
vertical retrace" (the original runs its loops at the retrace rate).
"""
import struct

from bslib import gfx
from . import data as gdata
from .state import DS
from .video import Surface, Palette, Sprite, load_sprites, SCENE_H

# player frame groups that F07D24 mirrors in place
_GROUP = [0, 0] + [1] * 9 + [2] * 10 + [4] * 10

# scroll speed model (retrace handler at 1274:020E); distances in VGA bytes
_SC_SLOW = (0, 1, 2, 3, 4, 7, 12, 24, 32)        # decelerate at or below
_SC_SLOW_FAST = _SC_SLOW[:5] + (0,) + _SC_SLOW[6:]
_SC_FAST = (2, 16, 32, 64, 96, 128, 192, 256, 1 << 30)  # accelerate above
_SC_TIME = ((2, 2), (2, 1), (4, 0), (8, 0), (8, 0), (8, 0), (8, 0), (8, 0), (255, 0))
_SC_STEP = (1, 1, 1, 2, 3, 4, 8, 12, 16)            # pixels per retrace


SAVE_BLINK_HALF = 18                      # frames per on/off phase
SAVE_BLINK_FRAMES = SAVE_BLINK_HALF * 2 * 5


class Engine(DS):
    def __init__(self, game, display=None, log=print):
        self.g = game
        self.disp = display
        self.log = log
        self.ds = bytearray(game.ds_image)
        self.screen = Surface(320, 200)
        self.scene = Surface(320, SCENE_H)
        self.panel = Surface(320, 24)
        self.pal = Palette()
        self.fade = 63
        self.scene_dy = 0             # transition offsets
        self.panel_dy = 0
        self.scene_visible = False
        self.overlays = []            # callables drawing on top of the scene
        self.recspr = {}              # record address -> Sprite
        self.recdraw = {}             # record address -> custom draw callable
        self.custom_state = None      # DS:2696, movement state 3 handler
        self.cam_x = 0
        self.scroll = None
        self.objspr = []
        self.level_loaded = None
        self._load_globals()

    # ================================================================ setup
    def _load_globals(self):
        g = self.g
        self.pspr = load_sprites(g.entries('PLAYER.DAT'))      # F06DA1
        pe = g.entries('PANELS.DAT')
        self.pal.set_chunk(pe[0])
        for name, idx in (('BIGFNT.DAT', 2), ('CMBFNT.DAT', 1)):
            try:
                e = g.entries(name)[idx]
                if gfx.is_palette(e):
                    self.pal.set_chunk(e)
            except Exception:
                pass
        self.panel_sprites = [Sprite.from_data(e) for e in pe]
        self.panel.blit(self.panel_sprites[26], 0, 0)

    # ================================================================ timing
    # The timer interrupt advances counters in DS (14AC:0A4C): 0x2588 at
    # 1000 Hz, 0x258A-0x258E at 120 Hz, 0x2590-0x2596 at 100 Hz and
    # 0x2598-0x259E at 10 Hz. The driver calls advance_timers().
    t120 = property(lambda self: self.w(0x258A), lambda self, v: self.setw(0x258A, v))

    def advance_timers(self, ms, n120, n100, n10):
        self.setw(0x2588, self.uw(0x2588) + ms)
        for a in (0x258A, 0x258C, 0x258E):
            self.setw(a, self.uw(a) + n120)
        for a in (0x2590, 0x2592, 0x2594, 0x2596):
            self.setw(a, self.uw(a) + n100)
        for a in (0x2598, 0x259A, 0x259C, 0x259E):
            self.setw(a, self.uw(a) + n10)

    def take_ticks(self):
        """`si = [258A]; [258A] -= si`"""
        t = self.w(0x258A)
        self.setw(0x258A, 0)
        return t

    def wait100(self, n):
        """Busy wait on the 100 Hz counter (DS:2596)."""
        self.setw(0x2596, 0)
        while self.uw(0x2596) < n:
            yield

    def random(self, lo, hi):
        """179C:0028 - Turbo C style random in [lo, hi]."""
        import random
        if lo >= hi:
            return lo
        return random.randint(lo, hi)

    # ================================================================ records
    def rec(self, i):
        return self.recs_off + i * 0x14

    def rec_flags(self, i):
        return self.uw(self.rec(i))

    def set_rec_sprite(self, i, spr_idx):
        """F0A05D(rec, spr): record shows level sprite `spr_idx`."""
        a = self.rec(i)
        s = self.objspr[spr_idx] if 0 <= spr_idx < len(self.objspr) else None
        self.recspr[a] = s
        self.setw(a + 6, s.w if s else 0)
        self.setw(a + 8, s.h if s else 0)

    def rec_show(self, i, on=True):
        if on:
            self.orw(self.rec(i), 1)
        else:
            self.andw(self.rec(i), 0xFFFE)

    def iter_recs(self):
        a = self.recs_off
        while True:
            f = self.uw(a)
            yield a, f
            if f & 0x10:
                return
            a += 0x14

    # ================================================================ level
    def load_level(self):
        """F06B4D: load LEVLnn.DAT and set up the level tables."""
        n = self.level
        ents = self.g.entries('LEVL%02d.DAT' % n)
        self.objspr = load_sprites(gdata.sprite_group(ents[0]))
        self.attrs = ents[1]
        self.dialog_blob = ents[2]
        tiles = ents[3]
        nc, nt, po, _, do, _ = struct.unpack_from('<6H', tiles)
        self.pal.set_range(0, [tiles[po + 3 * i:po + 3 * i + 3] for i in range(nc)])
        m = ents[4]
        self.mw, self.mh = struct.unpack_from('<HH', m)
        self.map = m[4:]
        self._build_background(tiles, do, nt)
        self.cell_cbs_off = self.uw(0x1B38 + 4 * n)
        self.recs_off = self.uw(0x1AC0 + 4 * n)
        self.recspr = {}
        self.recdraw = {}
        self.overlays = []
        self.exit_state = 0
        self.level_loaded = n
        self.level_music()

    def _build_background(self, tiles, do, nt):
        """The tile layer never changes during a visit, so render it once."""
        w = self.mw * 16
        bg = Surface(w, SCENE_H)
        buf = bg.buf
        for r in range(11):
            for c in range(self.mw):
                t = self.map[r * self.mw + c]
                if t >= nt:
                    continue
                src = do + t * 256
                for y in range(16):
                    p = (r * 16 + y) * w + c * 16
                    buf[p:p + 16] = tiles[src + y * 16:src + y * 16 + 16]
        self.bg = bg

    def attr_at(self, cx, cy):
        i = (cy * self.mw + cx) * 2
        if 0 <= i < len(self.attrs) - 1:
            return self.attrs[i] | self.attrs[i + 1] << 8
        return 0

    def cell_attr(self):
        return self.attr_at(self.cx, self.cy)

    def place_player(self, door):
        """F07C50: find the start cell for `door` and stand there."""
        door &= 0xFFFF
        if door == 0xFFFE:
            return
        tries = [(0x1C, 4), (0x1C, 0)]
        if door != 0xFFFF:
            tries.insert(0, (0x3F1C, (door & 0x3F00) | 4))
        found = None
        for mask, want in tries:
            for y in range(self.mh):
                for x in range(self.mw):
                    if self.attr_at(x, y) & mask == want:
                        found = (x, y)
                        break
                if found:
                    break
            if found:
                break
        if found:
            self.cx, self.cy = found
        self.pw = 0
        self.facing = -1
        a = self.attr_at(self.cx, self.cy) & 3
        self.set_facing(3 if a == 1 else 1 if a == 2 else 2)

    # ================================================================ player drawing
    def player_sprite(self, f):
        if f < 0:
            i = ~f
            return self.objspr[i] if 0 <= i < len(self.objspr) else None
        s = self.pspr[f] if f < len(self.pspr) else None
        if s is not None and f < len(_GROUP) and self.mirror & _GROUP[f]:
            s = s.mirrored()
        return s

    def pdraw(self, f, dx=0, dy=0):
        """06E9:0BEA - frame `f`, feet centred on the cell, offset by dx/dy."""
        s = self.player_sprite(f)
        self.pw, self.ph = (s.w, s.h) if s else (0, 0)
        self.px = self.cx * 16 - (self.pw >> 1) + dx + 8
        self.py = self.cy * 16 - self.ph + dy + 16
        self.pframe = f

    def pdraw_abs(self, f, dx, dy):
        """06E9:0C90 - frame `f` with its top-left at cell origin + dx/dy."""
        s = self.player_sprite(f)
        self.pw, self.ph = (s.w, s.h) if s else (0, 0)
        self.px = self.cx * 16 + dx
        self.py = self.cy * 16 + dy
        self.pframe = f

    def flip(self, bit):
        """06E9:0D24 - mirror one frame group (the original flips the bitmaps)."""
        self.mirror = self.mirror ^ bit

    def set_facing(self, d):
        """F07D0B"""
        if (self.facing == d and self.pw != 0 and 0 <= self.pframe <= 2):
            return
        self.pstate = 0
        self.facing = d
        if d == 3:
            if not self.mirror & 1:
                self.flip(1)
            self.pdraw(2)
        elif d == 1:
            if self.mirror & 1:
                self.flip(1)
            self.pdraw(2)
        elif d == 2:
            self.pdraw(0)
        elif d == 0:
            self.pdraw(1)

    def set_player_custom(self, x, y, f, handler):
        """06E9:0EFA - put the player sprite at (x, y) and hand control to `handler`."""
        self.px, self.py = x, y
        self.custom_state = handler
        self.ready = 0
        self.ptimer = 0
        self.pstate = 3 if handler else 0
        self.pframe = f
        s = self.player_sprite(f)
        self.pw, self.ph = (s.w, s.h) if s else (0, 0)

    # ================================================================ input
    def read_keys(self):
        if self.disp is None:
            return set(), set()
        hits = set(self.disp.hits)
        return self.disp.poll_keys(), hits

    def read_input(self):
        """F07E3A"""
        self.inp = 0
        if self.dlg == 0 and self.demo_on:
            self.demo_step()
        else:
            keys, hits = self.read_keys()
            v = 0
            if 'left' in keys: v |= 1
            if 'right' in keys: v |= 2
            if 'up' in keys: v |= 4
            if 'down' in keys: v |= 8
            if 'space' in keys: v |= 0x100
            if 'enter' in keys: v |= 0x200
            v |= self.mouse_input()
            self.inp = v
            if self.dlg == 0:
                self.fkeys(hits)
        v = self.inp
        if v & 0x300:
            v |= 0x40
        if v & 0xF:
            v |= 0x80
        self.inp_mask = self.inp_mask | (~v & 0xFFFF)
        self.inp = v & self.inp_mask

    def poll_fkeys(self):
        """F07F52 - while the player is busy only the function keys work."""
        if not self.demo_on:
            keys, hits = self.read_keys()
            if self.fkeys(hits):
                self.read_keys()

    def fkeys(self, hits):
        """07E3:018F - F1 help, Esc menu; debug keys when started with #ShortCut (DS:2606, set at 004D:021B)."""
        n = 0
        if 'f1' in hits:
            n += 1
            self.pending_ui = 'help'
        if self.debug:
            if 'f3' in hits:
                n += 1
                self.toggle_fast_walk()
            if 'f10' in hits:
                n += 1
                self.pending_ui = 'debug-level'
        if 'esc' in hits:
            n += 1
            self.pending_ui = 'menu'
        if 'f2' in hits:
            self.fast_scroll ^= 1
        if 'f5' in hits:
            self.pending_ui = 'quicksave'
        if 'f9' in hits:
            self.pending_ui = 'quickload'
        return n

    pending_ui = None
    flash_icon = 0
    walk_target = None
    walk_target_y = None
    _mouse_btn = 0

    def mouse_input(self):
        """Upgrade: mouse control, translated into the original's input bits.
        Left click: walk there / skip a bubble / pick a choice / open the
        inventory (panel). Right click: use, talk (space)."""
        d = self.disp
        if d is None or not hasattr(d, 'take_clicks'):
            return 0
        v = 0
        if self._mouse_btn:                    # a click is held for one frame
            v |= self._mouse_btn
            self._mouse_btn = 0
            return v
        mode = getattr(self, 'dl_mode', 0)
        m = getattr(self, 'menu', None)
        pos = d.mouse
        moved = pos != getattr(self, '_last_mouse', None)
        self._last_mouse = pos
        if m and mode in (3, 5) and pos and moved:
            k = self.menu_line_at(m, pos[0] + self.cam_x, pos[1])
            if k:
                m['sel'] = k
        for b, x, y in d.take_clicks():
            if mode in (3, 5) and m:
                if self.menu_line_at(m, x + self.cam_x, y):
                    v |= 0x100
            elif mode:
                v |= 0x100
            elif self.dlg == 1:
                v |= 0x200
            elif y >= 176:
                if b == 1:
                    v |= 0x200
            elif b == 1:
                self.walk_target = x + self.cam_x
                self.walk_target_y = y
            else:
                v |= 0x100
        if v & 0x300:
            self._mouse_btn = 0
            self.walk_target = None
        if self.walk_target is not None and not self.dlg:
            c = self.px + (self.pw >> 1)
            if abs(self.walk_target - c) <= 8 or self.exit_state:
                self.walk_target = None
            else:
                side = 1 if self.walk_target < c else 2
                v |= side
                stair = self._mouse_stair(side)
                v |= stair
                if not stair and not self.cell_attr() & side and self.pstate == 0:
                    self.walk_target = None
        return v

    # stair entry cells (attr & 0x1C): input bit that starts the climb, and the
    # direction the stair leads (1 left, 2 right) - see the stair branch of update()
    _STAIRS = {0x08: (4, 1), 0x0C: (4, 2), 0x18: (8, 2), 0x1C: (8, 1)}

    def _mouse_stair(self, side):
        """Upgrade: a mouse walk takes a stair that leads the way it walks when the
        click was above the player's head (up) or below the feet (down)."""
        ty = getattr(self, 'walk_target_y', None)
        if ty is None:
            return 0
        if ty < self.py:
            want = 4
        elif ty > self.py + self.ph:
            want = 8
        else:
            return 0
        st = self._STAIRS.get(self.cell_attr() & 0x1C)
        if st and st == (want, side):
            return want
        return 0

    def menu_line_at(self, m, x, y):
        if not (m['x'] <= x < m['x'] + m['w']):
            return 0
        i = (y - m['y'] - m['pady']) // 12
        if 0 <= i < len(m['lines']):
            return m['lines'][i][0]
        return 0

    _f3_fast = False
    _shift_fast = False

    def toggle_fast_walk(self):
        """07E3:020B - F3 in debug mode."""
        self._f3_fast = not self._f3_fast
        self._set_walk_speed(self._f3_fast or self._shift_fast)

    def _set_walk_speed(self, fast):
        if fast:
            self.walk_t1, self.walk_t2, self.walk_t3 = 3, 5, 2
        else:
            self.walk_t1, self.walk_t2, self.walk_t3 = 12, 20, 10

    def shift_walk(self):
        """Port extra: while the player walks (keyboard or mouse) and Shift
        is held, use the debug F3 walking speed; back to normal as soon as
        Shift is released or the walk ends."""
        d = self.disp
        if d is None:
            held = False
        elif hasattr(d, 'shift_held'):
            held = d.shift_held()
        else:
            held = 'shift' in getattr(d, 'down', ())
        # pstate 3 runs the custom handler (sofa, window, lift, car); the
        # handler pointer itself stays set afterwards, as in the original
        walking = (self.pstate not in (0, 3)
                   and not self.demo_on and not self.dlg)
        fast = held and walking
        if fast != self._shift_fast:
            self._shift_fast = fast
            self._set_walk_speed(fast or self._f3_fast)

    def flush_input(self):
        """F07F88 - require held keys to be released before they count again."""
        if self.demo_on:
            return
        old = self.dlg
        self.dlg = 3
        self.inp_mask = 0xFFFF
        self.read_input()
        self.dlg = old
        self.inp_mask = ~self.inp & 0xFFFF
        self.inp = 0

    def start_demo(self, n):
        """F08335 - play scripted input `n` (DS:1B8A table)."""
        self.demo_ptr = self.uw(0x1B8A + 2 * n)
        self.demo_on = 1
        self.inp_mask = 0xFFFF

    def demo_step(self):
        """F082B0"""
        p = self.demo_ptr
        op = self.ds[p]
        self.demo_ptr = p + 1
        if op == 1:
            self.inp = self.ds[p + 1] << 8
            self.demo_ptr = p + 2
        elif op == 2:
            self.inp = self.ds[p + 1]
            self.demo_ptr = p + 2
        elif op == 3:
            cell = (self.cell_attr() & 0x3F00) >> 8
            if cell == self.ds[p + 1]:
                self.demo_ptr = p + 3
            else:
                self.inp = self.ds[p + 2]
                self.demo_ptr = p
        else:
            self.demo_on = 0

    # ================================================================ callbacks
    def call_cell(self, attr, param):
        cb = self.farptr(self.cell_cbs_off + ((attr & 0x3F00) >> 8) * 4)
        return self.call_code(cb, param)

    def call_code(self, ptr, *args):
        fn = self.code.get(ptr)
        if fn is None:
            self.log('unported routine %s%r' % (ptr, args))
            return None
        r = fn(*args)
        if hasattr(r, '__next__'):
            return r
        return None

    # generic door callbacks, 08C4:000C/0047/0082
    def door_left(self, p):
        if p & 0x20:
            self.flush_input()
        elif self.inp & 0x105:
            self.set_facing(3)
            self.door = p & 0x3F00
            self.exit_state = 2
            self.inp = 0

    def door_right(self, p):
        if p & 0x20:
            self.flush_input()
        elif self.inp & 0x106:
            self.set_facing(1)
            self.door = p & 0x3F00
            self.exit_state = 2
            self.inp = 0

    def door_back(self, p):
        if self.inp & 0x104 or (self.inp & ~p & 3):
            self.set_facing(0)
            self.door = p & 0x3F00
            self.exit_state = 2
            self.inp = 0

    # ================================================================ movement
    def update(self, ticks):
        """F06E9F - the player's movement state machine (generator)."""
        attr = self.cell_attr()
        self.game_menu_hook()
        if self.ready or self.dlg:
            self.ready = 0
            self.read_input()
            if self.dlg == 1:
                yield from self.ui_hook_dlg1()
            yield from self.ui_hook_pre()
            if self.pending_ui:
                yield from self.run_pending_ui()
            if self.pstate in (1, 8, 9, 10, 11) and attr & 0x20:
                r = self.call_cell(attr, 0x20)
                if r:
                    yield from r
            if self.inp & attr & 0xC0:
                r = self.call_cell(attr, attr & 0xFFDF)
                if r:
                    yield from r
            inp = self.inp
            if inp & 0xC:
                k = attr & 0x1C
                if k == 8 and inp & 4 and self.pstate <= 1:
                    self._turn_step((0, 2), (1,))
                    self.facing, self.pstate, self.inp = 3, 4, 0
                elif k == 0xC and inp & 4 and self.pstate <= 1:
                    self._turn_step((0, 2), (3,))
                    self.facing, self.pstate, self.inp = 1, 5, 0
                elif k == 0x18 and inp & 8 and self.pstate <= 1:
                    self._turn_step((0, 2), (3,))
                    self.facing, self.pstate, self.inp = 1, 7, 0
                elif k == 0x1C and inp & 8 and self.pstate <= 1:
                    self._turn_step((0, 2), (1,))
                    self.facing, self.pstate, self.inp = 3, 6, 0
                elif k == 0x10:
                    if self.facing == 1 and inp & 4:
                        self.facing, self.pstate, self.pstep, self.inp = 3, 0x10, 0, 0
                    elif self.facing == 3 and inp & 8:
                        self.facing, self.pstate, self.pstep, self.inp = 1, 0x13, 0, 0
                elif k == 0x14:
                    if self.facing == 1 and inp & 8:
                        self.facing, self.pstate, self.pstep, self.inp = 3, 0x12, 0, 0
                    elif self.facing == 3 and inp & 4:
                        self.facing, self.pstate, self.pstep, self.inp = 1, 0x11, 0, 0
            if self.inp & 0x100:
                yield from self.action()
            if self.inp & 0x200:
                if self.pstate == 0:
                    self.set_facing(2)
                    yield from self.ui_inventory()
                self.inp = 0
            if self.inp & 3:
                if self.pstate in (0, 1):
                    m = self.inp & attr
                    if m & 1:
                        f = self.facing
                        if f in (0, 2):
                            self.pstep, self.pstate = 1, 2
                        elif f == 1:
                            self.pstep, self.pstate = 0, 2
                        else:
                            self.pstate, self.pstep = 1, 0
                        self.facing = 3
                    elif m & 2:
                        f = self.facing
                        if f in (0, 2):
                            self.pstep, self.pstate = 1, 2
                        elif f == 3:
                            self.pstep, self.pstate = 0, 2
                        else:
                            self.pstate, self.pstep = 1, 0
                        self.facing = 1
                    else:
                        k = attr & 0x1F
                        if k == 0xA:
                            self._turn_step((0, 2), (1,)); self.facing, self.pstate = 3, 4
                        elif k == 0xD:
                            self._turn_step((0, 2), (3,)); self.facing, self.pstate = 1, 5
                        elif k == 0x19:
                            self._turn_step((0, 2), (3,)); self.facing, self.pstate = 1, 7
                        elif k == 0x1E:
                            self._turn_step((0, 2), (1,)); self.facing, self.pstate = 3, 6
                self.inp = 0
            if self.pstep > 1 and self.pstate == 1:
                self.pstate = 0
                self.pstep = 0
        else:
            self.poll_fkeys()
            if self.pending_ui:
                yield from self.run_pending_ui()
        self.shift_walk()
        self._run_state(ticks, attr)
        yield from self.ui_hook_post(ticks)

    def _turn_step(self, back_or_front, opposite):
        """Initial pstep before a stair: -1 if facing the camera axis,
        -2 if facing the wrong way, 0 otherwise."""
        f = self.facing
        if f in back_or_front:
            self.pstep = -1
        elif f in opposite:
            self.pstep = -2
        else:
            self.pstep = 0

    def _run_state(self, ticks, attr):
        s = self.pstate
        if s == 0:
            self.ready = 1
            self.ptimer = 0
            if not (0 <= self.pframe <= 2):
                f = self.facing
                self.pdraw(1 if f == 0 else 0 if f == 2 else 2)
            return
        if s == 3:
            if self.custom_state:
                self.custom_state(ticks)
            return
        if s >= 0x10:
            if s == 0x10:
                self.pdraw_abs(0xB, -0x16, -0x30)
                if not self.mirror & 4:
                    self.flip(4)
                self.cx -= 2; self.cy -= 2
            elif s == 0x11:
                self.pdraw_abs(0xB, 7, -0x30)
                if self.mirror & 4:
                    self.flip(4)
                self.cx += 2; self.cy -= 2
            elif s == 0x12:
                self.pdraw_abs(0x15, -0x10, -0x20)
                if not self.mirror & 2:
                    self.flip(2)
                self.cx -= 2; self.cy += 2
            elif s == 0x13:
                self.pdraw_abs(0x15, -6, -0x20)
                if self.mirror & 2:
                    self.flip(2)
                self.cx += 2; self.cy += 2
            else:
                return
            self.flip(1)
            self.ptimer += self.walk_t2
            self.pstep = -1
            self.pstate = s - 8
            return
        # all remaining states are timed
        self.ptimer -= ticks
        if self.ptimer > 0:
            return
        self.pstep += 1
        st = self.pstep
        if s == 1:                                  # walking one cell
            if 1 <= st <= 3:
                base = 7 if self.cx & 1 else 3
                dx = st * 4 if self.facing == 1 else -st * 4
                self.pdraw(base + st, dx, 0)
                self.ptimer += self.walk_t1
            elif st == 4:
                self.cx += -1 if self.facing == 3 else 1
                self.pdraw(3 if self.cx & 1 else 7)
                self.cam_check = 1
                self.ptimer += self.walk_t1
            else:
                self.ready = 1
        elif s == 2:                                # turning round
            if st == 1:
                if self.facing == 0:
                    self.pdraw(1)
                else:
                    self.pdraw(0)
                self.ptimer += self.walk_t2
            elif st == 2:
                if self.facing == 1:
                    if self.mirror & 1:
                        self.flip(1)
                elif self.facing == 3:
                    if not self.mirror & 1:
                        self.flip(1)
                else:
                    return
                self.pdraw(2)
                self.ptimer += self.walk_t2
            else:
                self.pstate = 0
                self.ready = 1
        elif 4 <= s <= 7:                           # stepping onto a stair
            if st == -1:
                self.pdraw(0)
                self.ptimer += self.walk_t2
            elif st == 0:
                want_left = s in (4, 6)
                if want_left != bool(self.mirror & 1):
                    self.flip(1)
                self.pdraw(2)
                self.ptimer += self.walk_t2
            elif st == 1:
                # 4 sets bit 4, 5 clears it, 6 sets bit 2, 7 clears it
                bit = 4 if s in (4, 5) else 2
                want = s in (4, 6)
                if want != bool(self.mirror & bit):
                    self.flip(bit)
                base = 8 if self.cx & 1 else 4
                dx = -4 if s in (4, 6) else 4
                self.pdraw(base, dx, 0)
                if s == 4:
                    self.cx -= 1; self.cy -= 1
                elif s == 5:
                    self.cx += 1; self.cy -= 1
                elif s == 6:
                    self.cx -= 2; self.cy += 1
                else:
                    self.cx += 2; self.cy += 1
                self.pstep = -1
                self.pstate = s + 4
                self.ptimer += self.walk_t1
                if s in (5, 7):
                    self.cam_check = 1
        elif 8 <= s <= 11:                          # on the stairs
            if st > 9:
                if s == 8:
                    self.cx -= 1; self.cy -= 1
                elif s == 9:
                    self.cx += 1; self.cy -= 1
                elif s == 10:
                    self.cx -= 1; self.cy += 1
                else:
                    self.cx += 1; self.cy += 1
                self.cam_check = 1
                self.pstep = 1
                self.ready = 1
                return
            if s == 8:
                self.pdraw_abs(st + 0x15, -6, -0x20)
            elif s == 9:
                self.pdraw_abs(st + 0x15, -0x10, -0x20)
            elif s == 10:
                self.pdraw_abs(st + 0xB, 7, -0x30)
            else:
                self.pdraw_abs(st + 0xB, -0x16, -0x30)
            self.ptimer += self.walk_t3
            if st == 9:
                self.ptimer -= 1
                k = attr & 0x1C
                if s == 8 and k != 0x10:
                    self.pdraw_abs(st + 0x15, -7, -0x20)
                    self.pstate, self.pstep = 0xC, 0
                elif s == 9 and k != 0x14:
                    self.pdraw_abs(st + 0x15, -0xF, -0x20)
                    self.pstate, self.pstep = 0xD, 0
                elif s == 10 and k == 0xC:
                    self.pstate, self.pstep = 0xE, 0
                elif s == 11 and k == 8:
                    self.pstate, self.pstep = 0xF, 0
        elif 0xC <= s <= 0xF:                       # stepping off a stair
            if s == 0xC:
                if st == 1:
                    self.pdraw(4, -0xA, 0); self.ptimer += self.walk_t1; return
                if st == 2:
                    self.cx -= 1; self.pdraw(7, 1, 0); self.ptimer += self.walk_t1; return
            elif s == 0xD:
                if st == 1:
                    self.pdraw(4, 0xA, 0); self.ptimer += self.walk_t1; return
                if st == 2:
                    self.cx += 1; self.pdraw(7, -1, 0); self.ptimer += self.walk_t1; return
            elif s == 0xE:
                if st == 1:
                    self.pdraw(4, 2, 0); self.ptimer += self.walk_t1; return
            elif s == 0xF:
                if st == 1:
                    self.pdraw(4, -2, 0); self.ptimer += self.walk_t1; return
            self.cam_check = 1
            self.pstate = 0

    def action(self):
        """Space: call the first matching interactive record (06E9:029D)."""
        a = self.recs_off
        while True:
            f = self.uw(a)
            if f & 3 == 3:
                x = self.w(a + 2)
                m = self.w(a + 0xA)
                c = self.px + (self.pw >> 1)
                if x - m <= c <= x + self.w(a + 6) + m:
                    r = self.call_code(self.farptr(a + 0x10))
                    if r:
                        yield from r
            a += 0x14
            if f & 0x10 or self.inp == 0:
                break

    # hooks filled in by the dialogue/UI layer (milestone 2)
    def ui_hook_dlg1(self):
        return iter(())

    def ui_hook_pre(self):
        return iter(())

    def ui_hook_post(self, ticks):
        return iter(())

    def ui_inventory(self):
        return iter(())

    def run_pending_ui(self):
        """Help (F1), menu (Esc) and the #ShortCut location menu (F10)."""
        ui, self.pending_ui = self.pending_ui, None
        idle = self.pstate == 0 and not self.exit_state and not self.demo_on
        if ui == 'help' and idle:
            self.set_facing(2)                       # 07E3:01D9
            self.system_dialog(1)
        elif ui == 'menu' and idle:
            self.esc_menu()
        elif ui == 'quicksave' and idle and not self.dlg:
            if self.save_game():
                self.flash_icon = SAVE_BLINK_FRAMES
        elif ui == 'quickload' and idle and not self.dlg and self.save_exists():
            self.exit_state = 7
        elif ui == 'debug-level' and idle:
            # 07E3:02A3: the #ShortCut location menu (DIALOG.DAT block 0x12)
            self.system_dialog(0x12, self.debug_level_cb)
        return iter(())

    def debug_level_cb(self, ev):
        """07E3:026C - each option's parameter is 2000 + location number."""
        if ev == 4:
            n = self.misc - 2000
            if 0 <= n <= 12:
                self.level = n
                self.door = 0x3F00
                self.exit_state = 3
            self.misc = 0

    def draw_dialogue(self, sc, cam):
        pass

    def esc_menu(self):
        pass

    def game_menu_hook(self):
        pass

    def level_music(self):
        """F06B4D: the level's song (song 7 before the intro is over)."""
        pass

    # ================================================================ scene
    def compose(self):
        """Draw tiles, background records, the player and foreground records
        (0835:0002) into the scene buffer, then build the 320x200 screen."""
        sc = self.scene
        cam = self.cam_x
        bgw = self.bg.w
        bb, sb = self.bg.buf, sc.buf
        for r in range(SCENE_H):
            p = r * bgw + cam
            sb[r * 320:r * 320 + 320] = bb[p:p + 320]
        recs = list(self.iter_recs())
        i = 0
        while i < len(recs) and not recs[i][1] & 8:
            self._draw_rec(*recs[i], cam)
            i += 1
        if self.pw:
            sc.blit(self.player_sprite(self.pframe), self.px - cam, self.py)
        while i < len(recs):
            self._draw_rec(*recs[i], cam)
            i += 1
        for o in list(self.overlays):
            o(sc, cam)
        if self.dlg:
            self.draw_dialogue(sc, cam)
        if self.flash_icon > 0:
            # saved: the floppy disk (PANELS.DAT entry 12) blinks 5 times,
            # 18 frames on / 18 frames off at 70 Hz
            self.flash_icon -= 1
            if (self.flash_icon // SAVE_BLINK_HALF) % 2:
                sc.blit(self.panel_sprites[12], 4, 4)
        self.build_screen()

    def _draw_rec(self, a, f, cam):
        if not f & 1:
            return
        if f & 4:
            fn = self.recdraw.get(a)
            if fn:
                fn(self.scene, cam)
            return
        s = self.recspr.get(a)
        if s:
            self.scene.blit(s, self.w(a + 2) - cam, self.w(a + 4))

    def build_screen(self):
        scr = self.screen.buf
        dy = self.scene_dy if self.scene_visible else SCENE_H
        for r in range(SCENE_H):
            s = r - dy
            if 0 <= s < SCENE_H:
                scr[r * 320:r * 320 + 320] = self.scene.buf[s * 320:s * 320 + 320]
            else:
                scr[r * 320:r * 320 + 320] = bytes(320)
        pdy = self.panel_dy
        for r in range(24):
            s = r - pdy
            d = (SCENE_H + r) * 320
            if 0 <= s < 24:
                scr[d:d + 320] = self.panel.buf[s * 320:s * 320 + 320]
            else:
                scr[d:d + 320] = bytes(320)

    # ---------------------------------------------------------------- camera
    def _clamp_cam(self, x):
        return max(0, min(self.cam_max, x))

    def camera_check(self):
        """F084DB scroll trigger: recentre when the player leaves columns 7..13.
        While a scroll runs (state 3, 0835:0440) every player move retargets
        it at once (1274:0E93 keeps the current speed), so the view keeps up
        with something that moves fast, such as the car."""
        if not self.cam_check:
            return
        if self.scroll is not None:
            self.cam_check = 0
            self.cam_target = self._clamp_cam(self.px + (self.pw >> 1) - 160) & ~3
            return
        self.cam_check = 0
        rel = self.cx - self.cam_x // 16
        if 7 <= rel <= 13:
            return
        t = self._clamp_cam(self.px + (self.pw >> 1) - 160) & ~3
        if t == self.cam_x:
            return
        self.cam_target = t
        fast = bool(self.fast_scroll)
        # 1274:0E93: slow start at speed 0, every third retrace; fast start
        # at speed 5 every retrace, with that speed's brake threshold zeroed
        self.scroll = {'idx': 5 if fast else 0, 'cnt': 8, 'div': 0 if fast else 2, 'divc': 0,
                       'slow': _SC_SLOW_FAST if fast else _SC_SLOW}

    def scroll_tick(self):
        """One retrace of the smooth scroller (1274:020E, simplified)."""
        s = self.scroll
        if s is None:
            return
        t = self.cam_target
        d = t - self.cam_x
        if d == 0:
            self.scroll = None
            return
        if s['divc'] > 0:
            s['divc'] -= 1
            return
        s['divc'] = s['div']
        dist = abs(d) // 4
        i = s['idx']
        slow = s.get('slow', _SC_SLOW)
        if dist > slow[i]:
            s['cnt'] -= 1
            if s['cnt'] <= 0 and self.cam_x % 4 == 0:
                if dist > _SC_FAST[i] and i < 8:
                    i += 1
                s['cnt'], s['div'] = _SC_TIME[i]
                s['divc'] = s['div']
        else:
            while i > 0 and dist <= slow[i]:
                i -= 1
            s['div'] = _SC_TIME[i][1]
        s['idx'] = i
        step = min(_SC_STEP[i], abs(d))
        self.cam_x += step if d > 0 else -step
        if self.cam_x == t:
            self.scroll = None

    def frame(self):
        """F084DB: one displayed frame."""
        self.camera_check()
        self.scroll_tick()
        self.compose()
        yield

    def settle_scroll(self):
        while self.scroll is not None:
            yield from self.frame()

    # ---------------------------------------------------------------- transitions
    def enter_scene(self):
        """F08853: centre the view on the player and drop the scene in."""
        self.cam_max = self.mw * 16 - 320
        self.cam_x = self._clamp_cam(self.px + (self.pw >> 1) - 160) & ~3
        self.cam_target = self.cam_x
        self.scroll = None
        self.cam_check = 0
        self.scene_visible = False
        for si in range(0xB0, 0xC8, 3):              # old panel slides away
            self.panel_dy = (2 * si - 1 - 351) // 2
            self.compose()
            yield
        self.scene_visible = True
        self.redraw_panel()
        for si in range(30, 0, -1):                  # F08B1A mode 1
            self.scene_dy = -(176 * si * si // 900)
            self.panel_dy = (si * si * 13 >> 8) // 2
            self.compose()
            yield
        self.scene_dy = 0
        self.panel_dy = 0
        self.compose()
        yield
        self.flush_input()

    def leave_scene(self):
        """F06D24 / F08A91: wait for scrolling, then the scene drops away."""
        if self.exit_state == 3:
            yield from self.wait100(100)
        self.music_fade_out()
        yield from self.settle_scroll()
        for si in range(1, 30):
            self.scene_dy = (si * si * 50 >> 7) >> 1
            self.compose()
            yield
        self.scene_visible = False
        self.compose()
        yield
        self.scene_dy = 0

    def redraw_panel(self):
        self.panel.blit(self.panel_sprites[26], 0, 0)

    def music_fade_out(self):
        pass

    # ================================================================ main loop helper
    def standard_loop(self, per_tick=None):
        """The loop every level handler runs: update, level code, render."""
        self.take_ticks()
        while True:
            t = self.take_ticks()
            yield from self.update(t)
            if per_tick:
                r = per_tick(t)
                if r:
                    yield from r
            yield from self.frame()
            if self.exit_state:
                break
