from __future__ import annotations

MOVING, TRANSIT, EVACUATED, AFFECTED = 0, 1, 2, 3


class Agent:
    __slots__ = ("id", "cell", "space", "speed", "delay", "budget", "route", "state", "exposure",
                 "wait", "t_out", "exit_id", "profile", "t_end", "tr_gate", "tr_from", "tr_to", "tr_t0")

    def __init__(self, ident, cell, space, speed, delay, profile):
        self.id = ident
        self.cell = cell
        self.space = space
        self.speed = speed
        self.delay = delay
        self.budget = 0.0
        self.route = None
        self.state = MOVING
        self.exposure = 0.0
        self.wait = 0.0
        self.t_out = None
        self.exit_id = None
        self.profile = profile
        self.t_end = 0.0
        self.tr_gate = None
        self.tr_from = None
        self.tr_to = None
        self.tr_t0 = 0.0
