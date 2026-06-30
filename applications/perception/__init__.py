"""Contact-GraspNet client factory.

Picks the client implementation based on the `GRASPNET_TRANSPORT`
environment variable:

  local (default) — `ContactGraspNetClient` from `cgn_client.py`,
                    spawns a TF 2.12 subprocess in `.cgn_venv` on
                    the desktop GPU.
  ros             — `ContactGraspNetRosClient` from `cgn_client_ros.py`,
                    publishes to /spot/perception/cloud and waits for
                    /spot/perception/candidates; inference runs on the
                    Jetson NX (spot_graspnet container).

Both implementations share the public interface (`__init__`, `ping`,
`init`, `infer_topk`, `close`) so callers — currently just
`applications/spot_setup.py` — can swap transports purely via the env
var without code changes.
"""

from __future__ import annotations

import os


def make_graspnet_client(*args, **kwargs):
    """Return a Contact-GraspNet client matching `GRASPNET_TRANSPORT`."""
    transport = os.environ.get("GRASPNET_TRANSPORT", "local").strip().lower()
    if transport == "ros":
        from applications.perception.cgn_client_ros import (
            ContactGraspNetRosClient,
        )
        return ContactGraspNetRosClient(*args, **kwargs)
    # Default = local subprocess.
    from applications.perception.cgn_client import ContactGraspNetClient
    return ContactGraspNetClient(*args, **kwargs)


__all__ = ["make_graspnet_client"]
