"""Safety decision gate for the mass estimator.

Returns one of:
    "WAIT"    — filter has not converged yet, keep collecting
    "ABORT"   — estimated mass exceeds safety limit, drop the payload
    "PROCEED" — safe to continue the grasp/lift
"""

DEFAULT_MASS_LIMIT_KG = 6.0
DEFAULT_SIGMA_LIMIT = 0.5


def make_decision(
    mu,
    Sigma,
    mass_limit: float = DEFAULT_MASS_LIMIT_KG,
    sigma_limit: float = DEFAULT_SIGMA_LIMIT,
):
    mass = float(mu[0])
    uncertainty = float(Sigma[0, 0])

    if uncertainty > sigma_limit:
        return "WAIT", f"High uncertainty (sigma={uncertainty:.3f}) — collecting data"
    if mass > mass_limit:
        return "ABORT", f"Mass {mass:.2f} kg exceeds limit {mass_limit:.2f} kg"
    return "PROCEED", f"Mass {mass:.2f} kg, sigma={uncertainty:.3f} — safe to lift"
