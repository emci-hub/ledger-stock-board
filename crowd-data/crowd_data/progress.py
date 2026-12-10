"""Progress lines for long runs: step X of N, percent done, rough time left. Output only, no maths on results.
Plain ASCII so Windows PowerShell 5 shows it cleanly."""
from __future__ import annotations

import time


def _dur(seconds: float) -> str:
    s = int(round(seconds))
    if s < 60:
        return f"{s}s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m}m{s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}m"


class Progress:
    """p = Progress(len(items), "labels"); then p.done_one("NVDA: 120 rows") after each item, or
    p.starting("model suite") before each stage. Time left = average time per finished step x steps left."""

    def __init__(self, total: int, label: str, log=print, clock=time.monotonic):
        self.total, self.label, self.log, self.clock = max(int(total), 1), label, log, clock
        self.t0, self.done = clock(), 0

    def _head(self, done: int) -> str:
        pct = 100 * done / self.total
        elapsed = self.clock() - self.t0
        left = "time left: working it out" if done == 0 else f"~{_dur(elapsed / done * (self.total - done))} left"
        return f"[{self.label} {done}/{self.total} {pct:3.0f}% | {_dur(elapsed)} so far, {left}]"

    def starting(self, what: str) -> None:
        """Announce the next stage (counts the stages already finished)."""
        self.log(f"{self._head(self.done)} {what}...")
        self.done += 1

    def done_one(self, what: str = "") -> None:
        self.done += 1
        self.log(f"{self._head(self.done)} {what}".rstrip())

    def finish(self) -> None:
        self.log(f"[{self.label} done in {_dur(self.clock() - self.t0)}]")
