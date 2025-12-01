from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence, Tuple


@dataclass(frozen=True)
class LightSource:
    """
    Simple Diablo-style falloff light.

    x/z are expressed in tile coordinates so the renderer can evaluate light
    intensity without extra conversions.
    """

    x: float
    z: float
    radius: float
    intensity: float = 1.0
    falloff: float = 1.0


def light_signature(lights: Sequence[LightSource] | None) -> Tuple[Tuple[float, float, float, float, float], ...]:
    """
    Return a stable tuple signature (rounded) that can be used by caches to
    detect when light parameters change between frames.
    """

    if not lights:
        return ()
    signature: list[Tuple[float, float, float, float, float]] = []
    for light in lights:
        signature.append(
            (
                round(light.x, 3),
                round(light.z, 3),
                round(light.radius, 3),
                round(light.intensity, 3),
                round(light.falloff, 3),
            )
        )
    return tuple(signature)


def sample_tile_light(
    lights: Iterable[LightSource] | None,
    tx: float,
    tz: float,
    ambient: float = 0.1,
) -> float:
    """
    Approximate the light intensity for a tile center using simple radial
    falloff. Returns a clamped value in [0, 1].
    """

    intensity = ambient
    if lights:
        for light in lights:
            dx = tx - light.x
            dz = tz - light.z
            dist = (dx * dx + dz * dz) ** 0.5
            if dist >= light.radius or light.radius <= 0.0:
                continue
            normalized = max(0.0, 1.0 - (dist / light.radius) ** max(1.0, light.falloff))
            intensity = max(intensity, normalized * light.intensity)
    return max(0.05, min(1.0, intensity))
