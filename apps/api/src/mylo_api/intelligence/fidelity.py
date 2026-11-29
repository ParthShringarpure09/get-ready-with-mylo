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


def lab_to_hex(lab: tuple[float, float, float]) -> str:
    L, a, b = lab
    fy = (L + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200
    d = 6 / 29

    def finv(t: float) -> float:
        return t**3 if t > d else 3 * d * d * (t - 4 / 29)

    xyz = np.array([finv(fx) * 0.95047, finv(fy) * 1.0, finv(fz) * 1.08883])
    m = np.array(
        [
            [3.2404542, -1.5371385, -0.4985314],
            [-0.9692660, 1.8760108, 0.0415560],
            [0.0556434, -0.2040259, 1.0572252],
        ]
    )
    rgb = m @ xyz
    rgb = np.where(
        rgb <= 0.0031308, 12.92 * rgb, 1.055 * np.power(np.clip(rgb, 0, None), 1 / 2.4) - 0.055
    )
    r, g, bl = (int(round(min(max(v, 0.0), 1.0) * 255)) for v in rgb)
    return f"#{r:02x}{g:02x}{bl:02x}"


WHITE_BALANCE = "shades-of-grey p=6"


def _to_linear(rgb255: np.ndarray) -> np.ndarray:
    c = rgb255.astype(np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _to_srgb255(lin: np.ndarray) -> np.ndarray:
    lin = np.clip(lin, 0.0, 1.0)
    c = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * lin ** (1 / 2.4) - 0.055)
    return np.clip(c * 255.0, 0, 255)


def estimate_illuminant(photo: bytes, p: int = 6) -> np.ndarray:
    """Colour of the room's light, from the whole photo ("shades of grey",
    Finlayson & Trezzi 2004). Phone photos under indoor light carry a strong
    warm cast: in the first live photo a navy jacket's raw pixels were a warm
    grey (#464040). People see through the cast; raw pixels don't.
    Returns per-channel gains in linear RGB, normalised to mean 1."""
    with Image.open(io.BytesIO(photo)) as img:
        small = img.convert("RGB")
        small.thumbnail((256, 256))
        lin = _to_linear(np.asarray(small)).reshape(-1, 3)
    ill = (lin**p).mean(axis=0) ** (1 / p)
    return ill / ill.mean()


def photo_garment_lab(
    crop: bytes,
    hint: tuple[float, float, float] | None,
    k: int = 4,
    illuminant: np.ndarray | None = None,
) -> tuple[tuple[float, float, float], float]:
    """The garment's colour measured from real pixels of the photo crop.

    A bounding-box crop also contains neighbours (a tie crop includes the
    jacket behind it), so pixels are grouped into `k` colour clusters
    (k-means in Lab). The cluster nearest the analysis' colour `hint` is the
    garment; without a hint, the largest cluster. The hint only *chooses* a
    cluster; the reported colour is the cluster's median real pixel.
    Returns (Lab, share of crop pixels in that cluster).
    """
    with Image.open(io.BytesIO(crop)) as img:
        small = img.convert("RGB")
        small.thumbnail((96, 96))
        rgb = np.asarray(small)
    if illuminant is not None:  # neutralise the room's light first
        rgb = _to_srgb255(_to_linear(rgb) / illuminant)
    pixels = _srgb_to_lab(rgb).reshape(-1, 3)
    rng = np.random.default_rng(0)  # deterministic: same crop, same answer
    k = min(k, len(pixels))
    centres = pixels[rng.choice(len(pixels), size=k, replace=False)]
    for _ in range(25):
        dist = np.linalg.norm(pixels[:, None, :] - centres[None, :, :], axis=2)
        labels = dist.argmin(axis=1)
        new = np.array(
            [
                pixels[labels == j].mean(axis=0) if (labels == j).any() else centres[j]
                for j in range(k)
            ]
        )
        if np.allclose(new, centres):
            break
        centres = new
    counts = np.bincount(labels, minlength=k)
    if hint is not None:
        chosen = min(
            (j for j in range(k) if counts[j]),
            key=lambda j: delta_e_2000(tuple(centres[j]), hint),
        )
    else:
        chosen = int(counts.argmax())
    med = np.median(pixels[labels == chosen], axis=0)
    return (float(med[0]), float(med[1]), float(med[2])), float(counts[chosen] / len(pixels))


@dataclass(frozen=True)
class FidelityReport:
    reference: str  # "user_hex" | "photo_pixels"
    reference_hex: str  # the colour the generated image was judged against
    delta_e: float
    lightness_shift: float  # generated L* minus reference L*; > 0 means lighter
    status: str  # "pass" | "review"
    threshold: float = PASS_DELTA_E
    reference_share: float | None = None  # photo_pixels: share of crop in the garment cluster
    white_balance: str | None = None  # photo_pixels: correction applied before measuring
    # For transparency: distance to the analysis' own colour reading.
    observed_hex: str | None = None
    delta_e_vs_observed_hex: float | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def colour_fidelity(
    generated: bytes,
    crop: bytes,
    *,
    user_hex: str | None,
    observed_hex: str | None,
    photo: bytes | None = None,
) -> FidelityReport:
    """Judge the generated colour against, in order of trust:
    1. a colour the owner set (`user_hex`), else
    2. real pixels from the photo crop (`photo_pixels`), white-balanced with
       the light estimated from the whole `photo` when it is given.

    The analysis' hex is never the reference (it is itself a model reading;
    on the first live run it was noticeably off), but it is reported too.
    """
    gen = garment_lab(generated, drop_background=True)
    hint = hex_to_lab(observed_hex) if observed_hex else None
    share = None
    if user_hex:
        ref, label = hex_to_lab(user_hex), "user_hex"
    else:
        illuminant = estimate_illuminant(photo) if photo is not None else None
        ref, share = photo_garment_lab(crop, hint, illuminant=illuminant)
        label = "photo_pixels"
    de = delta_e_2000(ref, gen)
    return FidelityReport(
        reference=label,
        reference_hex=user_hex or lab_to_hex(ref),
        delta_e=round(de, 2),
        lightness_shift=round(gen[0] - ref[0], 2),
        status="pass" if de <= PASS_DELTA_E else "review",
        reference_share=round(share, 3) if share is not None else None,
        white_balance=WHITE_BALANCE if (label == "photo_pixels" and photo is not None) else None,
        observed_hex=observed_hex,
        delta_e_vs_observed_hex=round(delta_e_2000(hint, gen), 2) if hint else None,
    )
