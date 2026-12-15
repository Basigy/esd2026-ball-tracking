"""Demo state machine: WAIT -> CONFIRM(2 frames) -> MOVE(laser OFF) -> SETTLE
(OFF reference frame) -> POINT(laser may be ON) -> LOST(OFF) -> re-CONFIRM ...
-> HOME -> DONE.

Pure logic: no hardware, no clock of its own. The runner feeds one fresh
frame at a time, performs the servo moves it asks for, and reports arrival.
"""

from dataclasses import dataclass, field
from math import hypot

WAIT, CONFIRM, MOVE, SETTLE, POINT, LOST, HOME, DONE = (
    "wait", "confirm", "move", "settle", "point", "lost", "home", "done")


@dataclass
class MachineConfig:
    sequence: tuple = ("A",)
    confirm_frames: int = 2
    confirm_tol_ratio: float = 0.25   # assumption: ball still if center moved < 25 % of radius
    moved_tol_ratio: float = 0.5      # in POINT: re-confirm if the ball moved > 50 % of radius
    dwell_s: float = 4.0
    settle_s: float = 0.3
    lost_home_s: float = 10.0
    refine_max: int = 8               # keep correcting until the hit tolerance (safety cap); student 02:4x
    refine_tol_ratio: float = 0.3     # assumption: correct when spot error > 30 % of radius (hit = 50 %)
    clamp_margin_ticks: float = 30.0  # aim estimated just past the limits: clamp inside and let refine decide
    train: bool = False               # TRAIN: after each dwell wait for the ball to be moved, never finish
    train_moved_ratio: float = 1.5    # a placement is new once the ball moved > 1.5 radius
    track_ratio: float = 10.0         # POINT: ball moved 0.5..10 radius since the last frame -> roll: follow it, laser ON
    track_max_ticks: float = 25.0     # per axis per frame while following a roll, laser ON (student 13:2x: 15;
                                      # 16:1x: 25 approved, the 15 cap trailed the ball +9/-13 px in a log replay)
    track_lead: float = 1.0           # aim this many frames of motion ahead (one frame ~ the Pi 3 latency)


@dataclass
class Command:
    phase: str
    role: str | None
    ball: object = None
    aim: tuple | None = None
    move_to: tuple | None = None   # runner: ramp laser axes here (laser OFF)
    go_home: bool = False          # runner: ramp laser axes home (laser OFF)
    take_off_ref: bool = False     # runner: keep this frame as the OFF reference
    track_to: tuple | None = None  # runner: move laser axes here with the laser kept ON (rolling ball)
    laser_wanted: bool = False
    event: str = ""


