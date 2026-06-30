#!/usr/bin/env python3
"""Agentic OBS control via obs-websocket v5 (no MCP needed).

OBS records the Isaac sim window via an XComposite Window-Capture source, which
reads the compositor-backed pixmap -> obscured-safe (records the sim even while
you work in another window). This client drives setup + recording start/stop so
Records demo runs autonomously.

Usage:
  obs_ctl.py kinds                 # list input kinds (find the window-capture kind)
  obs_ctl.py windows               # list capturable windows (capture_window values)
  obs_ctl.py setup                 # create SpotDemo scene + Isaac window-capture source
  obs_ctl.py term <match> [pos]    # overlay a terminal window-capture (NX-proof strip)
                                   #   <match> = substring of the terminal window title
                                   #   [pos]   = bl | br | bottom  (default bl)
  obs_ctl.py unterm                # remove the terminal overlay
  obs_ctl.py start                 # StartRecord
  obs_ctl.py stop                  # StopRecord -> prints output file path
  obs_ctl.py status                # recording active? + output path
  obs_ctl.py outdir <path>         # set recording directory
Env: OBS_WS_PORT (default 4455), OBS_WS_PW (default "" = no auth).

The `term` overlay is for PROVING THE EDGE IS REAL (NX tegrastats + graspnet
container log), NOT for the EKF telemetry — those stats render live inside the
sim viewport per finaldocs/DEMO_TASK_EN.md ("no post-edit overlay"). Use a
dedicated terminal window (not the VSCode panel): XComposite captures a whole
top-level window, so a standalone terminal = a clean logs-only strip.
"""
import base64, hashlib, json, os, sys
import websocket  # websocket-client

PORT = os.environ.get("OBS_WS_PORT", "4455")
PW   = os.environ.get("OBS_WS_PW", "")
SCENE = "SpotDemo"
SRC   = "IsaacWindow"
TERM_SRC = "TermOverlay"


def connect():
    ws = websocket.create_connection(f"ws://localhost:{PORT}", timeout=8)
    d = json.loads(ws.recv()).get("d", {})
    ident = {"op": 1, "d": {"rpcVersion": 1}}
    if "authentication" in d:
        salt, ch = d["authentication"]["salt"], d["authentication"]["challenge"]
        sec = base64.b64encode(hashlib.sha256((PW + salt).encode()).digest()).decode()
        ident["d"]["authentication"] = base64.b64encode(
            hashlib.sha256((sec + ch).encode()).digest()).decode()
    ws.send(json.dumps(ident))
    if json.loads(ws.recv()).get("op") != 2:
        raise SystemExit("[obs] identify failed (auth?)")
    return ws


_rid = 0
def req(ws, rtype, data=None):
    global _rid; _rid += 1
    ws.send(json.dumps({"op": 6, "d": {"requestType": rtype,
            "requestId": str(_rid), "requestData": data or {}}}))
    while True:
        m = json.loads(ws.recv())
        if m.get("op") == 7 and m["d"]["requestId"] == str(_rid):
            r = m["d"]
            if not r["requestStatus"]["result"]:
                print(f"[obs] {rtype} FAILED: {r['requestStatus'].get('comment')}", file=sys.stderr)
            return r.get("responseData", {}) or {}


