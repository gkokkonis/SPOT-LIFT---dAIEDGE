import os
import subprocess
import sys
from pathlib import Path

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.txt")

def normalize_path(path):
    path = path.strip().strip('"').strip("'")  # Remove quotes
    path = os.path.expanduser(path)            # Expand ~ to home dir
    path = os.path.expandvars(path)            # Expand $HOME and other env vars
    path = os.path.realpath(path)              # Resolve symlinks and relative paths
    return path

def get_isaac_path():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r") as f:
            path = normalize_path(f.read())
        if path and os.path.isdir(path):
            return path
        elif path:
            print(f"WARNING: Saved path does not exist: {path}")
            print("Deleting stale config.txt and prompting again...\n")
            os.remove(CONFIG_FILE)

    while True:
        path = normalize_path(input("Please paste the path to your Isaac Sim directory and press Enter:\n> "))
        print(f"DEBUG: Resolved path → '{path}'")
        print(f"DEBUG: Exists → {os.path.isdir(path)}")
        if os.path.isdir(path):
            with open(CONFIG_FILE, "w") as f:
                f.write(path)
            print(f"Path saved to config.txt for future runs.")
            return path
        else:
            print(f"ERROR: Directory not found: {path}")
            print("Please try again.\n")

def get_parent_path():
    return Path(__file__).parent.resolve()

def main():
    isaac_path = get_isaac_path()
    parent_path = get_parent_path()
    print(f"Using Isaac Sim at: {isaac_path}\n")

    is_windows = sys.platform.startswith("win")
    runner_script = "python.bat" if is_windows else "python.sh"
    python_runner = os.path.join(isaac_path, runner_script)
    script = os.path.join(parent_path, "applications", "spot_setup.py")

    print(f"Detected platform: {'Windows' if is_windows else 'Linux/macOS'}")

    if not os.path.exists(python_runner):
        print(f"ERROR: {runner_script} not found in {isaac_path}")
        print(f"Files in Isaac directory:")
        for f in os.listdir(isaac_path):         # Lists what's actually there
            print(f"  {f}")
        sys.exit(1)

    if not os.path.exists(script):
        print(f"ERROR: spot_setup.py not found in {os.path.join(isaac_path, 'applications')}")
        sys.exit(1)

    if is_windows:
        subprocess.run([python_runner, script], cwd=isaac_path)
    else:
        subprocess.run(["bash", python_runner, script], cwd=isaac_path)

if __name__ == "__main__":
    main()