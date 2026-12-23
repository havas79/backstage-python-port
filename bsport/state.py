"""The game's global variables, kept in a 64 KB mirror of the original DS.

Keeping the variables at their original addresses makes the translated code
easy to check against the disassembly, and lets saves use the original
STAGE.SAV layout. Named properties are defined for the variables the engine
uses most.
"""
import struct


def _w(addr, signed=True):
    def get(self):
        v = self.ds[addr] | self.ds[addr + 1] << 8
        return v - 0x10000 if signed and v & 0x8000 else v

    def put(self, v):
        v &= 0xFFFF
        self.ds[addr] = v & 0xFF
        self.ds[addr + 1] = v >> 8
    return property(get, put)


class DS:
    """Mixin giving word/byte access to `self.ds`."""
    def w(self, a):
        v = self.ds[a] | self.ds[a + 1] << 8
        return v - 0x10000 if v & 0x8000 else v

    def uw(self, a):
        return self.ds[a] | self.ds[a + 1] << 8

    def setw(self, a, v):
        v &= 0xFFFF
        self.ds[a] = v & 0xFF
        self.ds[a + 1] = v >> 8

    def orw(self, a, m):
        self.setw(a, self.uw(a) | m)

    def andw(self, a, m):
        self.setw(a, self.uw(a) & m)

    def b(self, a):
        return self.ds[a]

    def setb(self, a, v):
        self.ds[a] = v & 0xFF

    def farptr(self, a):
        off, seg = struct.unpack_from('<HH', self.ds, a)
        return '%04x:%04x' % (seg, off)

    # ------------------------------------------------------------ named vars
    music_on = _w(0x00C0)          # music enabled (Esc menu toggles)
    walk_t1 = _w(0x1AF4)           # walk step delay  (12, debug 3)
    walk_t2 = _w(0x1AF6)           # turn delay       (20, debug 5)
    walk_t3 = _w(0x1AF8)           # stair step delay (10, debug 2)
    debug = _w(0x2606)
    recs_off = _w(0x2608)          # current level's object records (DS offset)
    door = _w(0x262C)              # entry door id (attr & 0x3F00), 0xFFFE = keep
    misc = _w(0x2638)              # value passed to dialogue callbacks
    dlg = _w(0x263E)               # dialogue / UI mode
    inv_scroll = _w(0x2642)
    inv_count = _w(0x2644)
    inv_sel = _w(0x2646)
    panel_arrows = _w(0x2648)
    cam_target = _w(0x265E)        # requested scroll x (multiple of 4)
    fast_scroll = _w(0x2662)
    cam_max = _w(0x266C)
    cam_check = _w(0x266E)         # player moved: check if the view must scroll
    exit_state = _w(0x2670)        # 0 run, 1 quit to menu, 2 door, 3 debug jump ...
    inp = _w(0x2672)               # input bits
    px = _w(0x2678)                # player sprite rectangle (world pixels)
    py = _w(0x267A)
    pw = _w(0x267C)
    ph = _w(0x267E)
    cx = _w(0x2680)                # player cell
    cy = _w(0x2682)
    ready = _w(0x2684)             # player can take new input
    pstate = _w(0x2686)            # movement state 0..19
    pstep = _w(0x2688)
    pframe = _w(0x268A)            # current frame; <0 = ~level sprite
    facing = _w(0x268C)            # 0 back, 1 right, 2 front, 3 left
    mirror = _w(0x268E)            # bits 1/2/4: frame groups 2-10/11-20/21-30 flipped
    ptimer = _w(0x2690)
    level = _w(0x26BA)
    demo_ptr = _w(0x26C4)
    inp_mask = _w(0x26C6)
    demo_on = _w(0x26C8)