def window_capture_kind(ws):
    kinds = req(ws, "GetInputKindList").get("inputKinds", [])
    for k in ("xcomposite_input", "screen_capture", "pipewire-window-capture-source"):
        if k in kinds:
            return k, kinds
    # any kind mentioning window
    for k in kinds:
        if "window" in k.lower() or "xcomposite" in k.lower():
            return k, kinds
    return None, kinds


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    ws = connect()

    if cmd == "kinds":
        kind, kinds = window_capture_kind(ws)
        print("window-capture kind:", kind)
        print("all kinds:", kinds)

    elif cmd == "windows":
        kind, _ = window_capture_kind(ws)
        # create a temp input to enumerate its capture_window property
        req(ws, "CreateInput", {"sceneName": req(ws, "GetSceneList")["currentProgramSceneName"],
                                "inputName": "_tmp_probe", "inputKind": kind, "sceneItemEnabled": False})
        items = req(ws, "GetInputPropertiesListPropertyItems",
                    {"inputName": "_tmp_probe", "propertyName": "capture_window"}).get("propertyItems", [])
        for it in items:
            print(f"  {it.get('itemName')}  =>  {it.get('itemValue')}")
        req(ws, "RemoveInput", {"inputName": "_tmp_probe"})

    elif cmd == "setup":
        scenes = [s["sceneName"] for s in req(ws, "GetSceneList").get("scenes", [])]
        if SCENE not in scenes:
            req(ws, "CreateScene", {"sceneName": SCENE})
        # (re)create the source
        try:
            req(ws, "RemoveInput", {"inputName": SRC})
        except Exception:
            pass
        kind, _ = window_capture_kind(ws)
        req(ws, "CreateInput", {"sceneName": SCENE, "inputName": SRC,
                                "inputKind": kind, "sceneItemEnabled": True})
        items = req(ws, "GetInputPropertiesListPropertyItems",
                    {"inputName": SRC, "propertyName": "capture_window"}).get("propertyItems", [])
        match = next((it for it in items if "isaac sim" in str(it.get("itemName", "")).lower()), None)
        if not match:
            print("[obs] Isaac window not in capture list:", [it.get("itemName") for it in items], file=sys.stderr)
            sys.exit(2)
        req(ws, "SetInputSettings", {"inputName": SRC,
            "inputSettings": {"capture_window": match["itemValue"], "show_cursor": False}})
        req(ws, "SetCurrentProgramScene", {"sceneName": SCENE})
        print(f"[obs] setup OK: scene={SCENE} kind={kind} window={match['itemName']}")

    elif cmd == "term":
        if len(sys.argv) < 3:
            print("usage: obs_ctl.py term <window-substring> [bl|br|bottom]", file=sys.stderr)
            sys.exit(2)
        needle = sys.argv[2].lower()
        pos = (sys.argv[3] if len(sys.argv) > 3 else "bl").lower()
        scenes = [s["sceneName"] for s in req(ws, "GetSceneList").get("scenes", [])]
        if SCENE not in scenes:
            print(f"[obs] scene {SCENE!r} missing — run `obs_ctl.py setup` first", file=sys.stderr)
            sys.exit(2)
        try:  # idempotent — drop any prior overlay first
            req(ws, "RemoveInput", {"inputName": TERM_SRC})
        except Exception:
            pass
        kind, _ = window_capture_kind(ws)
        made = req(ws, "CreateInput", {"sceneName": SCENE, "inputName": TERM_SRC,
                                       "inputKind": kind, "sceneItemEnabled": True})
        item_id = made.get("sceneItemId")
        items = req(ws, "GetInputPropertiesListPropertyItems",
                    {"inputName": TERM_SRC, "propertyName": "capture_window"}).get("propertyItems", [])
        match = next((it for it in items if needle in str(it.get("itemName", "")).lower()), None)
        if not match:
            print(f"[obs] no window matched {needle!r}. candidates:", file=sys.stderr)
            for it in items:
                print("   ", it.get("itemName"), file=sys.stderr)
            req(ws, "RemoveInput", {"inputName": TERM_SRC})
            sys.exit(2)
        req(ws, "SetInputSettings", {"inputName": TERM_SRC,
            "inputSettings": {"capture_window": match["itemValue"], "show_cursor": False}})
        # Place it canvas-relative. HUD owns top-left, dashboard top-right
        # (the project notes), so the safe real estate is along the bottom.
        vs = req(ws, "GetVideoSettings")
        W, H = vs.get("baseWidth", 1920), vs.get("baseHeight", 1080)
        m = round(W * 0.0125)  # ~24 px at 1080p
        if pos == "bottom":
            bw, bh = W - 2 * m, round(H * 0.26)
        else:
            bw, bh = round(W * 0.46), round(H * 0.34)
        x = (W - bw - m) if pos == "br" else m
        y = H - bh - m
        req(ws, "SetSceneItemTransform", {"sceneName": SCENE, "sceneItemId": item_id,
            "sceneItemTransform": {"alignment": 5, "boundsType": "OBS_BOUNDS_SCALE_INNER",
                "boundsAlignment": 0, "boundsWidth": bw, "boundsHeight": bh,
                "positionX": x, "positionY": y}})
        print(f"[obs] overlay added: window={match['itemName']!r} pos={pos} "
              f"box={bw}x{bh}@({x},{y}). Alt+drag edges in OBS to fine-crop.")

    elif cmd == "unterm":
        try:
            req(ws, "RemoveInput", {"inputName": TERM_SRC})
            print("[obs] terminal overlay removed")
        except Exception as e:
            print("[obs] no overlay to remove:", e)

    elif cmd == "outdir":
        req(ws, "SetRecordDirectory", {"recordDirectory": sys.argv[2]})
        print("[obs] record dir ->", req(ws, "GetRecordDirectory").get("recordDirectory"))

    elif cmd == "start":
        req(ws, "StartRecord")
        print("[obs] recording started")

    elif cmd == "stop":
        out = req(ws, "StopRecord")
        print("[obs] stopped ->", out.get("outputPath"))

    elif cmd == "status":
        st = req(ws, "GetRecordStatus")
        print("recording:", st.get("outputActive"), "| timecode:", st.get("outputTimecode"))
        print("record dir:", req(ws, "GetRecordDirectory").get("recordDirectory"))

    ws.close()


if __name__ == "__main__":
    main()
