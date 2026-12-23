"""Access to a Backstage game folder: resources and the program's data segment.

Nothing from the game is bundled with the port. Everything is read from the
folder the player points us at, which may be the original release or a build
made with the translation toolkit.
"""
import os

from bslib import exe as bexe
from bslib import fgroup, gfx, rib

# DS offsets of two file-name strings; used to find DGROUP inside the image
_DS_SIGNATURES = ((0x1AFA, b'RESOURCE\\LEVL%02d.DAT\0'),
                  (0x1B10, b'RESOURCE\\PLAYER.DAT\0'))


class GameFolderError(Exception):
    pass


def _find_ci(folder, name):
    """Case-insensitive lookup of `name` inside `folder`."""
    try:
        for f in os.listdir(folder):
            if f.upper() == name.upper():
                return os.path.join(folder, f)
    except OSError:
        pass
    return None


def looks_like_game(folder):
    return bool(folder and _find_ci(folder, 'XP00.EXE') and _find_ci(folder, 'RESOURCE'))


class GameData:
    def __init__(self, root):
        root = os.path.abspath(root)
        exe_path = _find_ci(root, 'XP00.EXE')
        res = _find_ci(root, 'RESOURCE')
        if not exe_path or not res:
            raise GameFolderError('%s does not look like a Backstage folder '
                                  '(XP00.EXE and RESOURCE\\ are needed)' % root)
        self.root, self.res = root, res
        with open(exe_path, 'rb') as f:
            raw = f.read()
        self.exe = bexe.unpack(raw) if bexe.is_packed(raw) else raw
        self._load_ds()
        self._cache = {}

    # ---------------------------------------------------------------- program
    def _load_ds(self):
        mz = bexe.MZ(self.exe)
        img = mz.image
        base = None
        try:
            seg = mz.dgroup()
            if all(img[seg * 16 + o:seg * 16 + o + len(s)] == s for o, s in _DS_SIGNATURES):
                base = seg * 16
        except Exception:
            pass
        if base is None:                       # fall back to a signature search
            off, sig = _DS_SIGNATURES[0]
            p = img.find(sig)
            while p >= 0:
                b = p - off
                o2, s2 = _DS_SIGNATURES[1]
                if b >= 0 and img[b + o2:b + o2 + len(s2)] == s2:
                    base = b
                    break
                p = img.find(sig, p + 1)
        if base is None:
            raise GameFolderError('could not locate the data segment in XP00.EXE')
        self.image = bytes(img)
        self.dgroup = base >> 4
        ds = bytearray(img[base:base + 0x10000])
        ds += bytes(0x10000 - len(ds))
        self.ds_image = bytes(ds)

    def ds_string(self, off, enc='cp437'):
        """Zero-terminated string from the original data segment."""
        e = self.ds_image.index(b'\0', off)
        return self.ds_image[off:e].decode(enc, 'replace')

    def far_bytes(self, seg, off, ds=None):
        """Zero-terminated bytes at seg:off (DGROUP pointers read `ds`)."""
        if seg == self.dgroup:
            src, p = (ds if ds is not None else self.ds_image), off
        else:
            src, p = self.image, seg * 16 + off
        e = src.index(0, p)
        return bytes(src[p:e])

    # ---------------------------------------------------------------- resources
    def path(self, name):
        p = _find_ci(self.res, name)
        if not p:
            raise GameFolderError('missing resource %s' % name)
        return p

    def payload(self, name):
        if name not in self._cache:
            with open(self.path(name), 'rb') as f:
                self._cache[name] = rib.unpack_file(f.read())
        return self._cache[name]

    def entries(self, name):
        return fgroup.parse(self.payload(name))

    def exists(self, name):
        return _find_ci(self.res, name) is not None


def sprite_group(blob):
    """Entries of a sprite FGROUP (or a list with one bitmap)."""
    if fgroup.is_fgroup(blob):
        return fgroup.parse(blob)
    return [blob]


def parse_palette_chunk(data):
    return gfx.parse_palette(data)
