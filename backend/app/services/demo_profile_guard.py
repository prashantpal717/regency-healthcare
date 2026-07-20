"""Demo-profile guard — protects reserved MVP-presentation mobile numbers
from being (re)bound to a new user account by any registration path.

Motivation
----------
The MVP demo uses two well-known patient profiles — Prashant Shukla
(9140470194) and Uma Chopra (7388714027) — with hand-tuned clinical
journeys seeded by ``scripts/seed_mvp_presentation.py``. If either
number is claimed by a self-service signup, OTP first-time sign-in,
front-desk walk-in, or booking-identity flow, the seeded profile is
overwritten and the demo breaks.

This module is a single choke-point every ``User(mobile=..., role=patient)``
creation site calls **before** inserting the row. It raises
:class:`ValueError` when the mobile matches the protected set, so the
router layer maps it to HTTP 409.

Override
--------
Set ``PROTECT_DEMO_PROFILES=0`` in the environment to disable the guard.
Only the demo re-seed scripts (which run outside the API) need this — do
not set it in the running API container.
"""

from __future__ import annotations

import os

# Mobile numbers whose patient profiles the demo depends on. Keep in sync
# with ``scripts/seed_mvp_presentation.py`` MAIN_PATIENTS.
PROTECTED_DEMO_MOBILES: frozenset[str] = frozenset({
    "9140470194",  # Prashant Shukla
    "7388714027",  # Uma Chopra
})


def _protection_enabled() -> bool:
    """Read the env at call time so tests can toggle it via monkeypatch."""
    return os.environ.get("PROTECT_DEMO_PROFILES", "1") != "0"


def assert_mobile_not_protected(mobile: str | None) -> None:
    """Raise ``ValueError`` if ``mobile`` is a protected demo number.

    Callers hold this at the moment of new-user creation — the guard is
    a no-op when an existing user with this mobile is being looked up
    (that path never reaches here in a well-written find-or-create block).
    """
    if not mobile or not _protection_enabled():
        return
    if mobile.strip() in PROTECTED_DEMO_MOBILES:
        raise ValueError(
            "This mobile number is reserved for the MVP demo and cannot be "
            "used to create a new account. If you're the owner, sign in "
            "instead of registering."
        )