@dataclass
class DemoMachine:
    config: MachineConfig
    pointer: object                      # .to_ticks(u, v, r) -> (pan, tilt)
    in_workspace: object                 # callable((pan, tilt)) -> bool
    clamp: object = None                 # callable((pan, tilt), margin) -> clamped aim or None if farther out
    phase: str = WAIT
    index: int = 0
    count: int = 0
    anchor: object = None
    aim: tuple | None = None
    aimed_ball: object = None
    since: float = 0.0
    arrived_at: float | None = None
    lost_at: float | None = None
    events: list = field(default_factory=list)
    refines: int = 0
    trained: object = None
    hold: bool = False                   # runner: do not end the dwell yet (TRAIN goals left)
    last_seen: object = None
    tracking: bool = False               # POINT: following a rolling ball
    track_offset: tuple = (0.0, 0.0)     # aim - pointer(ball) when the roll began (keeps the corrections)
    ball_ticks: object = None            # optional callable(pointer, ball) -> (pan, tilt); None = pointer as is
    same_kind: object = None             # optional callable(ball_a, ball_b) -> bool; False drops track_offset
    track_from: object = None            # the ball the track_offset was measured on

    def _ticks(self, ball):
        if self.ball_ticks is not None:
            return self.ball_ticks(self.pointer, ball)
        return self.pointer.to_ticks(ball.u, ball.v, ball.r)

    def _offset_for(self, ball):
        if self.same_kind is not None and self.track_from is not None and not self.same_kind(self.track_from, ball):
            return (0.0, 0.0)   # --palm: a held-ball correction does not apply on the table and vice versa
        return self.track_offset

    @property
    def role(self):
        return self.config.sequence[self.index] if self.index < len(self.config.sequence) else None

    def _go(self, phase, now, event=""):
        self.phase, self.since = phase, now
        if event:
            self.events.append((now, event))
        return event

    def arrived(self, now):
        """Runner finished the requested ramp."""
        if self.phase == MOVE:
            self.arrived_at = now
            self._go(SETTLE, now, "arrived")
        elif self.phase == HOME:
            self.index += 1 if self._sequence_step_done else 0
            self._sequence_step_done = False
            self._go(DONE if self.role is None else WAIT, now, "homed")

    _sequence_step_done = False

    def refine(self, now, spot, ball):
        """POINT: the laser spot was measured at `spot` (u, v) while aiming at `ball`.

        If it misses by more than refine_tol_ratio x radius, shift the aim by the
        pointer's own pixel->tick map applied to the miss (ticks(ball) - ticks(spot))
        and go back to MOVE (laser OFF). Returns the new aim or None.
        """
        if self.phase != POINT or spot is None or ball is None or self.refines >= self.config.refine_max:
            return None
        if hypot(spot[0] - ball.u, spot[1] - ball.v) <= self.config.refine_tol_ratio * ball.r:
            return None
        # same radius for both: the spot lies at the ball's depth, so only the pixel part differs
        want, got = self.pointer.to_ticks(ball.u, ball.v, ball.r), self.pointer.to_ticks(spot[0], spot[1], ball.r)
        aim = (self.aim[0] + want[0] - got[0], self.aim[1] + want[1] - got[1])
        if not self.in_workspace(aim) and self.clamp is not None:
            clamped = self.clamp(aim, self.config.clamp_margin_ticks)
            if clamped is not None and hypot(clamped[0] - self.aim[0], clamped[1] - self.aim[1]) >= 1.0:
                aim = clamped  # get as close as the limits allow; stop once pinned at the limit
        if not self.in_workspace(aim):
            return None
        self.aim, self.aimed_ball = aim, ball
        self.refines += 1
        self._go(MOVE, now, f"refine{self.refines}")
        return aim

    def _track_aim(self, ball, prev):
        """Aim for a rolling ball: pointer at the ball one frame of motion ahead + the correction the
        servo/refines had found, at most track_max_ticks per axis from the current aim. None if outside."""
        if self.aim is None:
            return None
        if not self.tracking:
            old = self._ticks(self.aimed_ball)
            self.track_offset = (self.aim[0] - old[0], self.aim[1] - old[1])
            self.track_from = self.aimed_ball
        k = self.config.track_lead
        lead_u, lead_v = ball.u + k * (ball.u - prev.u), ball.v + k * (ball.v - prev.v)
        if self.ball_ticks is None:
            base = self.pointer.to_ticks(lead_u, lead_v, ball.r)
        else:
            from types import SimpleNamespace
            base = self.ball_ticks(self.pointer, SimpleNamespace(u=lead_u, v=lead_v, r=ball.r))
        off = self._offset_for(ball)
        want = (base[0] + off[0], base[1] + off[1])
        cap = self.config.track_max_ticks
        aim = tuple(a + max(-cap, min(cap, w - a)) for a, w in zip(self.aim, want))
        return aim if self.in_workspace(aim) else None

    def servo(self, aim):
        """POINT: small correction with the laser kept ON (student 2026-12-15 03:3x, <= SERVO_MAX ticks)."""
        if self.phase != POINT:
            return None
        if not self.in_workspace(aim) and self.clamp is not None:
            aim = self.clamp(aim, self.config.clamp_margin_ticks) or aim
        if not self.in_workspace(aim):
            return None
        self.aim = aim
        return aim

    def nudge(self, now, aim, label):
        """POINT with no laser spot in view: move to a probe aim (laser OFF) and point again."""
        if self.phase != POINT:
            return None
        if not self.in_workspace(aim) and self.clamp is not None:
            aim = self.clamp(aim, self.config.clamp_margin_ticks) or aim
        if not self.in_workspace(aim):
            return None
        self.aim = aim
        self._go(MOVE, now, label)
        return aim

    def step(self, now, roles, frame_ts):
        """One fresh frame. roles: {role: Ball} visible in this frame."""
        ball = roles.get(self.role) if self.role else None
        cmd = Command(self.phase, self.role, ball)

        if self.phase in (DONE, HOME, MOVE):
            cmd.go_home = self.phase == HOME
            cmd.move_to = self.aim if self.phase == MOVE else None
            return cmd

        if self.config.train and self.trained is not None and ball is not None and self.phase in (WAIT, CONFIRM):
            if hypot(ball.u - self.trained.u, ball.v - self.trained.v) <= self.config.train_moved_ratio * ball.r:
                ball = None  # same placement as the last trained one: wait for the student to move it
        if self.phase == WAIT:
            if ball is not None:
                self.anchor, self.count = ball, 1
                cmd.event = self._go(CONFIRM, now, "seen")
        elif self.phase == CONFIRM:
            if ball is None:
                cmd.event = self._go(WAIT, now, "confirm_lost")
            elif hypot(ball.u - self.anchor.u, ball.v - self.anchor.v) > self.config.confirm_tol_ratio * ball.r:
                self.anchor, self.count = ball, 1
                cmd.event = "confirm_restart"
            else:
                self.count += 1
                self.anchor = ball
                if self.count >= self.config.confirm_frames:
                    aim = self._ticks(ball)
                    if not self.in_workspace(aim) and self.clamp is not None:
                        # derived (uncalibrated) poses misjudge reach: 2026-12-15 02:49 right pose
                        aim = self.clamp(aim, self.config.clamp_margin_ticks) or aim
                    if not self.in_workspace(aim):
                        self.count = 1
                        self.rejected_aim = aim
                        cmd.event = "outside_workspace"
                    else:
                        self.aim, self.aimed_ball, self.refines, self.tracking = aim, ball, 0, False
                        cmd.event = self._go(MOVE, now, "confirmed")
                        cmd.move_to = aim
        elif self.phase == SETTLE:
            if ball is None:
                self.lost_at = now
                cmd.event = self._go(LOST, now, "lost_settle")
            elif frame_ts >= self.arrived_at + self.config.settle_s:
                cmd.take_off_ref = True
                cmd.event = self._go(POINT, now, "point")
                cmd.laser_wanted = True
        elif self.phase == POINT:
            if ball is None:
                self.lost_at = now
                self.tracking = False
                cmd.event = self._go(LOST, now, "lost")
            elif (hypot(ball.u - self.aimed_ball.u, ball.v - self.aimed_ball.v) > self.config.moved_tol_ratio * ball.r
                  or (self.tracking and self.last_seen is not None and hypot(
                      ball.u - self.last_seen.u, ball.v - self.last_seen.v) > self.config.confirm_tol_ratio * ball.r)):
                # moved since the aim, or still rolling (moved since the last frame) while following
                prev = self.last_seen or self.aimed_ball
                aim = self._track_aim(ball, prev) \
                    if hypot(ball.u - prev.u, ball.v - prev.v) <= self.config.track_ratio * ball.r else None
                if aim is not None:
                    # rolling ball: the pointer gives the new aim, laser stays ON (small capped steps)
                    self.aim, self.aimed_ball, self.tracking = aim, ball, True
                    cmd.track_to = aim
                    cmd.event = "track"
                    cmd.laser_wanted = True
                else:
                    self.tracking = False
                    self.anchor, self.count = ball, 1
                    cmd.event = self._go(CONFIRM, now, "moved")
            elif self.tracking:
                # the roll stopped: aim at the ball itself (no lead) and point again (one OFF move) so a
                # fresh OFF reference lets the spot be measured and corrected
                self.tracking = False
                base = self._ticks(ball)
                off = self._offset_for(ball)
                aim = (base[0] + off[0], base[1] + off[1])
                if self.in_workspace(aim):
                    self.aim = aim
                self.aimed_ball = ball
                cmd.event = self._go(MOVE, now, "track_settle")
                cmd.move_to = self.aim
            elif self.hold:
                cmd.laser_wanted = True
            elif now - self.since >= self.config.dwell_s and self.config.train:
                self.trained = ball
                cmd.event = self._go(WAIT, now, "train_next")
            elif now - self.since >= self.config.dwell_s:
                self._sequence_step_done = True
                last = self.index + 1 >= len(self.config.sequence)
                if last:
                    cmd.event = self._go(HOME, now, "dwell_done_home")
                    cmd.go_home = True
                else:
                    self.index += 1
                    self._sequence_step_done = False
                    cmd.event = self._go(WAIT, now, "next_target")
            else:
                cmd.laser_wanted = True
        elif self.phase == LOST:
            if ball is not None:
                self.anchor, self.count = ball, 1
                cmd.event = self._go(CONFIRM, now, "reacquired")
            elif now - self.lost_at >= self.config.lost_home_s:
                cmd.event = self._go(HOME, now, "lost_home")
                cmd.go_home = True

        self.last_seen = ball
        cmd.phase, cmd.role, cmd.aim = self.phase, self.role, self.aim
        return cmd
