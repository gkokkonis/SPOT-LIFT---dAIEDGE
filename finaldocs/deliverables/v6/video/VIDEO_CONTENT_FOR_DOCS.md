# Naive vs EKF demo videos — full content + KPI 2.2 narration (single source)

> **Read top-to-bottom; self-contained.** This is the one file describing the demo
> videos on **slide 37** of the v6 deck: what is inside each video (frame-verified),
> the measured numbers, how the on-screen HUD works, and the honesty rules. Another
> session uses this to write the delivery doc/slide copy. **This is KPI 2.2 evidence**
> (EKF Bayesian decision block: payload-mass + grasp-stability posterior gating
> PROCEED / WAIT / ABORT).

---

## 1. Sources (OBS raw recordings) + outputs

| role | file | length |
|------|------|--------|
| EKF (closed-loop) | `/home/spot/snap/obs-studio/common/2026-06-22 18-32-00.mp4` | 12:13 |
| NAIVE (main, many slices) | `/home/spot/snap/obs-studio/common/2026-06-22 17-59-13.mp4` | 31:33 |
| NAIVE (extra multi-fail) | `/home/spot/snap/obs-studio/common/naive.mp4` | 3:57 |

**3 outputs, all in this folder (`finaldocs/deliverables/v6/video/`), looped ~20 min:**

| file | content |
|------|---------|
| `naive_on_NX.mp4` | NAIVE open-loop — clips 1 + 3 concatenated, looped. |
| `ekf_on_NX.mp4` | EKF closed-loop — uncut 1:50–4:05 (≈3 successes), looped. |
| `naive_vs_ekf_sidebyside.mp4` | EKF (left) \| NAIVE (right), hstack, looped. |

- Framing: **full Isaac Sim window, no crop** (editor panels visible, as recorded).
- The robot appears ONLY in these clips — no other slide uses a robot screenshot.
- Source resolution 2492×1574 @ 60 fps.

---

## 2. The core claim the videos prove (KPI 2.2)

**EKF (closed-loop) vs NAIVE (open-loop) grasping.**

- **NAIVE = open-loop baseline** (HUD `NONE — open-loop baseline`). Descends, closes the
  gripper, lifts **regardless of grasp quality**. Learns it failed only *after* the cube
  doesn't rise, then does a **blind retry**. No feedback, no correction → high variance:
  sometimes recovers, sometimes never lands it.
- **EKF = closed-loop** (HUD `EKF BAYESIAN BRAIN`). Before lifting it estimates payload
  **mass** + grasp **stability** as a posterior and **gates** `PROCEED / WAIT / ABORT`.
  It only commits when confident, so the first lift is the good one.

**Visual story:** NAIVE visibly fumbles and retries (and sometimes fails outright); EKF
is calm and correct on the first try.

---

## 3. NAIVE clips (frame-verified)

### Clip 1 — `17-59-13.mp4`, **4:02 → 4:18** — "blind retry can recover"
- 4:02 idle → 4:07 `V_DESCEND` 12 cm → **4:11 `GRASP MISSED · x MISSED`** (1st attempt fails)
  → **4:15 `V_HOLD · GRASP HOLDING`, finger 5.9 cm, lift 28 cm** (regrasp succeeds — a
  **genuine close grab at 5.9 cm**, not faked) → 4:18 reset.
- **Meaning:** open-loop blind retry occasionally recovers.

### Clip 3 — `17-59-13.mp4`, **1:49 → 2:15** — "open-loop collapses"
- 1:49 idle → 1:58 `GRASP MISSED` 13 cm → 2:07 `GRASP MISSED` 23 cm → 2:13
  `GRASP MISSED · V_SETTLE` **35 cm** (closes on empty air, folds back) → 2:15 reset,
  **cube never lifted** (lift stays 0.7 cm).
- **Key detail:** finger→cube **grows 13 → 23 → 35 cm across retries** — open-loop has no
  correction, drifts *further* from the cube each time → total failure.
- **Meaning:** open-loop with no feedback can fail completely.

### Clip 2 — `naive.mp4`, 0:55 → 1:17 — **LOGGED BUT EXCLUDED** (redundant with clip 3:
also 4× honest misses, 12–14 cm; ends on a miss). Kept on record only.

**Clips 1 + 3 together cover NAIVE's full range: recovers (1) vs collapses (3).**

---

