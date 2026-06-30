"""Brain — Isaac-free decision layer.

The brain consumes a `BrainObservation` (POD data) and returns a
`BrainDecision` (POD data). The transport between the brain and the
robot — whether in-process attribute access (`LocalBrainIO`) or ROS 2
topics (`RosBrainIO`) — lives in the IO adapters.

This shape is portable: the same `Brain` class runs on the desktop in
the Isaac Python process today, and on a Jetson NX over ROS 2 tomorrow.
"""

from applications.brain.io import (
    BrainObservation,
    BrainDecision,
    BrainIO,
)
from applications.brain.brain import Brain
from applications.brain.io_local import LocalBrainIO

__all__ = [
    "BrainObservation",
    "BrainDecision",
    "BrainIO",
    "Brain",
    "LocalBrainIO",
]
