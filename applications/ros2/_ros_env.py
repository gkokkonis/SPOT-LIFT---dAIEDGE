"""Path setup for Isaac-vendored rclpy.

Isaac Sim 5.1 ships a Python 3.11 build of rclpy for ROS Humble under
`$ISAAC_DIR/exts/isaacsim.ros2.bridge/humble/`. The system rclpy at
`/opt/ros/humble` is built against Python 3.10 and crashes inside
Isaac's 3.11 interpreter. This module patches `sys.path` and
`LD_LIBRARY_PATH` so `import rclpy` resolves the vendored build.

Outside Isaac (e.g. `brain_node.py` running on system Python 3.10),
the system ROS install is already on the path and this module is a
no-op — just call `prepare_ros_env()` defensively from both sides.
"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path


_ISAAC_DIR_DEFAULT = "/home/spot/Desktop/isaac-sim-standalone-5.1.0-linux-x86_64"


def prepare_ros_env() -> None:
    """Idempotent setup. Safe to call from any process."""
    isaac_dir = os.environ.get("ISAAC_DIR", _ISAAC_DIR_DEFAULT)
    vendored = Path(isaac_dir) / "exts/isaacsim.ros2.bridge/humble"

    # Outside Isaac (system Python with system rclpy) this directory may
    # not exist — that's fine, the system ROS install takes over.
    if not vendored.exists():
        return

    rclpy_path = str(vendored / "rclpy")
    if rclpy_path not in sys.path:
        sys.path.insert(0, rclpy_path)

    lib_path = str(vendored / "lib")
    current_ld = os.environ.get("LD_LIBRARY_PATH", "")
    if lib_path not in current_ld.split(":"):
        os.environ["LD_LIBRARY_PATH"] = f"{lib_path}:{current_ld}"
        # The Python process has already loaded its dynamic linker — env
        # var changes don't retroactively help. Force-load the libraries
        # we need so subsequent `import rclpy` finds their symbols.
        for so in (
            "librcl_action.so",
            "librcl.so",
            "librcl_yaml_param_parser.so",
            "librmw.so",
            "librmw_implementation.so",
            "librosidl_runtime_c.so",
            "librosidl_typesupport_c.so",
        ):
            try:
                ctypes.CDLL(str(Path(lib_path) / so), mode=ctypes.RTLD_GLOBAL)
            except OSError:
                # Library may not exist for this DDS impl; that's fine.
                pass


__all__ = ["prepare_ros_env"]