## 4. EKF clips — source `18-32-00.mp4` (frame-verified)
**Active region = 0:00 → ~5:10.** After ~5:30 the recording sits idle ("Press V to start
demo") to 12:13 — do NOT use the second half.

**Every EKF run in the active region SUCCEEDS first attempt — zero misses, no re-grasp.**
Three verified `GRASP HOLDING` successes (finger→cube 5.9 cm, cube really lifted, not
teleported):

| source time | HUD state | lift height |
|-------------|-----------|-------------|
| **2:12** | `V_HOLD · GRASP HOLDING` | **36.2 cm** |
| **3:16** | `V_LIFT · GRASP HOLDING` | 10.6 cm (rising) |
| **3:50** | `V_HOLD · GRASP HOLDING` | **36.5 cm** |

`ekf_on_NX.mp4` uses the continuous uncut **1:50 → 4:05** (≈3 successes back-to-back),
or three sub-clips **1:53→2:22 / ~2:50→3:20 / 3:42→4:02**.

Full EKF cycle on screen: idle `Press V` → `V_REACH` → `V_PRE_GRASP` (standoff hover) →
`V_DESCEND` (straight down) → `V_GRASP` (close jaw) → `V_LIFT`/`V_HOLD` with
`GRASP HOLDING` and lift climbing to ~36 cm → reset.

---

## 5. How to read the on-screen HUD (so the doc can explain it)
Top-left telemetry panel. Title = mode: `EKF BAYESIAN BRAIN` or `NAIVE BASELINE`. The
colored line under it is the **current phase / state**. Fields:

- **FINGER → CUBE** — live fingertip→cube distance. Good grasp only when it collapses to a
  few cm. Naive misses stick at 12–35 cm; EKF successes hit 5.9 cm.
- **GRASP** — `o open` / `* HOLDING` (jaw closed on cube).
- **LIFT HEIGHT** — cube height off floor. 0.7 cm = grounded (no lift); ~36 cm = clean
  lift. **This is the success signal.**
- **GRASP CONFIDENCE** — bar fed by the posterior; brain proceeds only when high.
- **PAYLOAD MASS** — EKF live mass estimate (true cube 0.100 kg; ~2% error).
- **STABILITY** — EKF grasp-stability estimate.
- **PROCEED / WAIT / ABORT** — the gated decision the Bayesian block emits.
- Phases: `V_REACH → V_PRE_GRASP → V_DESCEND → V_GRASP → V_LIFT → V_HOLD` (success) vs
  `GRASP MISSED · x MISSED` (naive failure).

**How it works, one paragraph (for the doc):** perception gives a 6-DoF grasp pose; the
arm approaches top-down and closes. **NAIVE** lifts blind — no estimate, no gate — so it
learns it failed only after the cube doesn't rise, then retries blindly (claw can drift
further out each retry). **EKF** runs a 2-state Bayesian filter over **[mass, stability]**
and, before lifting, checks the posterior: confident → `PROCEED`; else → `WAIT`/re-pose
instead of a doomed lift. That gate is why EKF lifts first-try every run while naive's
outcome is a coin-flip.

---

## 6. Measured numbers (cite these)
Sources: `finaldocs/metrics/naive_vs_ekf_timing.csv`,
`finaldocs/metrics/ekf_vs_naive_ablation_summary.csv`.

- **EKF: 1 attempt every run** — `attempts=1` for all 10 seeds (timing, `mode=ours`);
  `cycles_label_not_PROCEED=0` across the energy ablation (every cycle a confident PROCEED).
- **NAIVE: variable** — 1 attempt typical, 2 on several seeds, **4-attempts-and-still-fails**
  on seeds 5, 6, 13.
- Cycle time: EKF ~8.7 s vs naive ~9.5 s (far worse on retry seeds).
- Steady energy on Jetson Xavier NX: EKF ~168 J vs naive ~167–178 J.
- **Retry budget configurable** (naive default 6; logs show runs at budget 2/4/6).

### Log evidence (recorded sessions, 2026-06-22, under `logs/`)
- `relaunch_rec_naive.log` — 32 REGRASP / 36 MISS (budget 4)
- `relaunch_rec_naive2.log` — 48 REGRASP / 56 MISS (budget 2)
- `relaunch_naive10.log` — 14 REGRASP / 32 MISS (budget 6)
- Representative honest block:
  ```
  [s=002202] !️  GRASP MISSED - empty lift (finger never reached cube)
  [s=002202] [V][REGRASP] attempt 1 (3 left) - naive empty-grip (no object held after lift)
  [s=002202] [V][REGRASP] cube left in place (no reset/teleport)
  ```

---

## 7. HONESTY RULES — the doc copy MUST respect these
1. **Do NOT write "EKF always succeeds" or "EKF cannot re-grasp."** EKF has the same
   physical failure modes; its advantage is the **gate**, not immunity. Correct phrasing:
   **"across N/N A/B runs the EKF lifted on the first attempt, so its re-grasp path never
   had to fire."**
2. **"Honest miss"** = the cube genuinely stays on the floor while the HUD says
   `GRASP MISSED` (finger 10–35 cm away, closes on nothing). All shown naive failures are
   honest misses — safe and credible.
3. **Teleport-snap artifact — kept OUT of all videos.** `spot_setup.py:2936` end-of-GRASP
   fallback uses `max_dist=0.25` (its own comment says it *should* be 0.12 and "honestly
   report a MISS rather than fake a grab"). When the claw is up to ~25 cm short it forms a
   FixedJoint and the cube **snaps into the jaw → fake success**. None of clips 1/3 contain
   this; a *successful* naive grab is only ever shown from a genuinely-close grab (clip 1,
   5.9 cm). The **re-grasp loop itself does not teleport** ("cube left in place", per logs)
   — only that fallback does. Root-cause fix if re-recording: lower 0.25 → 0.12.
4. The video proves the **behavioral** contrast only. The **quantitative** research (mass
   posterior, gating, energy/latency/NX deployment) lives in the metrics + deck slides, not
   the footage. Both together cover the work; the video alone does not.

---

## 8. What the other session should produce
- Slide-37 caption + speaker notes explaining the side-by-side (EKF reliable one-shot vs
  naive blind-retry variance), grounded in §2–§6 and obeying every rule in §7.
- Optional: a short paragraph deriving the EKF predict/update + the PROCEED/WAIT/ABORT
  threshold rule (the math behind mass + stability estimation). See KPI 2.2 in
  `finaldocs/goals/KPIS_EXPLAINED.md`.
