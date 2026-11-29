"""Colour fidelity of a reconstructed garment image.

The first live reconstruction (29 Nov 2026) came back visibly lighter and
greyer than the real navy jacket. This module measures that: it compares
the dominant colour of the generated garment with a reference colour, using
CIEDE2000 (ΔE00), the standard perceptual colour difference.

Rough guide to ΔE00: < 2 barely perceptible, 2-10 noticeable at a glance,
> 10 clearly a different shade. The pass threshold is provisional until it
is calibrated on the golden evaluation set.
"""

from __future__ import annotations

import io
import math
from dataclasses import asdict, dataclass

import numpy as np
from PIL import Image

PASS_DELTA_E = 10.0  # provisional; calibrate on the golden set


def _srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0-255, shape (..., 3)) -> CIE Lab (D65)."""
    c = rgb.astype(np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ]
    )
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    L = 116 * f[..., 1] - 16
    a = 500 * (f[..., 0] - f[..., 1])
    b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([L, a, b], axis=-1)


def hex_to_lab(hex_colour: str) -> tuple[float, float, float]:
    h = hex_colour.strip().lstrip("#")
    if len(h) != 6:
        raise ValueError(f"not a #rrggbb colour: {hex_colour!r}")
    rgb = np.array([int(h[i : i + 2], 16) for i in (0, 2, 4)], dtype=np.float64)
    return tuple(float(v) for v in _srgb_to_lab(rgb))  # type: ignore[return-value]


def delta_e_2000(lab1: tuple[float, float, float], lab2: tuple[float, float, float]) -> float:
    """CIEDE2000 (Sharma, Wu & Dalal 2005), kL = kC = kH = 1."""
    L1, a1, b1 = lab1
    L2, a2, b2 = lab2
    C1, C2 = math.hypot(a1, b1), math.hypot(a2, b2)
    Cbar = (C1 + C2) / 2
    G = 0.5 * (1 - math.sqrt(Cbar**7 / (Cbar**7 + 25**7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360 if C1p else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360 if C2p else 0.0

    dLp = L2 - L1
    dCp = C2p - C1p
    if C1p * C2p == 0:
        dhp = 0.0
    elif abs(h2p - h1p) <= 180:
        dhp = h2p - h1p
    elif h2p - h1p > 180:
        dhp = h2p - h1p - 360
    else:
        dhp = h2p - h1p + 360
    dHp = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dhp / 2))

    Lbp = (L1 + L2) / 2
    Cbp = (C1p + C2p) / 2
    if C1p * C2p == 0:
        hbp = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        hbp = (h1p + h2p) / 2
    elif h1p + h2p < 360:
        hbp = (h1p + h2p + 360) / 2
    else:
        hbp = (h1p + h2p - 360) / 2

    T = (
        1
        - 0.17 * math.cos(math.radians(hbp - 30))
        + 0.24 * math.cos(math.radians(2 * hbp))
        + 0.32 * math.cos(math.radians(3 * hbp + 6))
        - 0.20 * math.cos(math.radians(4 * hbp - 63))
    )
    d_theta = 30 * math.exp(-(((hbp - 275) / 25) ** 2))
    Rc = 2 * math.sqrt(Cbp**7 / (Cbp**7 + 25**7))
    Sl = 1 + (0.015 * (Lbp - 50) ** 2) / math.sqrt(20 + (Lbp - 50) ** 2)
    Sc = 1 + 0.045 * Cbp
    Sh = 1 + 0.015 * Cbp * T
    Rt = -math.sin(math.radians(2 * d_theta)) * Rc
    return math.sqrt(
        (dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh)
    )


def garment_lab(image_bytes: bytes, *, drop_background: bool) -> tuple[float, float, float]:
    """Median Lab colour of the garment pixels.

    For generated product shots (`drop_background=True`) near-white, low-chroma
    pixels are treated as studio background and ignored. Median rather than
    mean so thin stripes don't shift the result.
    """
    with Image.open(io.BytesIO(image_bytes)) as img:
        rgba = img.convert("RGBA")
        rgba.thumbnail((256, 256))
        arr = np.asarray(rgba)
    rgb, alpha = arr[..., :3], arr[..., 3]
    lab = _srgb_to_lab(rgb)
    mask = alpha > 128
    if drop_background:
        chroma = np.hypot(lab[..., 1], lab[..., 2])
        mask &= ~((lab[..., 0] > 90) & (chroma < 8))
    pixels = lab[mask]
    if len(pixels) < 50:  # almost everything is background: fall back to all pixels
        pixels = lab.reshape(-1, 3)
    med = np.median(pixels, axis=0)
    return float(med[0]), float(med[1]), float(med[2])


@dataclass(frozen=True)
class FidelityReport:
    reference: str  # what the generated colour was compared with
    reference_hex: str | None
    delta_e: float
    lightness_shift: float  # generated L* minus reference L*; > 0 means lighter
    status: str  # "pass" | "review"
    threshold: float = PASS_DELTA_E

    def as_dict(self) -> dict:
        return asdict(self)


def colour_fidelity(generated: bytes, reference_hex: str | None, crop: bytes) -> FidelityReport:
    """Compare against the colour observed in the photo (user correction first,
    then the analysis' observed hex), falling back to the crop's median."""
    gen = garment_lab(generated, drop_background=True)
    if reference_hex:
        ref, label = hex_to_lab(reference_hex), "observed_hex"
    else:
        ref, label = garment_lab(crop, drop_background=False), "crop_median"
    de = delta_e_2000(ref, gen)
    return FidelityReport(
        reference=label,
        reference_hex=reference_hex,
        delta_e=round(de, 2),
        lightness_shift=round(gen[0] - ref[0], 2),
        status="pass" if de <= PASS_DELTA_E else "review",
    )
