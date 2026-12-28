"""USDA soil texture triangle for co-located SoilGrids mineral fractions."""
import numpy as np

TEXTURES = (
    "Sand", "Loamy sand", "Sandy loam", "Loam", "Silt loam", "Silt",
    "Sandy clay loam", "Clay loam", "Silty clay loam", "Sandy clay", "Silty clay", "Clay",
)


def textures(sand, silt, clay, mask):
    """Count classifications across sampled locations, never combine separate medians.

    Inputs use integer g/kg. Permit only the rounding error from three fractions
    rounded to the nearest g/kg. Compare ratios by cross multiplication to keep
    exact boundary values on the correct side of each texture-triangle edge.
    """
    a, b, c = (np.asarray(v, dtype=float)[mask] for v in (sand, silt, clay))
    total = a + b + c
    valid = ((np.abs(total - 1000) <= 1) & np.isfinite(total)
             & (a >= 0) & (b >= 0) & (c >= 0) & (np.maximum.reduce([a,b,c]) <= 1000))
    # Percentages scaled by the sum, including at 999 and 1001 g/kg.
    x, y, z = (v[valid] * 100 for v in (a, b, c))
    t = total[valid]
    triangle = [
        2*y + 3*z < 30*t,
        (2*y + 3*z >= 30*t) & (y + 2*z < 30*t),
        ((z >= 7*t) & (z < 20*t) & (x > 52*t) & (y+2*z >= 30*t))
        | ((z < 7*t) & (y < 50*t) & (y+2*z >= 30*t)),
        (z >= 7*t) & (z < 27*t) & (y >= 28*t) & (y < 50*t) & (x <= 52*t),
        ((y >= 50*t) & (z >= 12*t) & (z < 27*t))
        | ((y >= 50*t) & (y < 80*t) & (z < 12*t)),
        (y >= 80*t) & (z < 12*t),
        (z >= 20*t) & (z < 35*t) & (y < 28*t) & (x > 45*t),
        (z >= 27*t) & (z < 40*t) & (x > 20*t) & (x <= 45*t),
        (z >= 27*t) & (z < 40*t) & (x <= 20*t),
        (z >= 35*t) & (x > 45*t),
        (z >= 40*t) & (y >= 40*t),
        (z >= 40*t) & (x <= 45*t) & (y < 40*t),
    ]
    classes = np.select(triangle, np.arange(len(TEXTURES)), default=-1)
    counts = np.bincount(classes[classes >= 0], minlength=len(TEXTURES))
    count = int(counts.sum())
    shares = [{"name": TEXTURES[i], "count": int(n), "percent": round(100*int(n)/count, 2)}
              for i, n in enumerate(counts) if n]
    shares.sort(key=lambda row: -row["count"])
    return {"types": shares, "valid": count, "samples": int(total.size)}
