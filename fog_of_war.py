from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass
class FogOfWar:
    width: int
    height: int
    visited: list[list[bool]]
    debug_full_reveal: bool = False

    @classmethod
    def create(cls, width: int, height: int) -> "FogOfWar":
        return cls(width=width, height=height, visited=[[False for _ in range(width)] for _ in range(height)])

    def reveal(self, center_x: float, center_z: float, radius: float) -> None:
        if radius <= 0.0:
            return
        min_x = max(0, int(center_x - radius))
        max_x = min(self.width - 1, int(center_x + radius))
        min_z = max(0, int(center_z - radius))
        max_z = min(self.height - 1, int(center_z + radius))
        radius_sq = radius * radius
        for tz in range(min_z, max_z + 1):
            for tx in range(min_x, max_x + 1):
                dx = tx + 0.5 - center_x
                dz = tz + 0.5 - center_z
                if dx * dx + dz * dz <= radius_sq:
                    self.visited[tz][tx] = True

    def set_full_reveal(self, enabled: bool) -> None:
        self.debug_full_reveal = enabled

    def is_revealed(self, tx: int, tz: int) -> bool:
        if self.debug_full_reveal:
            return True
        if 0 <= tz < self.height and 0 <= tx < self.width:
            return self.visited[tz][tx]
        return False
