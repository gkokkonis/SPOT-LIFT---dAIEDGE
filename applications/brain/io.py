"""BrainIO contract — POD types that cross the brain/bridge boundary.

These fields are deliberately ROS-2-friendly primitives (str, float,
bool, tuple-of-float). No numpy arrays of unknown shape, no USD/PhysX
handles — anything that wouldn't survive a `geometry_msgs` round-trip
doesn't belong here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Protocol, Tuple


@dataclass
class BrainObservation:
    """State the brain sees each tick.

    Populated by the IO adapter from whatever transport it speaks
    (in-process attribute access for `LocalBrainIO`, ROS topic snapshot
    for `RosBrainIO`).
    """

    phase: str           # current FSM phase (e.g. "LIFT", "IDLE")
    step: int            # physics-step counter within the current phase
    cube_carry: bool     # True iff the FixedJoint magnet is currently formed
    tau_obs: float       # torque observation in N·m (synthetic today, FT sensor in prod)
    tilt_obs: float      # wrist tilt in rad (deviation from per-LIFT baseline)
    mass_true: float     # ground-truth cube mass in kg (synthetic source for the obs)


@dataclass
class BrainDecision:
    """Brain's output each tick. All fields default to "no action"."""

    abort: Optional[str] = None        # if set, bridge must release grip and reset
    regrasp: Optional[str] = None      # if set, bridge must try the next CGN candidate
    ekf_state: Optional[Tuple] = None  # opaque tuple for dashboard / log forwarding
    log_messages: list = field(default_factory=list)  # bridge appends to its log


class BrainIO(Protocol):
    """Adapter contract: read observation, apply decision.

    Two implementations live in the tree:
      - `LocalBrainIO` (this repo) — reads attributes on a SpotSetup instance,
         applies decisions by calling its methods. Used today.
      - `RosBrainIO` (Phase 3) — reads from `/spot/state/*` topics,
         publishes commands to `/spot/cmd/*`. Used on the NX.
    """

    def read(self) -> BrainObservation:
        """Snapshot the world into a POD observation."""
        ...

    def apply(self, decision: BrainDecision) -> None:
        """Translate a decision into side effects (joint commands, magnet, log)."""
        ...
