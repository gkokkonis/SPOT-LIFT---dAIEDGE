"""Bayesian decision gate for the 2D mass+stability EKF.

Returns one of:
    "PROCEED" — safe to lift / continue
    "WAIT"    — posterior not converged; collect more data
    "ABORT"   — payload too heavy, grasp slipping, or collapse detected;
                trigger re-grasp or terminal abort upstream

The caller is expected to track the previous stability estimate so the
gate can detect a collapsing trend (`d_s_dt`) before stability crosses
the absolute threshold.
"""

DEFAULT_MASS_LIMIT_KG = 6.0
DEFAULT_STABILITY_MIN = 0.3
DEFAULT_STABILITY_PROCEED = 0.6
DEFAULT_SIGMA_MASS_LIMIT = 0.5
DEFAULT_SIGMA_STAB_LIMIT = 0.3
DEFAULT_DSDT_ABORT = -0.05  # stability units per call; rapid collapse


def make_decision_2d(
    mu,
    Sigma,
    d_s_dt: float = 0.0,
    mass_limit: float = DEFAULT_MASS_LIMIT_KG,
    stability_min: float = DEFAULT_STABILITY_MIN,
    stability_proceed: float = DEFAULT_STABILITY_PROCEED,
    sigma_mass_limit: float = DEFAULT_SIGMA_MASS_LIMIT,
    sigma_stab_limit: float = DEFAULT_SIGMA_STAB_LIMIT,
    dsdt_abort: float = DEFAULT_DSDT_ABORT,
):
    """Inputs: posterior `mu` (2,), `Sigma` (2,2), and the stability
    derivative `d_s_dt` over the last two updates (s_now - s_prev).
    """
    mass = float(mu[0])
    stability = float(mu[1])
    sigma_m = float(Sigma[0, 0])
    sigma_s = float(Sigma[1, 1])

    if mass > mass_limit:
        return "ABORT", f"Mass {mass:.2f} kg exceeds limit {mass_limit:.2f} kg"
    if stability < stability_min:
        return "ABORT", f"Stability {stability:.2f} below {stability_min:.2f} — grasp slipping"
    if d_s_dt < dsdt_abort:
        return "ABORT", f"Stability collapsing fast (ds/dt={d_s_dt:+.3f}) — re-grasp now"

    if sigma_m > sigma_mass_limit:
        return "WAIT", f"Mass uncertainty σ²={sigma_m:.3f} > {sigma_mass_limit:.2f}"
    if sigma_s > sigma_stab_limit:
        return "WAIT", f"Stability uncertainty σ²={sigma_s:.3f} > {sigma_stab_limit:.2f}"

    if stability < stability_proceed:
        return "WAIT", f"Stability {stability:.2f} below proceed threshold {stability_proceed:.2f}"

    return (
        "PROCEED",
        f"mass={mass:.2f}kg σ²={sigma_m:.3f}  stab={stability:.2f} σ²={sigma_s:.3f}",
    )
