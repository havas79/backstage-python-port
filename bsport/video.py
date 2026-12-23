"""Indexed-colour framebuffer and sprite blitting.

The original draws into a 352x176 linear off-screen buffer (Mode X is only
used for page flipping), so a plain 8-bit bytearray models it exactly.
Sprites are pre-split into opaque runs so blitting is a handful of slice
assignments per row.
"""
from bslib import gfx

W, H = 320, 200
SCENE_H = 176


class Sprite:
    """A decoded bitmap. `runs[y]` is a list of (x, bytes) opaque spans."""
    __slots__ = ('w', 'h', 'runs', '_mirror', 'raw', 'opaque')

    def __init__(self, w, h, runs, raw=None, opaque=False):
        self.w, self.h, self.runs, self.raw = w, h, runs, raw
        self._mirror = None
        self.opaque = opaque

    @classmethod
    def from_bitmap(cls, bm, raw=None):
        runs = []
        px = bm.pixels
        for y in range(bm.h):
            row = px[y * bm.w:(y + 1) * bm.w]
            spans, x = [], 0
            while x < bm.w:
                if row[x] < 0:
                    x += 1
                    continue
                s = x
                while x < bm.w and row[x] >= 0:
                    x += 1
                spans.append((s, bytes(row[s:x])))
            runs.append(spans)
        return cls(bm.w, bm.h, runs, raw, opaque=(bm.kind != 'rle'))

    @classmethod
    def from_data(cls, data):
        k = gfx.sprite_kind(data)
        if k is None:
            return None
        return cls.from_bitmap(gfx.decode(data), data)

    def mirrored(self):
        if self._mirror is None:
            w = self.w
            runs = [[(w - x - len(b), b[::-1]) for x, b in reversed(spans)] for spans in self.runs]
            m = Sprite(w, self.h, runs, self.raw, self.opaque)
            m._mirror = self
            self._mirror = m
        return self._mirror

    def pixel_rows(self):
        """Full rows with -1 for transparent (used for effects)."""
        out = []
        for spans in self.runs:
            row = [-1] * self.w
            for x, b in spans:
                row[x:x + len(b)] = b
            out.append(row)
        return out


def load_sprites(entries):
    return [Sprite.from_data(e) for e in entries]


class Surface:
    """An 8-bit image with clipped sprite blitting."""
    def __init__(self, w, h, fill=0):
        self.w, self.h = w, h
        self.buf = bytearray([fill]) * (w * h)

    def clear(self, c=0):
        self.buf[:] = bytes([c]) * (self.w * self.h)

    def blit(self, spr, x, y, clip=None):
        """Draw sprite `spr` with its top-left corner at (x, y)."""
        if spr is None:
            return
        cx0, cy0, cx1, cy1 = clip or (0, 0, self.w, self.h)
        buf, pitch = self.buf, self.w
        y0 = max(y, cy0)
        y1 = min(y + spr.h, cy1)
        if y0 >= y1 or x >= cx1 or x + spr.w <= cx0:
            return
        runs = spr.runs
        if cx0 <= x and x + spr.w <= cx1:          # no horizontal clipping
            for yy in range(y0, y1):
                base = yy * pitch + x
                for sx, b in runs[yy - y]:
                    p = base + sx
                    buf[p:p + len(b)] = b
            return
        for yy in range(y0, y1):
            base = yy * pitch
            for sx, b in runs[yy - y]:
                a = x + sx
                e = a + len(b)
                if e <= cx0 or a >= cx1:
                    continue
                if a < cx0:
                    b = b[cx0 - a:]
                    a = cx0
                if e > cx1:
                    b = b[:cx1 - a]
                buf[base + a:base + a + len(b)] = b

    def copy_from(self, src, sx, sy, w, h, dx, dy):
        """Copy a rectangle from another Surface (opaque)."""
        for r in range(h):
            s = (sy + r) * src.w + sx
            d = (dy + r) * self.w + dx
            self.buf[d:d + w] = src.buf[s:s + w]

    def fill_rect(self, x, y, w, h, c):
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + w), min(self.h, y + h)
        if x0 >= x1:
            return
        row = bytes([c]) * (x1 - x0)
        for yy in range(y0, y1):
            p = yy * self.w + x0
            self.buf[p:p + len(row)] = row


class Palette:
    """256 colours as 6-bit VGA values, plus fast index->RGB tables."""
    def __init__(self):
        self.vga = [[0, 0, 0] for _ in range(256)]
        self._tables = None

    def set_chunk(self, data):
        first, count = data[0], data[1] or 256
        for i in range(count):
            if first + i < 256:
                self.vga[first + i] = list(data[2 + 3 * i:5 + 3 * i])
        self._tables = None

    def set_range(self, first, rgb6_list):
        for i, c in enumerate(rgb6_list):
            if first + i < 256:
                self.vga[first + i] = list(c)
        self._tables = None

    def copy(self):
        p = Palette()
        p.vga = [list(c) for c in self.vga]
        return p

    def tables(self, level=63):
        """bytes.translate() tables for R, G and B (optionally faded)."""
        if self._tables is None or self._tables[0] != level:
            r = bytes(min(255, c[0] * level // 63 * 255 // 63) for c in self.vga)
            g = bytes(min(255, c[1] * level // 63 * 255 // 63) for c in self.vga)
            b = bytes(min(255, c[2] * level // 63 * 255 // 63) for c in self.vga)
            self._tables = (level, r, g, b)
        return self._tables[1:]
