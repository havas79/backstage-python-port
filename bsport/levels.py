"""Per-level code: the handlers called from the main loop through the table
at DS:1A8C, plus the routines their records and cells call back.

Each handler is a generator: load, set up records, show the scene, loop
until a door (or something else) ends the visit, then leave.
"""


class Levels:
    # ------------------------------------------------------------ helpers
    def code_table(self):
        """Far pointers found in the original's data -> Python callables."""
        return {
            '08c4:000c': self.door_left,
            '08c4:0047': self.door_right,
            '08c4:0082': self.door_back,
            '09cc:0054': self.car_enter,
            '0dbe:007b': lambda p: self.locked_door(p, 4, -1),
            '0dbe:00bd': lambda p: self.locked_door(p, 4, -2),
            '0dcd:006d': lambda p: self.locked_door(p, 3, -1),
            '0dcd:00af': self.street11_door,
            '0ddf:0075': lambda p: self.locked_door(p, 3, -1),
            '0ddf:00b7': lambda p: self.locked_door(p, 3, -2),
        }

    def handler(self):
        return getattr(self, 'level%d' % self.level)()

    def _start(self):
        self.load_level()
        self.place_player(self.door)

    def mirror_obj(self, i, n=1):
        """Flip level sprites in place (the original rewrites the bitmaps,
        so every record showing them flips too)."""
        for k in range(i, i + n):
            s = self.objspr[k] if 0 <= k < len(self.objspr) else None
            if s is not None:
                m = s.mirrored()
                s.runs, m.runs = m.runs, s.runs

    sfx_on = 1

    def play_sample(self, idx):
        """00B6:05A6 with the level's sample table: SAMPLE.DAT entry idx. The
        original also needs the music flag (DS:00C0); the port has a separate
        sound-effects switch (Sound menu)."""
        if self.mixer and self.sfx_on:
            try:
                self.mixer.play_sfx(self.samples()[idx])
            except IndexError:
                pass

    def samples(self):
        if not hasattr(self, '_samples'):
            from bslib import rib
            try:
                self._samples = [rib.unpack_file(e) for e in self.g.entries('SAMPLE.DAT')]
            except Exception:
                self._samples = []
        return self._samples

    def level_music(self):
        """F06B4D / F044D1: ONGAME.DAT song from the table at DS:1982."""
        if not self.mixer:
            return
        n = 7 if self.b(0x2612) == 0 else self.w(0x1982 + 2 * self.level)
        if n < 0:
            return
        if getattr(self, '_song_idx', None) == n and self.mixer.song is not None:
            return
        self._song_idx = n
        self.play_song(self.song_blob('ONGAME.DAT', n))

    def music_fade_out(self):
        """F06D24: 00B6:0533(1000). The original fades out after every room
        and restarts the song in the next one; as a small upgrade the music
        simply carries on when the next room has the same song."""
        if not self.mixer:
            return
        nxt = 7 if self.b(0x2612) == 0 else self.w(0x1982 + 2 * self.level)
        if self.exit_state in (2, 3) and nxt == getattr(self, '_song_idx', None):
            return
        self._song_idx = None
        self.mixer.fade_out(1000)

    def locked_door(self, p, need, node):
        """Street doors that only open once the story has got far enough."""
        if self.inp & 0x104:
            if self.b(0x2613) < need:
                yield from self.player_say(node, 0, 0, 0)
            else:
                self.set_facing(0)
                self.door = p & 0x3F00
                self.exit_state = 2
            self.flush_input()

    def street11_door(self, p):
        """0DCD:00AF"""
        if self.inp & 0x104:
            s = self.b(0x2613)
            if s < 4:
                node = {0: -2, 1: -3, 2: -4, 3: -5}.get(s, 0)
                if node:
                    yield from self.player_say(node, 0, 0, 0)
            else:
                self.set_facing(0)
                self.door = p & 0x3F00
                self.exit_state = 2
            self.flush_input()

    def talk_anim(self):
        """0AD7:0009 - random mouth frame for the record in DS:278C."""
        # the frame only advances when the random pick hits the current
        # frame (about one call in four); otherwise it stays as it is
        if self.random(0, 3) == self.w(0x2786):
            self.setw(0x2786, (self.w(0x2786) + 1) & 3)
        self.setw(0x278A, self.random(3, 8))
        self.set_rec_sprite(self.w(0x278C), self.w(0x2788) + self.w(0x2786))

    # ================================================================ L0 subway
    def level0(self):
        """F0A51F - riding the subway between the two stations."""
        self._start()
        rec = self.rec
        f13 = self.b(0x2613)
        if 4 <= f13 < 7:
            self.setw(rec(3), 1)
            self.set_rec_sprite(3, 1)
            skip = 3
        else:
            self.setw(rec(3), 0)
            skip = -1
        used1, used2 = 0xFFC0, 0xFFFC
        for i in range(3):
            self.set_rec_sprite(i, 0)
        self.setw(0x2784, 0)
        d = 1 if self.b(0x260C) else -1
        vmax = d * 0x28
        timer = 0
        if self.door == 0xFFFE:
            self.setw(0x2784, 2)
            speed, accel = vmax, 8
        else:
            self.setw(0x2784, 0)
            speed, accel = d, 0xF
        seat = [self.w(0x1D02 + 2 * i) for i in range(6)]
        t14 = [self.w(0x1D14 + 2 * i) for i in range(3)]
        t0e = [self.w(0x1D0E + 2 * i) for i in range(3)]
        di = 0

        def passenger(si_list, mask_name, xs, dx, y, base, mirror, flags_set, fg=False):
            nonlocal di, used1, used2
            for si in si_list:
                if di >= 8:
                    return
                if si == skip:
                    continue
                r = self.random(0, 8)
                m = used1 if mask_name == 1 else used2
                if m & (1 << r):
                    continue
                if mask_name == 1:
                    used1 |= 1 << r
                else:
                    used2 |= 1 << r
                a = rec(4 + di)
                if fg:
                    self.orw(a, 9)
                else:
                    self.orw(a, 1)
                    self.andw(a, 0xFFF7)
                self.setw(a + 2, xs[si] + dx)
                self.setw(a + 4, y)
                if mirror:
                    self.mirror_obj(r + base)
                self.set_rec_sprite(4 + di, r + base)
                di += 1

        passenger(range(5, -1, -1), 1, seat, 0, 0x49, 4, False, 1)
        passenger(range(4, -1, -1), 1, seat, 0x24, 0x49, 4, True, 1)
        passenger(range(4, -1, -1), 2, seat, 0x41, 0x40, 0xA, True, 1)
        passenger(range(4, -1, -1), 2, seat, 0x2E, 0x40, 0xA, False, 1)
        used1 = 0xFFE0
        skip -= 1
        passenger(range(2, -1, -1), 1, t14, 0, 0x40, 0xC, True, 9, fg=True)
        passenger(range(2, -1, -1), 1, t0e, 0, 0x40, 0xC, False, 9, fg=True)
        while di < 8:
            self.orw(rec(4 + di), 8)
            self.andw(rec(4 + di), 0xFFFE)
            di += 1
        rattle = 0x14
        stopwait = 0
        yield from self.enter_scene()
        self.take_ticks()

        def move_walls(t):
            nonlocal timer
            timer -= t
            if timer < 0:
                for si in (2, 1, 0):
                    x = self.w(rec(si) + 2) + speed
                    if x <= -0x80:
                        x += 0x300
                    elif x > 0x280:
                        x -= 0x300
                    self.setw(rec(si) + 2, x)
                timer += accel
                if timer < 0:
                    timer = 0
                return True
            return False

        while True:
            t = self.take_ticks()
            yield from self.update(t)
            rattle -= t
            if rattle < 0:
                self.play_sample(8)
                self.setw(0x2594, 0)
                rattle += accel * 8
            if move_walls(t):
                ph = self.w(0x2784)
                if ph == 0:
                    a = accel
                    accel -= 1
                    if a < 10:
                        self.setw(0x2784, 1)
                elif ph == 1:
                    speed += d
                    if speed == vmax:
                        self.setw(0x2784, 2)
                elif ph == 2:
                    stopwait += 1
                    if stopwait > 0xF:
                        self.play_sample(8)
                        self.setw(0x2594, 0)
                elif ph == 3:
                    if speed == d:
                        self.setw(0x2784, 4)
                    else:
                        speed -= d
                        if speed == d:
                            self.setw(0x2784, 4)
                elif ph == 4:
                    a = accel
                    accel += 1
                    if a > 0x10:
                        self.setw(0x2784, 5)
                elif ph == 5:
                    speed, accel = 0, 0x7FFF
            yield from self.frame()
            if self.exit_state:
                break
        if self.exit_state == 2:
            self.level = self.b(0x260C) + 0xA
            # the train has to brake and stop before you can get off
            while not (self.w(0x2784) == 5 and self.uw(0x2594) >= 0xC8):
                t = self.take_ticks()
                if move_walls(t):
                    ph = self.w(0x2784)
                    if ph == 0:
                        self.setw(0x2784, 4)
                    elif ph in (1, 2):
                        self.setw(0x2784, 4 if speed == d else 3)
                    elif ph == 3:
                        if speed == d:
                            self.setw(0x2784, 4)
                        else:
                            speed -= d
                            if speed == d:
                                self.setw(0x2784, 4)
                    elif ph == 4:
                        a = accel
                        accel += 1
                        if a > 0x10:
                            self.setw(0x2784, 5)
                    elif ph == 5:
                        accel += 1
                yield from self.frame()
        yield from self.leave_scene()

    # ================================================================ L1 flat
    def level1(self):
        """F0AE08 - the player's flat."""
        if self.b(0x2612) != 4:
            self.start_demo(0)
        self._start()
        for r in range(3):
            self.set_rec_sprite(r, r)
        self.setw(0x2788, 3)
        self.setw(0x278C, 3)
        self.set_rec_sprite(3, 3)
        self.set_rec_sprite(5, 9)
        self.set_rec_sprite(6, 0xD)
        f13 = self.b(0x2613)
        if f13 < 9:
            self.rec_show(6)
        else:
            self.rec_show(6, False)
            if f13 == 9 and self.b(0x2614) == 2:
                self.setb(0x2613, 0xA)
        f17 = self.b(0x2617)
        self.rec_show(2, f17 < 2 or f17 == 3)
        f13 = self.b(0x2613)
        if f13 == 3:
            self.rec_show(4)
            self.set_rec_sprite(4, 7)
        elif f13 == 7:
            self.rec_show(4)
            self.set_rec_sprite(4, 8)
        else:
            self.rec_show(4, False)
        yield from self.enter_scene()
        if self.b(0x2612) != 4:
            self.setw(0x278C, 5)
            self.setw(0x2788, 9)
            self.rec_show(5)
            yield from self.npc_say(-0x15, 2, 5, 0, 0)
            self.setb(0x2612, 1)
            self.start_demo(0)

        def tick(t):
            r = self.w(0x278C)
            if r in (3, 5) and self.rec_flags(r) & 1:
                self.setw(0x278A, self.w(0x278A) - t)
                if self.w(0x278A) < 0:
                    self.talk_anim()
        yield from self.standard_loop(tick)
        if self.exit_state == 2:
            self.level = 0xA
        yield from self.leave_scene()

    # ================================================================ L2 workshop
    def level2(self):
        """F0B622 - car workshop with the roll-up door."""
        self._start()
        s = self.b(0x2621)
        if s == 0:
            self.setw(0x2790, 0x42)
            self.setw(0x1E06, 0x36)
            self.setw(0x1E0A, 0x7A)
        else:
            if s == 1:
                self.setb(0x2621, 2)
            self.setw(0x2790, 0)
            self.setw(0x1E06, 0x78)
            self.setw(0x1E0A, 0x38)
        self.set_rec_sprite(0, 5 if self.b(0x2615) >= 3 else 0)
        s10 = self.objspr[10]
        self.setw(0x1E08, s10.w if s10 else 0)
        self.recdraw[self.rec(1)] = self.draw_garage_door
        self.setw(0x2798, 0)
        self.setw(0x2796, 0)
        self.setw(0x278E, 0)
        yield from self.enter_scene()

        def tick(t):
            if self.w(0x2798):
                self.setw(0x2794, self.w(0x2794) - t)
                if self.w(0x2794) < 0:
                    self.andw(0x2796, 3)
                    if self.w(0x2796) != 0:
                        self.setw(0x2796, self.w(0x2796) + 1)
                    else:
                        self.setw(0x2798, self.w(0x2798) - 1)
                        if self.w(0x2798) != 0:
                            self.setw(0x2796, self.w(0x2796) + 1)
                    if self.w(0x2796) == 2:
                        self.play_sample(3)
                    self.set_rec_sprite(0, self.w(0x2796))
                    self.setw(0x2794, self.random(0xF, 0x23))
            elif self.b(0x2615) == 3:
                self.setw(0x2792, self.w(0x2792) - t)
                if self.w(0x2792) < 0:
                    self.setw(0x2796, self.w(0x2796) ^ 1)
                    self.set_rec_sprite(0, self.w(0x2796) + 5)
                    self.setw(0x2792, self.random(5, 0x28))
            s = self.b(0x2621)
            if s == 1:
                self.exit_state = 0
                self.setw(0x2794, self.w(0x2794) - t)
                if self.w(0x2794) < 0:
                    h = self.w(0x2790) - 1
                    self.setw(0x2790, h)
                    self.setw(0x1E06, 0xB0 - (h + 0x38))
                    self.setw(0x1E0A, h + 0x38)
                    if h == 0:
                        self.setb(0x2621, self.b(0x2621) + 1)
                    else:
                        if h == 0x3C:
                            self.play_sample(5)
                        self.setw(0x2794, self.w(0x2794) + 0xA)
            elif s == 3:
                if self.w(0x278E) > 0:
                    self.setw(0x278E, self.w(0x278E) - t)
        yield from self.standard_loop(tick)
        if self.exit_state == 2:
            self.level = 0xA
        yield from self.leave_scene()

    def draw_garage_door(self, sc, cam):
        """0B62:01E3"""
        o = self.objspr
        si = self.w(0x2790)
        if si > 0:
            if si > 0x18:
                if si > 0x30:
                    sc.blit(o[11], 0x139 - cam, 0xB0 - si)
                    sc.blit(o[11], 0x162 - cam, 0xB0 - si)
                    si = 0x30
                sc.blit(o[12], 0x139 - cam, 0xB0 - si)
                sc.blit(o[12], 0x162 - cam, 0xB0 - si)
                si = 0x18
            sc.blit(o[13], 0x139 - cam, 0xB0 - si)
            sc.blit(o[13], 0x162 - cam, 0xB0 - si)
        y = self.w(0x1E06)
        sc.blit(o[10], 0x129 - cam, y + 0x31)
        sc.blit(o[9], 0x149 - cam, y)
        k = 8 if self.b(0x2621) in (3, 4, 5) else 7
        sc.blit(o[k], 0x129 - cam, y)

    # ================================================================ L3 magazine
    def level3(self):
        """F0BAE6 - LIVECLUB magazine office."""
        self._start()
        self.set_rec_sprite(0, 0)
        self.set_rec_sprite(1, 4)
        for a in (0x27A0, 0x27A2, 0x279C, 0x279A, 0x279E):
            self.setw(a, 0)
        yield from self.enter_scene()

        def pick(mask=None):
            r = self.random(0, 3)
            if mask:
                r &= mask
            if r == self.w(0x279A):
                self.setw(0x279A, self.w(0x279A) ^ 2)
            else:
                self.setw(0x279A, r)

        def tick(t):
            self.setw(0x279C, self.w(0x279C) - t)
            if self.w(0x279C) < 0:
                pick()
                self.setw(0x279C, self.random(0x3C, 0x78))
                self.set_rec_sprite(0, self.w(0x279A))
            m = self.w(0x27A2)
            if m in (0, 1, 2):
                self.setw(0x279C, self.w(0x279C) - t)
                if self.w(0x279C) < 0:
                    if m == 0:
                        pick()
                        self.setw(0x279C, self.random(0x14, 0x28))
                        self.set_rec_sprite(1, self.w(0x279A) + 4)
                    elif m == 1:
                        pick()
                        self.setw(0x279C, self.random(0xC, 0x19))
                        self.set_rec_sprite(1, self.w(0x279A) + 8)
                    else:
                        pick(2)
                        self.setw(0x279C, self.random(0xC8, 0x1F4))
                        self.set_rec_sprite(1, self.w(0x279A) + 8)
        yield from self.standard_loop(tick)
        if self.exit_state == 2:
            self.level = 0xA
        yield from self.leave_scene()

    # ================================================================ L4 pizzeria
    def level4(self):
        """F0BDCF - pizzeria with two waiters."""
        self._start()
        rec = self.rec
        if self.b(0x2613) == 0xB:
            self.setw(rec(0), 1)
            self.set_rec_sprite(0, 1)
        else:
            self.setw(rec(0), 0)
        self.setw(rec(12) + 2, 0x1F0)
        self.setw(rec(13) + 2, 0x270)
        self.setw(rec(1), 1)
        self.set_rec_sprite(1, 4)
        self.set_rec_sprite(12, 5)
        self.set_rec_sprite(13, 5)
        for a in (0x1F7E, 0x1F80, 0x1F76, 0x1F78):
            self.setw(a, 0)
        for si in range(11, 1, -1):
            self.andw(rec(si), 0xFFFE)
        for si in range(0x1B, 0x15, -1):
            r = self.random(2, 0xB)
            if not self.rec_flags(r) & 1:
                self.orw(rec(r), 1)
                if r >= 7:
                    self.mirror_obj(si)
                self.set_rec_sprite(r, si)
        yield from self.enter_scene()

        def tick(t):
            for i in (0, 1):
                a = 0x1F76 + 2 * i
                self.setw(a, self.w(a) - t)
                if self.w(a) < 0:
                    self.l4_waiter(i)
        yield from self.standard_loop(tick)
        if self.exit_state == 2:
            self.level = 0xB
        yield from self.leave_scene()

    def l4_waiter(self, i):
        """0BDC:02C9 - waiter i walks between the tables."""
        r = 12 + i
        st_a, dir_a, fr_a, tm_a = 0x1F7E + 2 * i, 0x1F72 + 2 * i, 0x1F7A + 2 * i, 0x1F76 + 2 * i
        st = self.w(st_a)
        if st not in (0, 1, 2):
            return
        if st in (0, 1):
            if st == 1 or self.random(0, 5) >= 4:
                self.setw(dir_a, self.w(dir_a) ^ 1)
            self.setw(st_a, 2)
            self.setw(fr_a, 0xE)
        d = 4 if self.w(dir_a) else -4
        x = self.w(self.rec(r) + 2)
        fr = self.w(fr_a) + 1
        self.setw(fr_a, fr)
        k = fr - 3
        if k in (0, 4):
            di = 2
            if x in (0x170, 0x2C0):
                di = 1
            elif x in (0x1B0, 0x1F0, 0x270):
                if self.random(0, 9) > 7:
                    di = 0
            if di != 2:
                self.setw(st_a, di)
                self.set_rec_sprite(r, 5)
                self.setw(tm_a, self.random(0x64, 0x12C))
                return
            self.setw(fr_a, self.w(fr_a) & 7)
        elif k in (5, 12):
            self.setw(fr_a, self.w(fr_a) & 7)
        self.setw(self.rec(r) + 2, x + d)
        self.set_rec_sprite(r, self.w(fr_a) + (6 if d > 0 else 0xE))
        self.setw(tm_a, self.w(tm_a) + self.w(0x1F82 + 2 * i))

    # ================================================================ L5 shop
    def level5(self):
        """F0C287 - LIVECLUB shop."""
        self._start()
        self.setb(0x261B, 0)
        self.set_rec_sprite(0, 0)
        yield from self.enter_scene()
        self.setw(0x27AA, 0)
        self.setw(0x27A8, 0)

        def tick(t):
            m = self.w(0x27A8)
            if m in (1, 2):
                self.setw(0x27AA, self.w(0x27AA) - t)
                if self.w(0x27AA) < 0:
                    self.set_rec_sprite(0, self.random(0, 4 if m == 1 else 1))
                    self.setw(0x27AA, self.random(0xF, 0x23))
        yield from self.standard_loop(tick)
        if self.exit_state == 2:
            self.level = 0xB
        yield from self.leave_scene()

    # ================================================================ L6 store
    def level6(self):
        """F0C54D - Kaufrausch department store (lifts and a salesman)."""
        self._start()
        rec = self.rec
        self.set_rec_sprite(0, 0)
        self.set_rec_sprite(1, 6)
        self.set_rec_sprite(2, 0xA)
        s11 = self.objspr[11]
        self.setw(0x201C, s11.w if s11 else 0)
        self.setw(0x2008, s11.w if s11 else 0)
        self.recdraw[rec(3)] = lambda sc, cam: self.draw_lift(sc, cam, self.w(0x2006))
        self.recdraw[rec(4)] = lambda sc, cam: self.draw_lift(sc, cam, self.w(0x201A))
        if self.b(0x2613) == 0 and self.b(0x261D) != 0:
            self.orw(rec(5), 3)
            self.setw(0x27C4, 1)
        else:
            self.andw(rec(5), 0xFFFC)
            self.setw(0x27C4, 0)
        self.set_rec_sprite(5, 0x19)
        self.setw(rec(5) + 4, 0xB0 - self.w(rec(5) + 8))
        self.setw(0x27BA, 0)
        self.setw(0x27B6, 0)
        self.setw(0x27B4, 0)
        self.setw(0x27C0, 1)
        yield from self.enter_scene()

        def tick(t):
            m = self.w(0x27B4)
            if m in (1, 2):
                self.setw(0x27B2, self.w(0x27B2) - t)
                if self.w(0x27B2) < 0:
                    if m == 1:
                        self.set_rec_sprite(1, self.random(0, 3) + 6)
                        self.setw(0x27B2, self.random(0xA, 0x14))
                    else:
                        self.set_rec_sprite(1, self.random(0, 1) * 3 + 6)
                        self.setw(0x27B2, self.random(0x32, 0xC8))
            m = self.w(0x27BA)
            if m == 0:
                x0 = self.w(0x1FC8)
                if self.px + self.py < x0:
                    di = 0
                elif self.px - self.py > x0:
                    di = 2
                else:
                    di = 1
                if self.w(0x27B6) != di:
                    self.setw(0x27B6, di)
                    self.set_rec_sprite(0, di)
            elif m in (1, 2):
                self.setw(0x27B8, self.w(0x27B8) - t)
                if self.w(0x27B8) < 0:
                    if m == 1:
                        self.set_rec_sprite(0, self.random(0, 5))
                        self.setw(0x27B8, self.random(0x28, 0x3C))
                    else:
                        self.set_rec_sprite(0, self.random(0, 2))
                        self.setw(0x27B8, self.random(0x3C, 0x64))
            m = self.w(0x27C4)
            x = self.w(rec(5) + 2)
            if m == 1:
                if self.w(0x27BE):
                    self.l6_walker(t)
                elif self.w(0x27C0) == 1 and x > 0x35C:
                    self.orw(0x27BE, 1)
                elif self.w(0x27C0) == 3 and x < 0x32:
                    self.orw(0x27BE, 1)
                else:
                    self.orw(0x27BE, 2)
            elif m == 2:
                if self.w(0x27BE):
                    self.l6_walker(t)
                elif self.facing != 2:
                    self.setw(0x27C2, self.w(0x27C2) - t)
                    if self.w(0x27C2) < 0:
                        self.setw(0x27BC, self.w(0x27BC) ^ 3)
                        self.set_rec_sprite(5, self.w(0x27BC) + 0x19)
                        self.setw(0x27C2, self.random(0xF, 0x28))
            elif m == 3:
                if self.w(0x27BE):
                    self.l6_walker(t)
                elif self.w(0x27BC) == 0xA:
                    self.setw(0x27BC, 9)
                    self.set_rec_sprite(5, 9 + 0x19)
            elif m == 4:
                if self.w(0x27BE):
                    self.l6_walker(t)
                elif self.w(0x27C0) == 1:
                    self.orw(0x27BE, 1)
                elif x < 0x3A2:
                    self.orw(0x27BE, 2)
                else:
                    self.andw(rec(5), 0xFFFE)
                    self.setw(0x27C4, 0)
        yield from self.standard_loop(tick)
        if self.exit_state == 2:
            self.level = 0xB
        yield from self.leave_scene()

    def draw_lift(self, sc, cam, y, spr=0xB):
        """0C54:065E - lift cabin: a top piece and seven segments."""
        o = self.objspr
        sc.blit(o[spr], 0x164 - cam, y)
        y += 6
        for _ in range(7):
            sc.blit(o[spr + 1], 0x164 - cam, y)
            y += 8

    def l6_walker(self, t):
        """0C54:0A57 - the salesman walking along the floor."""
        self.setw(0x27C2, self.w(0x27C2) - t)
        if self.w(0x27C2) >= 0:
            return
        xa = self.rec(5) + 2
        if self.w(0x27BE) & 2:
            k = self.w(0x27BC)
            if k <= 7:
                if k in (2, 6):
                    self.andw(0x27BE, 0xFFFD)
                self.setw(0x27BC, (k + 1) & 7)
                self.setw(xa, self.w(xa) + (-6 if self.w(0x27C0) == 3 else 6))
            elif k == 8:
                self.setw(0x27BC, 0)
                if self.w(0x27C0) == 3:
                    self.setw(xa, self.w(xa) - 0xA)
            elif k in (9, 10):
                self.setw(0x27BC, 0)
                if self.w(0x27C0) == 3:
                    self.setw(xa, self.w(xa) - 0x10)
            self.setw(0x27C2, self.w(0x27C2) + 0x14)
        elif self.w(0x27BE) & 1:
            k = self.w(0x27BC)
            if k < 8:
                self.setw(0x27BC, 9)
            elif k == 9:
                self.setw(0x27BC, 8)
            else:
                self.setw(0x27BC, 9)
                self.mirror_obj(25, 11)
                self.setw(0x27C0, self.w(0x27C0) ^ 2)
                self.andw(0x27BE, 0xFFFE)
            self.setw(0x27C2, self.w(0x27C2) + 0x28)
        else:
            if self.facing == 2:
                self.setw(0x27BC, 8)
            elif self.w(0x27BC) <= 8:
                self.setw(0x27BC, 9)
            self.setw(0x27C2, 0)
            self.setw(0x27BE, 0)
        self.set_rec_sprite(5, self.w(0x27BC) + 0x19)

    # ================================================================ L7 radio
    def level7(self):
        """F0D0BF - radio station."""
        self._start()
        self.set_rec_sprite(0, 0)
        self.set_rec_sprite(1, 4)
        self.set_rec_sprite(2, 8)
        st = {'blink': 0, 'a': 0}
        self.setw(0x27C8, 0)
        self.setw(0x27C6, 0)
        yield from self.enter_scene()

        def tick(t):
            st['blink'] -= t
            if st['blink'] < 0:
                self.setw(self.rec(2), self.uw(self.rec(2)) ^ 1)
                st['blink'] += 0x3C
            st['a'] -= t
            if st['a'] < 0:
                self.set_rec_sprite(0, self.random(0, 3))
                st['a'] = self.random(0xF, 0x1E)
            if self.w(0x27C8):
                self.setw(0x27C6, self.w(0x27C6) - t)
                if self.w(0x27C6) < 0:
                    self.set_rec_sprite(1, self.random(0, 3) + 4)
                    self.setw(0x27C6, self.random(0xA, 0x1E))
        yield from self.standard_loop(tick)
        if self.exit_state == 2:
            self.level = 0xC
        yield from self.leave_scene()

    # ================================================================ L8 concert hall
    def level8(self):
        """F0D2A2 - concert hall."""
        self._start()
        if self.b(0x2618) < 3:
            self.rec_show(0)
            self.set_rec_sprite(0, 0)
        else:
            self.rec_show(0, False)
        self.setw(0x27CA, 1)
        yield from self.enter_scene()

        def tick(t):
            if self.w(0x27CE):
                self.setw(0x27CC, self.w(0x27CC) - t)
                if self.w(0x27CC) < 0:
                    self.set_rec_sprite(0, self.random(0, 3))
                    self.setw(0x27CC, self.w(0x27CC) + self.random(0x19, 0x28))
        yield from self.standard_loop(tick)
        if self.exit_state == 2:
            self.level = 0xC
        yield from self.leave_scene()

    # ================================================================ L9 pool
    def level9(self):
        """F0D4B5 - swimming pool."""
        self._start()
        rec = self.rec
        if self.b(0x261A) < 2:
            self.orw(rec(4), 3)
            self.set_rec_sprite(4, 0xC)
            self.setw(0x27D8, 1)
            self.setw(0x27D4, 1)
        else:
            self.andw(rec(4), 0xFFFC)
            self.setw(0x27D8, 0)
        self.setw(0x27DA, 1 if self.b(0x261A) != 3 else 0)
        self.set_rec_sprite(0, 0)
        self.set_rec_sprite(1, 3)
        si = self.random(0, 0xA)
        if si > 7:
            self.andw(rec(2), 0xFFFE)
        else:
            self.l9_swimmer(2, si)
            si &= 3
        dx = self.random(0, 8)
        if dx > 7 or (dx & 3) == si:
            self.andw(rec(3), 0xFFFE)
        else:
            self.l9_swimmer(3, dx)
        yield from self.enter_scene()
        for a in (0x27D6, 0x27DE, 0x27E0, 0x27DC):
            self.setw(a, 0)

        def tick(t):
            m = self.w(0x27D8)
            if m == 1:
                if self.w(0x27D2):
                    self.l9_walker(t)
                else:
                    x = self.w(rec(4) + 2)
                    if (self.w(0x27D4) == 1 and x > 0x44C) or (self.w(0x27D4) == 3 and x < 0x1F4):
                        self.orw(0x27D2, 1)
                    else:
                        self.orw(0x27D2, 2)
            elif m == 2:
                if self.w(0x27D2):
                    self.l9_walker(t)
                else:
                    self.setw(0x27D6, self.w(0x27D6) - t)
                    if self.w(0x27D6) < 0:
                        self.setw(0x27D0, self.w(0x27D0) ^ 1)
                        self.set_rec_sprite(4, self.w(0x27D0) + 0xC)
                        self.setw(0x27D6, self.random(0xF, 0x28))
            elif m == 3:
                if self.w(0x27D2):
                    self.l9_walker(t)
            if self.w(0x27DE) == 1:
                self.setw(0x27E0, self.w(0x27E0) - t)
                if self.w(0x27E0) < 0:
                    self.set_rec_sprite(1, self.random(0, 4) + 3)
                    self.setw(0x27E0, self.random(0x1E, 0x32))
            x0 = self.w(rec(0) + 2)
            if self.px + self.py <= x0:
                s = 2
            elif self.px - self.py >= x0:
                s = 0
            else:
                s = 1
            if s != self.w(0x27DC):
                self.setw(0x27DC, s)
                self.set_rec_sprite(0, s)
        yield from self.standard_loop(tick)
        if self.exit_state == 2:
            self.level = 0xC
        yield from self.leave_scene()

    def l9_swimmer(self, r, v):
        """0D47:0003"""
        self.orw(self.rec(r), 1)
        self.set_rec_sprite(r, (v & 3) + 8)
        if v > 3:
            s = self.recspr.get(self.rec(r))
            if s is not None:
                m = s.mirrored()
                s.runs, m.runs = m.runs, s.runs

    def l9_walker(self, t):
        """0D47:065B - the pool attendant walking up and down."""
        self.setw(0x27D6, self.w(0x27D6) - t)
        if self.w(0x27D6) >= 0:
            return
        xa = self.rec(4) + 2
        if self.w(0x27D2) & 2:
            k = self.w(0x27D0)
            if k in (8, 9):
                self.setw(0x27D0, 0)
                if self.w(0x27D4) == 3:
                    self.setw(xa, self.w(xa) - 0x10)
            elif k <= 7:
                if k in (2, 6):
                    f = self.w(0x27D2)
                    if f & 0x10:
                        if f & 4:
                            self.andw(0x27D2, 0xFFFB)
                        else:
                            self.setw(0x27D2, f ^ 0x14)
                    elif f & 4:
                        self.andw(0x27D2, 0xFFFB)
                    else:
                        self.andw(0x27D2, 0xFFFD)
                self.setw(0x27D0, (self.w(0x27D0) + 1) & 7)
                self.setw(xa, self.w(xa) + (-5 if self.w(0x27D4) == 3 else 5))
            self.setw(0x27D6, self.w(0x27D6) + 0x14)
        elif self.w(0x27D2) & 1:
            if self.w(0x27D0) < 8:
                self.setw(0x27D0, 9)
            else:
                self.mirror_obj(12, 10)
                self.setw(0x27D4, self.w(0x27D4) ^ 2)
                self.andw(0x27D2, 0xFFFE)
            self.setw(0x27D6, self.w(0x27D6) + 0x3C)
        else:
            if self.w(0x27D0) < 8:
                self.setw(0x27D0, 9)
            self.setw(0x27D6, 0)
            self.setw(0x27D2, 0)
        self.set_rec_sprite(4, self.w(0x27D0) + 0xC)

    # ================================================================ streets
    def street_car(self):
        """F09CCC - park the car (record 0)."""
        a = self.rec(0)
        self.set_rec_sprite(0, 0)
        self.setw(a, (self.uw(a) & 0x10) | 9)

    def level10(self):
        """F0DBE1 - street with the flat, workshop and magazine."""
        self._start()
        self.setw(self.rec(0) + 2, 0x33)
        if self.b(0x2612) != 4:
            self.setb(0x2612, 2)
        self.street_car()
        yield from self.enter_scene()
        yield from self.standard_loop()
        if self.exit_state == 2:
            n = (self.door & 0xFFFF) >> 8
            self.level = n
            if n == 0:
                self.setb(0x260C, 1)
            elif n == 4:
                self.level = 0xC
        yield from self.leave_scene()

    def level11(self):
        """F0DCDF - shopping street."""
        self._start()
        yield from self.enter_scene()
        yield from self.standard_loop()
        if self.exit_state == 2:
            n = (self.door & 0xFFFF) >> 8
            if n == 0:
                self.level = 0
                self.setb(0x260C, 0)
            else:
                self.level = n + 3
        yield from self.leave_scene()

    def level12(self):
        """F0DDF3 - street with the radio station, hall and pool."""
        self._start()
        if self.b(0x2612) != 4:
            self.setb(0x2612, 3)
        self.setw(self.rec(0) + 2, 0x60)
        self.street_car()
        yield from self.enter_scene()
        yield from self.standard_loop()
        if self.exit_state == 2:
            n = ((self.door & 0xFFFF) >> 8) + 7
            self.level = 0xA if n == 0xB else n
        yield from self.leave_scene()

    # ---------------------------------------------------------------- the car
    def car_enter(self, p):
        """09CC:0054 - press space at the car to drive to the other street."""
        if not self.inp & 0x100:
            return
        a = self.rec(0)
        self.play_sample(6)
        if self.cam_max > 0x100:
            self.cam_max = 0x100
        self.px, self.py = self.w(a + 2), self.w(a + 4)
        self.pw, self.ph = self.w(a + 6), self.w(a + 8)
        self.cx = self.px >> 4
        self.custom_state = self.car_drive
        self.ready = 0
        self.pframe = -1
        for k, v in ((0x277A, 0), (0x2778, 0x28), (0x2776, 1), (0x2774, 0), (0x2772, 0xA)):
            self.setw(k, v)
        self.orw(a, 4)
        self.recdraw[a] = self.draw_car
        self.pstate = 3
        self.inp = 0

    def draw_car(self, sc, cam):
        """09CC:012E - driver and wheels on top of the car body."""
        o = self.objspr
        x, y = self.px - cam, self.py
        if self.w(0x277A) == 0:
            sc.blit(o[1], x + (self.w(0x2774) & 1) + 0x20, y)
        else:
            sc.blit(o[1], x + 0x20, y)
        wheel = o[self.w(0x2776) + 2]
        sc.blit(wheel, x + 5, y + 0x1A)
        sc.blit(wheel, x + 0x41, y + 0x1A)

    def car_drive(self, t):
        """09CC:01CF - movement state 3 while driving off."""
        self.setw(0x2778, self.w(0x2778) - t)
        if self.w(0x2778) >= 0:
            return
        a = self.rec(0)

        def move(n):
            self.px += n
            self.setw(a + 2, self.px)

        while self.w(0x2778) < 0:
            s = self.w(0x277A)
            wheel = False
            if s == 0:
                self.setw(0x2778, self.w(0x2778) + self.w(0x2774) * 4)
                self.setw(0x2774, self.w(0x2774) + 1)
                if self.w(0x2774) > 5:
                    self.setw(0x277A, s + 1)
                    self.setw(0x2774, 0)
            elif s == 1:
                move(1)
                self.setw(0x2772, self.w(0x2772) - 1)
                if self.w(0x2772) < 5:
                    self.setw(0x277A, 4)
                self.setw(0x2774, self.w(0x2774) + 1)
                if self.w(0x2774) >= 4:
                    self.setw(0x2774, 0)
                    wheel = True
            elif 2 <= s <= 5:
                move(1)
                self.setw(0x277A, s + 1)
                self.setw(0x2774, self.w(0x2774) + 1)
                if self.w(0x2774) >= 4:
                    self.setw(0x2774, 0)
                    wheel = True
            elif s in (6, 7):
                if s == 6:
                    self.setw(0x2772, 9)
                    self.setw(0x277A, 7)
                move(2)
                self.setw(0x2772, self.w(0x2772) - 1)
                if self.w(0x2772) < 5:
                    self.setw(0x277A, self.w(0x277A) + 1)
                self.setw(0x2774, self.w(0x2774) + 1)
                if self.w(0x2774) >= 2:
                    self.setw(0x2774, 0)
                    wheel = True
            elif 8 <= s <= 10:
                move(2)
                self.setw(0x277A, s + 1)
                self.setw(0x2774, self.w(0x2774) + 1)
                if self.w(0x2774) >= 2:
                    self.setw(0x2774, 0)
                    wheel = True
            elif s in (11, 12):
                if s == 11:
                    self.setw(0x2772, 9)
                    self.setw(0x277A, 12)
                move(4)
                self.setw(0x2772, self.w(0x2772) - 1)
                if self.w(0x2772) < 5:
                    self.setw(0x277A, self.w(0x277A) + 1)
                wheel = True
            else:
                move(4)
                wheel = True
            if wheel:
                self.setw(0x2776, (self.w(0x2776) + 1) & 3)
            self.setw(0x2778, self.w(0x2778) + self.w(0x2772))
        self.cx = self.px >> 4
        if self.cam_max + 0x140 < self.px:
            self.exit_state = 2
            self.door = 0x400
        self.cam_check = 1
