"""Level callbacks: what happens when the player presses space at things,
talks to people or finishes a conversation. Translated from the level
segments 0A51-0DDF of XP00.EXE; each method names its original address.

Conventions of the original kept here:
  * `blk` arguments of the local "say" helpers are passed through `~blk`,
    so helper(n) shows level dialogue block n.
  * conversation callbacks get the event number (1 NPC page, 2 player page,
    3 menu, 4 node param in DS:2638, 5 end).
  * progress bytes live at DS:260C-262B (see README).
"""


def _noop(t):
    """A movement-state-3 handler that does nothing (freezes the player)."""


class LevelCode:
    def level_code_table(self):
        t = {}
        L1 = {
            '0ad7:04e9': self.l1_c0, '0ad7:0516': self.l1_c2, '0ad7:0586': self.l1_c3,
            '0ad7:05e4': self.l1_c4, '0ad7:05fd': self.l1_c5, '0ad7:0652': self.l1_c6,
            '0ad7:067d': self.l1_c7, '0ad7:0708': self.l1_c8, '0ad7:0721': self.l1_c9,
            '0ad7:0776': self.l1_c10, '0ad7:07da': self.l1_c11, '0ad7:086c': self.l1_c12,
        }
        t.update(L1)
        for name in dir(self):
            if name.startswith('_code_'):
                t.update(getattr(self, name)())
        return t

    # ------------------------------------------------------------ shared
    def show_rec(self, r):
        """0AD7:005A and friends: make record r visible."""
        self.orw(self.rec(r), 1)

    def hide(self, r):
        """0AD7:020F"""
        self.andw(self.rec(r), 0xFFFE)

    def say(self, blk, facing, cb=None):
        """Typical local helper: turn, then the player speaks level block blk."""
        if facing is not None:
            self.set_facing(facing)
        self.talk(~blk, self.px + (self.pw >> 1), self.py, cb)

    def took(self):
        self.inp = 0

    # ================================================================ L1 flat
    def l1_anim(self, t):
        """0AD7:0252 - player sitting: alternate two frames."""
        if self.w(0x2786):
            self.setw(0x278A, self.w(0x278A) - t)
            if self.w(0x278A) < 0:
                self.setw(0x278A, self.random(0xA, 0x1E))
                self.set_player_custom(0x11D, 0x20, self.pframe ^ self.w(0x2788), self.l1_anim)

    def l1_cb_item(self, ev):
        """0AD7:0291"""
        if ev == 5:
            if self.w(0x278C) in (0, 1):
                self.play_sample(0)
            self.hide(self.w(0x278C))
        elif ev == 4:
            k = self.misc - 100
            if k in (0, 5, 11, 12, 13):
                self.inv_add(k)
            self.misc = 0

    def l1_cb_tv(self, ev):
        """0AD7:0317 - after watching the video: first story lamp."""
        if ev == 5:
            self.hide(5)
            self.orw(0x2640, 1)
            self.redraw_panel()
            if self.b(0x2620) == 1:
                self.exit_state = 5
            elif self.b(0x2620) == 3:
                self.exit_state = 6

    def l1_cb_front(self, ev):
        """0AD7:0364"""
        if ev == 5:
            self.set_facing(2)

    def l1_cb_front_hide3(self, ev):
        """0AD7:0377"""
        if ev == 5:
            self.set_facing(2)
            self.hide(3)

    def l1_cb_sofa(self, ev):
        """0AD7:0390 - talking on the phone from the sofa."""
        if ev == 1:
            self.setw(0x2786, 0)
            self.set_player_custom(0x11D, 0x20, -0xF, self.l1_anim)
        elif ev == 4:
            if self.misc == 4:
                self.setb(0x2613, 3)
            self.misc = 0
        elif ev == 5:
            self.set_facing(2)
            self.ready = 1
        else:
            self.setw(0x278A, 0)
            self.setw(0x2786, 1)

    def l1_say_item(self, blk, r):
        """0AD7:0455"""
        self.set_facing(0)
        self.setw(0x278C, r)
        self.setw(0x278A, 0)
        self.talk(~blk, self.px + (self.pw >> 1), self.py, self.l1_cb_item)

    def l1_say_sofa(self, blk):
        """0AD7:0492"""
        self.set_facing(2)
        self.setw(0x278A, 0)
        self.setw(0x2786, 0)
        self.setw(0x2788, 1)
        self.set_player_custom(0x11D, 0x20, -0xF, self.l1_anim)
        self.talk(~blk, self.px + self.pw, self.py - 5, self.l1_cb_sofa)

    def l1_c0(self, p):
        """0AD7:04E9"""
        if self.inp & 0x100 and self.b(0x2614) == 0:
            self.say(0xB, 0)
            self.inv_add(9)
            self.setb(0x2614, 1)
            self.took()

    def l1_c2(self, p):
        """0AD7:0516"""
        if not self.inp & 0x100:
            return
        s = self.b(0x2613)
        if s == 0:
            self.say(0, 2)
        elif s == 1:
            self.inv_remove(1)
            self.setw(0x2788, 3)
            self.show_rec(3)
            self.set_facing(2)
            self.set_player_custom(0x24, 0x27, -0x12, _noop)
            self.player_say(-2, -1, self.l1_cb_front_hide3)
            self.setb(0x2613, 2)
        else:
            return
        self.took()

    def l1_c3(self, p):
        """0AD7:0586"""
        if not self.inp & 0x100:
            return
        if self.b(0x2613) < 4:
            self.say(0x15, 2)
        elif self.b(0x260D) == 0:
            self.inv_remove(0)
            self.setw(0x278C, 5)
            self.setw(0x2788, 9)
            self.show_rec(5)
            self.player_say(-0xF, 0, self.l1_cb_tv)
            self.setb(0x260D, 1)
            self.setb(0x2620, self.b(0x2620) + 1)
        else:
            return
        self.took()

    def l1_c4(self, p):
        """0AD7:05E4"""
        if self.inp & 0x100:
            self.say(7, 2)
            self.took()

    def l1_c5(self, p):
        """0AD7:05FD"""
        if not self.inp & 0x100:
            return
        s = self.b(0x2613)
        if s == 2:
            self.l1_say_sofa(0xC)
        elif s == 8:
            self.inv_remove(0xD)
            self.l1_say_item(0x10, 6)
            self.setb(0x2613, 9)
        elif s == 0xA:
            self.l1_say_sofa(0x13)
            self.setb(0x2613, 0xB)
        else:
            return
        self.took()

    def l1_c6(self, p):
        """0AD7:0652"""
        if self.inp & 0x100 and self.b(0x2613) >= 9:
            self.say(0x12 if self.b(0x2613) == 0xA else 0x11, 0)
            self.took()

    def l1_c7(self, p):
        """0AD7:067D"""
        if not self.inp & 0x100:
            return
        self.show_rec(1)
        self.play_sample(2)
        s = self.b(0x2617)
        if s in (1, 2):
            self.inv_add(6)
            self.inv_add(8)
            self.l1_say_item(4, 1)
            self.setb(0x2617, 3 if s == 1 else 4)
        else:
            self.l1_say_item(3, 1)
        self.took()

    def l1_c8(self, p):
        """0AD7:0708"""
        if self.inp & 0x100:
            self.say(2, 2)
            self.took()

    def l1_c9(self, p):
        """0AD7:0721"""
        if self.inp & 0x100:
            self.set_facing(2)
            self.set_player_custom(0x26, 0x8A, -0x11, _noop)
            self.talk(-0x17, self.px + (self.pw >> 1), self.py, self.l1_cb_front)
            self.setb(0x2616, 0)
            self.took()

    def l1_c10(self, p):
        """0AD7:0776"""
        if not self.inp & 0x100:
            return
        s = self.b(0x2617)
        if s in (1, 3):
            self.hide(2)
            self.inv_add(7)
            self.say(6, 0)
            self.setb(0x2617, 2 if s == 1 else 4)
        elif s == 0:
            self.say(5, 0)
        else:
            return
        self.took()

    def l1_c11(self, p):
        """0AD7:07DA"""
        if not self.inp & 0x100:
            return
        if self.b(0x2615) == 1:
            self.inv_add(3)
            self.show_rec(0)
            self.play_sample(2)
            self.l1_say_item(0xA, 0)
            self.setb(0x2615, 2)
        elif self.b(0x2616) == 0:
            self.show_rec(0)
            self.play_sample(2)
            self.l1_say_item(8, 0)
            self.setb(0x2616, 1)
        else:
            self.say(9, 2)
        self.took()

    def l1_c12(self, p):
        """0AD7:086C"""
        if not self.inp & 0x100:
            return
        s = self.b(0x2613)
        if s == 3:
            self.l1_say_item(0xD, 4)
            self.setb(0x2613, 4)
            self.took()
        elif s == 7:
            self.l1_say_item(0xF, 4)
            self.setb(0x2613, 8)
            self.took()

    # ================================================================ shared story helpers
    def task_done(self, lamp):
        """Common tail of the five tasks: light a lamp on the panel and
        count it; the 1st and 3rd completed task trigger an interlude."""
        self.orw(0x2640, lamp)
        self.redraw_panel()
        self.setb(0x2620, self.b(0x2620) + 1)
        self.check_interlude()

    def check_interlude(self):
        if self.b(0x2620) == 1:
            self.exit_state = 5
        elif self.b(0x2620) == 3:
            self.exit_state = 6

    # ================================================================ L0 subway
    def _code_l0(self):
        return {'0a51:06eb': self.l0_c1}

    def l0_talk(self, blk):
        """0A51:06B0 - talk to the busker in the train."""
        self.set_facing(1)
        self.set_player_custom(0x19E, 0x49, -4, self.l0_anim)
        self.talk(~blk, 0x1B8, 0x49, self.l0_cb)

    def l0_anim(self, t):
        """0A51:0741 - the busker plays while he talks."""
        if self.w(0x277E):
            self.setw(0x277C, self.w(0x277C) - t)
            if self.w(0x277C) < 0:
                a = self.rec(3)
                cur = self.recspr.get(a)
                self.recspr[a] = self.objspr[2] if cur is self.objspr[1] else self.objspr[1]
                self.setw(0x277C, self.random(5, 0x19))

    def l0_cb(self, ev):
        """0A51:0791"""
        if ev == 1:
            self.setw(0x277E, 1)
            self.setw(0x277C, 0)
            return
        if ev == 5:
            self.start_demo(1)
            self.setw(0x2784, 3 if self.w(0x2784) > 0 else 4)
            self.set_facing(1)
        self.recspr[self.rec(3)] = self.objspr[1]
        self.setw(0x277E, 0)

    def l0_c1(self, p):
        """0A51:06EB"""
        if self.inp & 0x100:
            s = self.b(0x2613)
            if 4 <= s <= 6:
                self.l0_talk(s - 4)
                self.setb(0x2613, s + 1)
                self.took()
            elif s == 7:
                self.took()

    # ================================================================ L2 workshop
    def _code_l2(self):
        return {'0b62:032f': self.l2_c0, '0b62:03b7': self.l2_c1,
                '0b62:0449': self.l2_c3, '0b62:04a0': self.l2_c4}

    def l2_c0(self, p):
        """0B62:032F - the car lift."""
        if not self.inp & 0x100:
            return
        s = self.b(0x2621)
        if s == 2:
            self.play_sample(1)
            self.setw(0x278E, 0x3C)
            self.set_facing(1)
            self.setb(0x2621, 3)
            self.flush_input()
        elif s == 3 and self.w(0x278E) <= 0:
            self.player_say(-4, 1)
            self.inv_add(2)
            self.setb(0x2621, 4)
        else:
            return
        self.took()

    def l2_c1(self, p):
        """0B62:03B7 - the guard dog."""
        a = self.rec(0)
        if p & 0x20:
            s = self.b(0x2615)
            if s < 2:
                self.setw(0x2798, 5)
                self.setw(0x2796, 0)
                self.setw(0x2794, 0)
                self.talk(-1, self.w(a + 2) + 0x10, self.w(a + 4))
                if s == 0:
                    self.setb(0x2615, 1)
            elif s == 2:
                self.inv_remove(3)
                self.talk(-3, self.w(a + 2) + 0x10, self.w(a + 4))
                self.setb(0x2615, 3)
            else:
                return
            self.took()
        elif self.b(0x2615) < 3 and self.inp & 2:
            self.took()

    def l2_c3(self, p):
        """0B62:0449 - the button for the roll-up door."""
        if self.inp & 0x100 and self.b(0x2621) == 0:
            self.set_facing(0)
            self.play_sample(4)
            self.talk(-2, self.px, self.py)
            self.setb(0x2621, 1)
            self.took()

    def l2_c4(self, p):
        """0B62:04A0"""
        if self.inp & 0x108 == 0x108:
            self.player_say(-5, 0)
            self.took()

    # ================================================================ L3 magazine
    def _code_l3(self):
        return {'0bae:01e5': self.l3_c0, '0bae:0221': self.l3_c1, '0bae:02c3': self.l3_c2}

    def l3_cb(self, ev):
        """0BAE:019C - the editor's animation follows the conversation."""
        if ev == 4:
            if self.misc == 8:
                self.setb(0x2614, 2)
            self.misc = 0
            return
        self.setw(0x27A2, 1 if ev == 1 else 0 if ev == 5 else 2)
        self.setw(0x279C, 0)

    def l3_c0(self, p):
        """0BAE:01E5"""
        if self.inp & 0x100:
            self.npc_say(-1 if self.b(0x2614) == 1 else -2, 0, 1, self.l3_cb)
            self.took()

    def l3_c1(self, p):
        """0BAE:0221"""
        if not self.inp & 2:
            return
        s = self.b(0x2621)
        if s < 4:
            self.player_say(-5, 2)
        elif s == 4:
            self.play_sample(1)
            self.player_say(-3, -1)
            self.inv_remove(2)
            self.setb(0x2621, 5)
        else:
            return
        self.took()

    def l3_cb_done(self, ev):
        """0BAE:0289"""
        if ev == 5:
            self.orw(0x2640, 4)
            self.redraw_panel()
            self.setb(0x260F, 1)
            self.setb(0x2620, self.b(0x2620) + 1)
            self.check_interlude()

    def l3_c2(self, p):
        """0BAE:02C3"""
        if self.inp & 0x100 and self.b(0x260F) == 0:
            self.player_say(-4, 0, self.l3_cb_done)
            self.took()

    # ================================================================ L4 pizzeria
    def _code_l4(self):
        return {'0bdc:0143': self.l4_c0, '0bdc:0278': self.l4_c2}

    def l4_c0(self, p):
        """0BDC:0143"""
        if not self.inp & 0x100:
            return
        if self.b(0x2615) == 1:
            self.setw(self.rec(1), 0)
            self.player_say(-1, 0)
            self.inv_add(3)
            self.setb(0x2615, 2)
        elif self.rec_flags(1) & 1:
            self.player_say(-2, 0)
        else:
            return
        self.took()

    def l4_anim(self, t):
        """0BDC:01A2 - the guest talks while the player waits."""
        if self.w(0x27A4) == 0:
            self.setw(0x27A6, self.w(0x27A6) - t)
            if self.w(0x27A6) < 0:
                self.set_rec_sprite(0, self.random(0, 2) + 1)
                self.setw(0x27A6, self.random(0xF, 0x1E))

    def l4_cb(self, ev):
        """0BDC:01E6"""
        if ev == 1:
            self.setw(0x27A4, 0)
            self.setw(0x27A6, 0)
            return
        if ev == 4:
            self.misc = 0
            return
        if ev == 5:
            self.set_facing(1)
            self.orw(0x2640, 8)
            self.redraw_panel()
            self.inv_remove(9)
            self.setb(0x2610, 1)
            self.setb(0x2620, self.b(0x2620) + 1)
            self.check_interlude()
        else:
            self.setw(0x27A4, 1)
            self.setw(0x27A6, 0)
        self.set_rec_sprite(0, 1)

    def l4_c2(self, p):
        """0BDC:0278"""
        if self.inp & 0x100 and self.b(0x2613) == 0xB:
            self.setb(0x2613, 0xC)
            self.set_facing(1)
            self.set_player_custom(0x1A4, 0x87, -1, self.l4_anim)
            self.npc_say(-3, -1, 0, self.l4_cb)
            self.took()

    # ================================================================ L5 shop
    def _code_l5(self):
        return {'0c28:0141': self.l5_c0, '0c28:01ab': self.l5_c1,
                '0c28:0203': self.l5_c2, '0c28:0275': self.l5_c3}

    def l5_cb_a(self, ev):
        """0C28:00BD"""
        self._l5_cb(ev, 1)

    def l5_cb_b(self, ev):
        """0C28:00FF"""
        self._l5_cb(ev, 2)

    def _l5_cb(self, ev, mode):
        if ev == 1:
            self.setw(0x27AA, 0)
            self.setw(0x27A8, mode)
        elif ev == 4:
            self.misc = 0
        else:
            self.setw(0x27A8, 0)
            self.set_rec_sprite(0, 0)

    def l5_c0(self, p):
        """0C28:0141 - the cashier."""
        if not self.inp & 0x100:
            return
        if self.b(0x261B) == 0:
            self.npc_say(-0xA, 0, 0, self.l5_cb_b)
        else:
            if self.b(0x261C) == 0:
                self.npc_say(-8, 0, 0, self.l5_cb_a)
                self.setb(0x261C, 1)
            else:
                self.npc_say(-9, 0, 0, self.l5_cb_a)
            self.setb(0x261B, 0)
        self.took()

    def l5_c1(self, p):
        """0C28:01AB"""
        if not self.inp & 0x100:
            return
        if self.b(0x2619) == 0:
            self.npc_say(-1, 0, 0)
            self.inv_add(4)
            if self.b(0x261B) == 0:
                self.setb(0x261B, 1)
            self.setb(0x2619, 1)
        else:
            self.npc_say(-2, 0, 0)
        self.took()

    def l5_c2(self, p):
        """0C28:0203 - leaving with unpaid goods."""
        if not self.inp & 0x104:
            return
        s = self.b(0x261B)
        if s:
            if s == 1:
                self.npc_say(-5, 3, 0, self.l5_cb_b)
                self.setb(0x261B, 2)
            elif s == 2:
                self.npc_say(-6, 3, 0, self.l5_cb_b)
                self.setb(0x261B, 3)
            else:
                self.npc_say(-7, 3, 0, self.l5_cb_b)
        else:
            self.door_back(p)
        self.took()

    def l5_c3(self, p):
        """0C28:0275"""
        if not self.inp & 0x100:
            return
        if self.b(0x2618) == 1:
            self.npc_say(-3, 0, 0)
            self.inv_add(0xE)
            if self.b(0x261B) == 0:
                self.setb(0x261B, 1)
            self.setb(0x2618, 2)
        else:
            self.npc_say(-4, 0, 0)
        self.took()

    # ================================================================ L6 department store
    def _code_l6(self):
        return {'0c54:035b': self.l6_c0, '0c54:037e': self.l6_c1, '0c54:03a1': self.l6_c2,
                '0c54:043e': self.l6_c4, '0c54:0591': self.l6_c5, '0c54:05a7': self.l6_c6,
                '0c54:05bd': self.l6_salesman}

    def l6_c0(self, p):
        """0C54:035B"""
        if self.inp & 0x100:
            self.player_say(-7, 0)
            self.took()

    def l6_c1(self, p):
        """0C54:037E"""
        if self.inp & 0xC:
            self.player_say(-2, 2)
            self.took()

    def l6_cb_clerk(self, ev):
        """0C54:08FA"""
        if ev == 1:
            self.setw(0x27BA, 1)
            self.setw(0x27B8, 0)
        elif ev == 5:
            self.setw(0x27BA, 0)
            self.setw(0x27B6, -1)
        else:
            self.setw(0x27BA, 2)
            self.setw(0x27B8, 0)

    def l6_c2(self, p):
        """0C54:03A1 - the information desk."""
        if not self.inp & 0x100:
            return
        s = self.b(0x261D)
        if s == 0:
            self.npc_say(-3, 0, 0, self.l6_cb_clerk)
            self.setb(0x261D, 1)
            if self.b(0x2613) == 0:
                self.orw(self.rec(5), 3)
                self.setw(0x27C4, 1)
        elif s <= 4:
            self.npc_say(-4 if s <= 3 else -5, 0, 0, self.l6_cb_clerk)
            self.setb(0x261D, s + 1)
        elif s == 5:
            self.npc_say(-6, 0, 0, self.l6_cb_clerk)
        self.took()

    def l6_cb_music(self, ev):
        """0C54:0930"""
        if ev == 1:
            self.setw(0x27B4, 1)
            self.setw(0x27B2, 0)
        elif ev == 4:
            if self.misc == 9:
                self.setb(0x261E, self.b(0x261E) | 0x80)
            self.misc = 0
        elif ev == 5:
            self.setw(0x27B4, 0)
            self.set_rec_sprite(1, 6)
        else:
            self.setw(0x27B4, 2)
            self.setw(0x27B2, 0)

    def l6_c4(self, p):
        """0C54:043E - the music department."""
        if not self.inp & 0x100:
            return
        if self.b(0x2618) >= 2:
            self.setb(0x261E, 4)
        v = self.b(0x261E)
        s = v & 0x7F
        hi = v & 0x80
        cb = self.l6_cb_music
        if s == 0 and self.b(0x2618) != 0:
            self.npc_say(-9, 0, 1, cb)
            self.setb(0x261E, v + 1)
        elif s == 1:
            self.npc_say(-0xA if hi else -0xD, 0, 1, cb)
            self.setb(0x261E, v + 1)
        elif s == 2:
            self.npc_say(-0xB if hi else -0xE, 0, 1, cb)
            self.setb(0x261E, v + 1)
        elif s == 3:
            self.npc_say(-0xC if hi else -0xF, 0, 1, cb)
        else:
            self.npc_say(-8, 0, 1, cb)
        self.took()

    # the lifts: 0C54:0533 and the state-3 handlers 089D/07E0/0783/0703
    def l6_lift_start(self):
        self.setw(0x27B0, 0)
        self.setw(0x27AE, 0)
        self.play_sample(7)
        self.recdraw[self.rec(self.w(0x27AC))] = self.l6_draw_moving
        self.set_facing(0)
        self.pstate = 3
        self.custom_state = self.l6_lift_open
        self.ready = 0
        self.took()

    def l6_draw_moving(self, sc, cam):
        """0C54:06E8 - lift doors part open."""
        a = self.rec(self.w(0x27AC))
        self.draw_lift(sc, cam, self.w(a + 4), self.w(0x27AE) * 2 + 0xB)

    def _l6_draw_closed(self, r):
        a = self.rec(r)
        return lambda sc, cam: self.draw_lift(sc, cam, self.w(a + 4))

    def l6_c5(self, p):
        """0C54:0591"""
        if self.inp & 0x10C:
            self.setw(0x27AC, 3)
            self.l6_lift_start()

    def l6_c6(self, p):
        """0C54:05A7"""
        if self.inp & 0x104:
            self.setw(0x27AC, 4)
            self.l6_lift_start()

    def _l6_tick(self, t):
        self.setw(0x27B0, self.w(0x27B0) - t)
        return self.w(0x27B0) < 0

    def l6_lift_open(self, t):
        """0C54:089D - doors open, the player steps in."""
        if self._l6_tick(t):
            self.play_sample(7)
            n = self.w(0x27AE) + 1
            if n >= 7:
                n = 6
                self.custom_state = self.l6_lift_close
                self.orw(self.rec(3), 8)
                self.orw(self.rec(4), 8)
            self.setw(0x27AE, n)
            self.setw(0x27B0, self.w(0x27B0) + 0xA)

    def l6_lift_close(self, t):
        """0C54:07E0 - doors close, the cabin changes floor."""
        if self._l6_tick(t):
            n = self.w(0x27AE) - 1
            if n < 0:
                n = 0
                if self.w(0x27AC) == 3:
                    self.recdraw[self.rec(3)] = self._l6_draw_closed(3)
                    self.recdraw[self.rec(4)] = self.l6_draw_moving
                    self.setw(0x27AC, 4)
                    self.cy = 0xA
                else:
                    self.recdraw[self.rec(4)] = self._l6_draw_closed(4)
                    self.recdraw[self.rec(3)] = self.l6_draw_moving
                    self.setw(0x27AC, 3)
                    self.cy = 4
                self.setw(0x27AE, n)
                self.set_facing(2)
                self.pstate = 3
                self.ready = 0
                self.custom_state = self.l6_lift_arrive
                self.setw(0x27B0, 0x28)
                self.play_sample(0)
            else:
                self.setw(0x27AE, n)
            self.setw(0x27B0, self.w(0x27B0) + 0xA)

    def l6_lift_arrive(self, t):
        """0C54:0783 - doors open on the other floor."""
        if self._l6_tick(t):
            self.play_sample(7)
            n = self.w(0x27AE) + 1
            if n >= 7:
                n = 6
                self.custom_state = self.l6_lift_leave
                self.andw(self.rec(3), 0xFFF7)
                self.andw(self.rec(4), 0xFFF7)
            self.setw(0x27AE, n)
            self.setw(0x27B0, self.w(0x27B0) + 0xA)

    def l6_lift_leave(self, t):
        """0C54:0703 - doors close behind the player."""
        if self._l6_tick(t):
            n = self.w(0x27AE) - 1
            if n <= 0:
                n = 0
                r = self.w(0x27AC)
                self.recdraw[self.rec(r)] = self._l6_draw_closed(r)
                self.flush_input()
                self.inp = 0
                self.set_facing(2)
                self.pstate = 0
                self.setw(0x27B0, -10)
                self.play_sample(0)
            self.setw(0x27AE, n)
            self.setw(0x27B0, self.w(0x27B0) + 0xA)

    def l6_cb_salesman(self, ev):
        """0C54:0995"""
        if ev == 1:
            self.setw(0x27C4, 2)
            self.setw(0x27C2, 0)
        elif ev == 4:
            self.misc = 0
        elif ev == 5:
            self.setw(0x27C4, 4)
            self.inv_add(1)
            self.setw(0x27C2, 0)
            self.setw(0x27BE, 0)
        else:
            self.setw(0x27C4, 3)

    def l6_salesman(self):
        """0C54:05BD - record 5: the salesman who hands out the invitation."""
        if self.cy > 7 and self.w(0x27C4) == 1:
            self.setw(0x27C4, 2)
            x = self.w(self.rec(5) + 2)
            if x - 0x10 > self.px:
                self.npc_say(-1, 1, 5, self.l6_cb_salesman)
                self.setw(0x27BE, 5 if self.w(0x27C0) == 1 else 4)
            elif x + 0x10 < self.px:
                self.npc_say(-1, 3, 5, self.l6_cb_salesman)
                self.setw(0x27BE, 5 if self.w(0x27C0) == 3 else 4)
            else:
                self.npc_say(-1, 2, 5, self.l6_cb_salesman)
                self.setw(0x27BE, 4)
            self.andw(self.rec(5), 0xFFFD)
            self.setb(0x2613, 1)
            self.took()

    # ================================================================ L7 radio
    def _code_l7(self):
        return {'0d0b:0194': self.l7_c1}

    def l7_cb(self, ev):
        """0D0B:0129"""
        if ev == 1:
            self.setw(0x27C6, 0)
            self.setw(0x27C8, 1)
        elif ev == 4:
            if self.misc == 0x6E:
                self.inv_add(0xA)
            elif self.misc == 0x3E7:
                self.exit_state = 4
            self.misc = 0
        else:
            self.setw(0x27C8, 0)
            self.set_rec_sprite(1, 4)

    def l7_c1(self, p):
        """0D0B:0194 - the radio host."""
        if not self.inp & 0x100:
            return
        if self.b(0x2612) != 4:
            self.npc_say(-1, 0, 1, self.l7_cb)
            self.setb(0x2612, 4)
        else:
            self.npc_say(-2 if self.b(0x2620) < 5 else -3, 0, 1, self.l7_cb)
        self.took()

    # ================================================================ L8 concert hall
    def _code_l8(self):
        return {'0d2a:0126': self.l8_c0}

    def l8_cb(self, ev):
        """0D2A:00B5"""
        if ev == 1:
            self.setw(0x27CE, 1)
            self.setw(0x27CC, 0)
            return
        if ev == 5 and self.b(0x260E) == 1:
            self.orw(0x2640, 2)
            self.redraw_panel()
            self.check_interlude()
        self.setw(0x27CE, 0)
        self.set_rec_sprite(0, 0)

    def l8_c0(self, p):
        """0D2A:0126 - the manager."""
        if not (self.inp & 0x102 and self.rec_flags(0) & self.w(0x27CA)):
            return
        if self.b(0x2618) == 2:
            self.npc_say(-4, 1, 0, self.l8_cb)
            self.inv_remove(0xE)
            self.setb(0x2618, 3)
            self.setb(0x260E, 1)
            self.setb(0x2620, self.b(0x2620) + 1)
            self.setw(0x27CA, 0)
        else:
            s = self.b(0x261F)
            if s == 0:
                self.npc_say(-1, 1, 0, self.l8_cb)
                self.setb(0x2618, 1)
            elif s in (1, 2):
                self.npc_say(-2, 1, 0, self.l8_cb)
            else:
                self.npc_say(-3, 1, 0, self.l8_cb)
        self.took()

    # ================================================================ L9 pool
    def _code_l9(self):
        return {'0d47:0266': self.l9_c0, '0d47:02b5': self.l9_c1, '0d47:02fe': self.l9_c3,
                '0d47:039f': self.l9_c4, '0d47:03cb': self.l9_attendant}

    def l9_c0(self, p):
        """0D47:0266"""
        if not self.inp & 2:
            return
        s = self.b(0x2617)
        if s == 0:
            self.setb(0x2617, 1)
            self.player_say(-1, 2)
            self.took()
        elif s in (1, 2):
            self.player_say(-2, 2)
            self.took()

    def l9_c1(self, p):
        """0D47:02B5 - the diving board."""
        if not self.inp & 4:
            return
        if self.b(0x2619) < 2:
            self.player_say(-5, 2)
        elif self.w(0x27DA):
            self.player_say(-6, 2)
            self.setw(0x27DA, 0)
        else:
            return
        self.took()

    def l9_cb_kiosk(self, ev):
        """0D47:04C0"""
        if ev == 1:
            self.setw(0x27DE, 1)
            self.setw(0x27E0, 0)
        elif ev == 4:
            self.misc = 0
        elif ev == 5:
            self.play_sample(0)
            self.hide(1)
            self.setw(0x27DE, 0)
        else:
            self.set_rec_sprite(1, 3)
            self.setw(0x27DE, 2)

    def l9_c3(self, p):
        """0D47:02FE - the kiosk."""
        if not self.inp & 0x100:
            return
        if not (self.b(0x2619) < 2 and self.b(0x261A) == 2):
            return
        if self.b(0x2619) < 1:
            self.npc_say(-8, 0, 1, self.l9_cb_kiosk)
        else:
            self.npc_say(-7, 0, 1, self.l9_cb_kiosk)
            self.inv_remove(4)
            self.setb(0x2619, 2)
        self.play_sample(2)
        self.show_rec(1)
        self.setw(0x27E0, 0)
        self.took()

    def l9_cb_done(self, ev):
        """0D47:053D"""
        if ev == 5:
            self.orw(0x2640, 0x10)
            self.redraw_panel()
            self.setb(0x261A, 3)
            self.setb(0x2611, 1)
            self.setb(0x2620, self.b(0x2620) + 1)
            self.check_interlude()

    def l9_c4(self, p):
        """0D47:039F"""
        if self.inp & 0x101 and self.b(0x261A) < 3:
            self.player_say(-9, 3, self.l9_cb_done)
            self.took()

    def l9_cb_attendant(self, ev):
        """0D47:057C"""
        if ev == 1:
            self.setw(0x27D8, 2)
            self.setw(0x27D6, 0)
        elif ev == 4:
            if self.misc == 0xA:
                self.setb(0x261A, 2)
                self.andw(self.rec(4), 0xFFFD)
            self.misc = 0
        elif ev == 5:
            self.setw(0x27D8, 1)
            self.setw(0x27D6, 0)
            self.setw(0x27D2, 0)
        else:
            self.setw(0x27D8, 3)
            self.set_rec_sprite(4, 0x15)

    def l9_attendant(self):
        """0D47:03CB - record 4: the pool attendant."""
        s = self.b(0x261A)
        if s == 0:
            self.setb(0x261A, 1)
            dx = 2
        elif s == 1:
            dx = 3
            self.setb(0x261A, 2)
            self.andw(self.rec(4), 0xFFFD)
        else:
            return
        x = self.w(self.rec(4) + 2)
        px = self.px
        d4 = self.w(0x27D4)
        if px < x:
            if d4 == 1:
                d2 = 9
                if x - 0x20 < px:
                    d2 |= 2
                if x - 0x10 < px:
                    d2 |= 4
                face = 1
            elif x - 0x20 > px:
                d2, face = 8, 1
            else:
                d2, face = 0x1F, 3
        else:
            if d4 == 3:
                d2 = 9
                if x + 0x20 > px:
                    d2 |= 2
                if x + 0x10 > px:
                    d2 |= 4
                face = 3
            elif x + 0x20 < px:
                d2, face = 8, 3
            else:
                d2, face = 0x1F, 1
        self.setw(0x27D2, d2)
        self.npc_say(~dx, face, 4, self.l9_cb_attendant)
        self.took()
