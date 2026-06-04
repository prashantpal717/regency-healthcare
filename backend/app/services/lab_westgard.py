"""Westgard multirule QC evaluation — deterministic, pure (L3-A).

Given a control material's sequence of z-scores (deviation from the target
mean in SDs, most-recent last), decide whether the latest run passes, warns,
or is rejected, and list which Westgard rules fired. No DB, no I/O — the QC
gate must never depend on anything external.

Rules implemented (the classic single-material multirule):

- ``1-2s`` — |z| > 2          → warning (review trigger)
- ``1-3s`` — |z| > 3          → reject
- ``2-2s`` — last two runs same side, both |z| > 2 → reject
- ``R-4s`` — last two runs differ by > 4 SD        → reject
- ``4-1s`` — last four runs same side, all |z| > 1 → reject
- ``10x``  — last ten runs all on one side of the mean → reject

Any reject rule → ``fail``; only ``1-2s`` → ``warning``; otherwise ``pass``.
"""

from __future__ import annotations

PASS = "pass"
WARNING = "warning"
FAIL = "fail"


def _same_side(values: list[float]) -> bool:
    return all(v > 0 for v in values) or all(v < 0 for v in values)


def evaluate(z_history: list[float]) -> tuple[str, list[str]]:
    """Return ``(status, flags)`` for the most-recent run (last element).

    ``z_history`` is the ordered z-score sequence for one control material,
    oldest first, newest last.
    """
    if not z_history:
        return PASS, []

    z = z_history[-1]
    az = abs(z)
    flags: list[str] = []

    # Reject rules ─────────────────────────────────────────────────────────
    if az > 3:
        flags.append("1-3s")
    if (
        len(z_history) >= 2
        and abs(z_history[-2]) > 2
        and az > 2
        and (z_history[-1] * z_history[-2] > 0)
    ):
        flags.append("2-2s")
    if len(z_history) >= 2 and abs(z_history[-1] - z_history[-2]) > 4:
        flags.append("R-4s")
    last4 = z_history[-4:]
    if len(last4) == 4 and all(abs(v) > 1 for v in last4) and _same_side(last4):
        flags.append("4-1s")
    last10 = z_history[-10:]
    if len(last10) == 10 and _same_side(last10):
        flags.append("10x")

    if flags:
        return FAIL, flags

    # Warning ──────────────────────────────────────────────────────────────
    if az > 2:
        return WARNING, ["1-2s"]

    return PASS, []
