"""Music and sound effects through the bundled miniaudio + Nuked-OPL3 library.

The original plays one song (PSM 2.00: an AdLib "PLX" arrangement and a
Sound Blaster "MDH" arrangement in the same file) and one-shot SM8 samples.
Here a mixer thread synthesises the AdLib song live (or plays the digital
arrangement) and adds the effects. Digital (Sound Blaster) songs are rendered
in a separate process, so the work never holds up the game's frames, and are
kept in memory; all songs are rendered ahead as soon as the digital
arrangement is selected.
Everything fails quietly when there is no sound device.
"""
import array
import concurrent.futures
import ctypes
import hashlib
import multiprocessing
import struct
import threading
import time

from bslib import audio, music

RATE = 44100
CHUNK = 512                 # mixed per step (11.6 ms)
RING = RATE // 8            # stream buffer capacity (125 ms): safety margin only
LEAD_MS = 40                # audio kept queued ahead; a new sound is heard this much later


def render_digital(blob):
    """The Sound Blaster (MDH) arrangement of a song as 16-bit PCM at RATE/2,
    every sample doubled (= RATE). Runs in the renderer process."""
    s = music.parse_song(blob)
    mix, length = music.mdh_render(s['mtcv'], s['plx'], s['samples'], rate=RATE // 2)
    peak = max(1.0, max((abs(x) for x in mix), default=1.0))
    f = 30000.0 / peak
    mono = array.array('h', (int(mix[i] * f) for i in range(length)))
    pcm = array.array('h', bytes(4 * length))
    pcm[0::2] = mono
    pcm[1::2] = mono
    return pcm.tobytes()


def song_key(blob):
    return hashlib.blake2b(blob, digest_size=16).digest()


class _Song:
    def __init__(self, kind, loop):
        self.kind, self.loop = kind, loop
        self.pos = 0


class Mixer:
    def __init__(self, mode='adlib'):
        self.mode = mode                   # 'adlib', 'digital' or 'off'
        self.ok = False
        self.song = None
        self.sfx = []                      # [array('h'), position]
        self.music_volume = 1.0
        self.sfx_volume = 1.0
        self.fade = None                   # (remaining samples, total samples)
        self._lock = threading.Lock()
        self._cache = {}                   # SM8 samples (by id) and rendered songs (by content)
        self._pool = None                  # renderer process for digital songs
        self._queue = []                   # [(key, blob)] waiting to be rendered
        self._busy = None                  # key being rendered
        self._wanted = None                # (key, loop) of the song that should be playing
        self._stop = threading.Event()
        self.lead_ms = LEAD_MS
        lib = audio.load()
        if lib is None or mode == 'none':
            return
        try:
            if lib.miniaudio_stream_open(RATE, 1, RING):
                return
        except Exception:
            return
        self.lib = lib
        self._buf = (ctypes.c_short * CHUNK)()
        self.ok = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    # ---------------------------------------------------------------- control
    def close(self):
        self._closing = True
        if self._pool is not None:
            try:
                self._pool.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
        if self.ok:
            self._stop.set()
            self._thread.join(1.0)
            self.lib.miniaudio_stream_close()
            self.ok = False

    def play_song(self, blob, loop=True):
        """00B6:0425 - start a song (MTCVTS blob)."""
        if not self.ok or self.mode == 'off' or not blob:
            return
        try:
            s = music.parse_song(blob)
        except Exception:
            return
        key = song_key(blob)
        with self._lock:
            self.fade = None
            self._wanted = (key, loop) if self.mode == 'digital' else None
            if self.mode == 'digital':
                pcm = self._cache.get(key)
                if pcm is None:
                    self.song = None          # starts as soon as it is rendered
                    self._enqueue([blob], first=True)
                    return
                sg = _Song('pcm', loop)
                sg.pcm = pcm
            else:
                writes, total = music.plx_render_writes(s['plx'])
                sg = _Song('opl', loop)
                sg.sched = audio.schedule(writes, RATE)
                sg.end = max(int(total * RATE), sg.sched[-1][0] + 1 if sg.sched else 1)
                sg.i = 0
                self.lib.miniaudio_opl_reset(RATE)
                self.lib.miniaudio_opl_set_gain(audio.OPL_GAIN)
            self.song = sg

    # ---------------------------------------------------------------- digital renderer
    def prefetch(self, blobs):
        """Render these songs ahead (digital arrangement), in this order."""
        with self._lock:
            self._enqueue([b for b in blobs if b])

    def _enqueue(self, blobs, first=False):
        """(lock held) queue songs that are neither rendered nor queued."""
        new = []
        for b in blobs:
            k = song_key(b)
            if k in self._cache or k == self._busy:
                continue
            self._queue = [(qk, qb) for qk, qb in self._queue if qk != k]
            new.append((k, b))
        self._queue = new + self._queue if first else self._queue + new
        self._next()

    def _next(self):
        """(lock held) start the next render if the renderer is free."""
        if self._busy is not None or not self._queue or getattr(self, '_closing', False):
            return
        k, b = self._queue.pop(0)
        self._busy = k
        try:
            if self._pool is None:
                # a separate process: rendering never competes with the game for
                # the interpreter lock (a thread did, and frames came late)
                self._pool = concurrent.futures.ProcessPoolExecutor(
                    max_workers=1, mp_context=multiprocessing.get_context('spawn'))
            fut = self._pool.submit(render_digital, b)
        except Exception:
            fut = concurrent.futures.Future()       # no processes: render in a thread
            threading.Thread(target=lambda: self._thread_render(fut, b), daemon=True).start()
        fut.add_done_callback(lambda f, k=k: self._rendered(k, f))

    @staticmethod
    def _thread_render(fut, blob):
        try:
            fut.set_result(render_digital(blob))
        except Exception as ex:
            fut.set_exception(ex)

    def _rendered(self, key, fut):
        try:
            data = fut.result()
        except Exception:
            data = None
        with self._lock:
            self._busy = None
            if data is not None:
                pcm = array.array('h')
                pcm.frombytes(data)
                self._cache[key] = pcm
                w = self._wanted
                if w and w[0] == key and self.mode == 'digital' and self.song is None:
                    sg = _Song('pcm', w[1])
                    sg.pcm = pcm
                    self.song = sg
            self._next()

    def stop_song(self):
        """00B6:0584"""
        with self._lock:
            self.song = None
            self.fade = None
            self._wanted = None

    def fade_out(self, ms):
        """00B6:0533 - fade the song out over `ms` milliseconds."""
        with self._lock:
            self._wanted = None
            if self.song is not None:
                n = max(1, int(abs(ms) * RATE / 1000))
                self.fade = [n, n]

    def play_sfx(self, sm8):
        """00B6:05A6 - a one-shot SM8 sample."""
        if not self.ok or not sm8 or sm8[:4] != b'SM8\0':
            return
        key = id(sm8)
        pcm = self._cache.get(key)
        if pcm is None:
            ln, per = struct.unpack_from('<HH', sm8, 6)
            data = sm8[10:10 + ln]
            step = music.sample_rate(per) / RATE
            n = int(ln / step)
            pcm = array.array('h', ((data[int(i * step)] - 128) * 200 for i in range(n)))
            self._cache[key] = pcm
        with self._lock:
            self.sfx.append([pcm, 0])

    # ---------------------------------------------------------------- mixing
    def _music_chunk(self, sg, n):
        """n samples of the current song as an array('h')."""
        if sg.kind == 'pcm':
            out = array.array('h')
            p = sg.pcm
            while len(out) < n:
                take = p[sg.pos:sg.pos + n - len(out)]
                out.extend(take)
                sg.pos += len(take)
                if sg.pos >= len(p):
                    if not sg.loop:
                        break
                    sg.pos = 0
            out.extend([0] * (n - len(out)))
            return out
        lib = self.lib
        base = ctypes.addressof(self._buf)
        done = 0
        while done < n:
            if sg.pos >= sg.end:
                if not sg.loop:
                    ctypes.memset(base + 2 * done, 0, 2 * (n - done))
                    break
                sg.pos, sg.i = 0, 0
                lib.miniaudio_opl_reset(RATE)
                lib.miniaudio_opl_set_gain(audio.OPL_GAIN)
            nxt = sg.sched[sg.i][0] if sg.i < len(sg.sched) else sg.end
            k = min(n - done, max(0, nxt - sg.pos), sg.end - sg.pos)
            if k > 0:
                lib.miniaudio_opl_generate(ctypes.cast(base + 2 * done, ctypes.POINTER(ctypes.c_short)), k, 1)
                done += k
                sg.pos += k
            while sg.i < len(sg.sched) and sg.sched[sg.i][0] <= sg.pos:
                _, reg, val = sg.sched[sg.i]
                lib.miniaudio_opl_write(reg, val)
                sg.i += 1
        return array.array('h', bytes(self._buf)[:2 * n])

    def _run(self):
        lib = self.lib
        out = (ctypes.c_short * CHUNK)()
        while not self._stop.is_set():
            # keep only about lead_ms queued: a sound effect is mixed in behind
            # what is already queued, so a full buffer made it lag the picture
            queued = RING - lib.miniaudio_stream_writable()
            if queued + CHUNK > max(CHUNK, int(self.lead_ms * RATE / 1000)):
                time.sleep(0.002)
                continue
            with self._lock:
                sg = self.song
                mix = self._music_chunk(sg, CHUNK) if sg else None
                vol = self.music_volume
                if mix is not None and self.fade:
                    rem, tot = self.fade
                    vol *= rem / tot
                    rem -= CHUNK
                    if rem <= 0:
                        self.song, self.fade = None, None
                    else:
                        self.fade[0] = rem
                if mix is None:
                    mix = array.array('h', bytes(2 * CHUNK))
                elif vol < 0.999:
                    mix = array.array('h', (int(v * vol) for v in mix))
                if self.sfx:
                    acc = list(mix)
                    keep = []
                    sv = self.sfx_volume
                    for e in self.sfx:
                        pcm, p = e
                        seg = pcm[p:p + CHUNK]
                        for i, v in enumerate(seg):
                            acc[i] += int(v * sv)
                        e[1] = p + len(seg)
                        if e[1] < len(pcm):
                            keep.append(e)
                    self.sfx = keep
                    mix = array.array('h', (32767 if v > 32767 else -32768 if v < -32768 else v for v in acc))
            ctypes.memmove(out, mix.tobytes(), 2 * CHUNK)
            lib.miniaudio_stream_write(out, CHUNK)
