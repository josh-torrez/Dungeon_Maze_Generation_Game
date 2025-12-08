# sprite_atlas.py

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Dict, List, Sequence

from PIL import Image

# Default 8-way facing order (S -> clockwise)
DEFAULT_DIRECTION_ORDER: Sequence[str] = (
    "S",
    "SW",
    "W",
    "NW",
    "N",
    "NE",
    "E",
    "SE",
)


@dataclass(frozen=True)
class SpriteFrame:
    """Frame metadata (UVs and pixel bounds)."""

    direction: str
    index: int
    u0: float
    v0: float
    u1: float
    v1: float
    pixel_bounds: tuple[int, int, int, int]


@dataclass
class DirectionAnimation:
    """Frames for a single facing direction."""

    direction: str
    frames: List[SpriteFrame]


@dataclass
class SpriteAtlas:
    """Sprite UV cache for a single animation state."""

    texture_id: int
    image_size: tuple[int, int]
    frames_per_direction: int
    direction_order: List[str]
    directions: Dict[str, DirectionAnimation]
    default_direction: str
    frame_width: int
    frame_height: int
    row_padding: int

    def frame_count(self, direction: str) -> int:
        anim = self.directions.get(direction) or self.directions.get(self.default_direction)
        return len(anim.frames) if anim else 0

    def get_frame(self, direction: str, frame_index: int) -> SpriteFrame | None:
        anim = self.directions.get(direction) or self.directions.get(self.default_direction)
        if not anim or not anim.frames:
            return None
        return anim.frames[frame_index % len(anim.frames)]


@dataclass
class SpriteAnimationSet:
    """Named collection of sprite atlases."""

    states: Dict[str, SpriteAtlas]
    default_state: str = "idle"

    def resolve_state(self, state: str | None) -> str:
        if state and state in self.states:
            return state
        return self.default_state

    def atlas(self, state: str | None = None) -> SpriteAtlas:
        resolved = self.resolve_state(state)
        atlas = self.states.get(resolved)
        if atlas is None:
            # Fallback to whatever is available to avoid crashes.
            atlas = next(iter(self.states.values()))
        return atlas


def load_sprite_atlas(
    load_texture_func,
    image_path: str | None = None,
    *,
    direction_order: Sequence[str] | None = None,
    frames_per_direction: int = 8,
    rows: int | None = None,
    row_padding: int = 0,
) -> SpriteAtlas:
    """Load a sprite atlas and cache UVs for each direction/frame."""

    if direction_order is None:
        direction_order = DEFAULT_DIRECTION_ORDER

    if rows is None:
        rows = len(direction_order)

    if image_path is None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        image_path = os.path.join(base_dir, "Assets", "sprite_atlas.png")

    tex_id = load_texture_func(image_path)
    if tex_id is None:
        raise RuntimeError(f"Unable to load sprite atlas texture: {image_path}")

    with Image.open(image_path) as img:
        width, height = img.size

    frame_width, width_remainder = divmod(width, frames_per_direction)
    if width_remainder != 0:
        raise ValueError(
            f"Atlas width {width} not divisible by frames_per_direction={frames_per_direction} (file={image_path})"
        )

    usable_height = height - row_padding * (rows - 1)
    if usable_height <= 0:
        raise ValueError(f"Atlas height {height} too small for {rows} rows with padding {row_padding}")

    frame_height, height_remainder = divmod(usable_height, rows)
    if height_remainder != 0:
        raise ValueError(
            f"Atlas height {height} incompatible with rows={rows} and padding={row_padding} (file={image_path})"
        )

    directions = _build_direction_cache(
        image_width=width,
        image_height=height,
        direction_order=direction_order,
        frames_per_direction=frames_per_direction,
        frame_width=frame_width,
        frame_height=frame_height,
        row_padding=row_padding,
    )

    if not directions:
        raise RuntimeError("Sprite atlas does not contain any directions")

    default_direction = next((d for d in direction_order if d in directions), next(iter(directions)))

    return SpriteAtlas(
        texture_id=tex_id,
        image_size=(width, height),
        frames_per_direction=frames_per_direction,
        direction_order=list(direction_order),
        directions=directions,
        default_direction=default_direction,
        frame_width=frame_width,
        frame_height=frame_height,
        row_padding=row_padding,
    )


def _build_direction_cache(
    *,
    image_width: int,
    image_height: int,
    direction_order: Sequence[str],
    frames_per_direction: int,
    frame_width: int,
    frame_height: int,
    row_padding: int,
) -> Dict[str, DirectionAnimation]:
    cols = frames_per_direction
    rows = len(direction_order)
    if cols <= 0 or rows <= 0:
        return {}

    directions: Dict[str, DirectionAnimation] = {}
    for row_idx, direction in enumerate(direction_order):
        y0 = row_idx * (frame_height + row_padding)
        y1 = y0 + frame_height

        frames: List[SpriteFrame] = []
        for frame_idx in range(cols):
            x0 = frame_idx * frame_width
            x1 = x0 + frame_width
            frames.append(
                SpriteFrame(
                    direction=direction,
                    index=frame_idx,
                    u0=x0 / image_width,
                    v0=y0 / image_height,
                    u1=x1 / image_width,
                    v1=y1 / image_height,
                    pixel_bounds=(x0, y0, x1, y1),
                )
            )
        directions[direction] = DirectionAnimation(direction=direction, frames=frames)

    return directions


def build_placeholder_sprite_atlas(
    load_texture_func,
    *,
    label: str = "placeholder",
    color: tuple[int, int, int, int] = (255, 0, 255, 255),
    frames_per_direction: int = 1,
    direction_order: Sequence[str] | None = None,
    frame_size: int = 32,
) -> SpriteAtlas:
    """
    Create a solid-color atlas so animation code can run without source art.
    """

    if frames_per_direction <= 0:
        frames_per_direction = 1
    order = tuple(direction_order or DEFAULT_DIRECTION_ORDER)
    if not order:
        order = DEFAULT_DIRECTION_ORDER
    rows = len(order)
    width = frame_size * frames_per_direction
    height = frame_size * rows

    image = Image.new("RGBA", (width, height), color=color)
    try:
        texture_id = load_texture_func(image=image, label=label)
    finally:
        image.close()

    if texture_id is None:
        raise RuntimeError(f"Unable to build placeholder sprite atlas '{label}'")

    directions = _build_direction_cache(
        image_width=width,
        image_height=height,
        direction_order=order,
        frames_per_direction=frames_per_direction,
        frame_width=frame_size,
        frame_height=frame_size,
        row_padding=0,
    )
    default_direction = next((d for d in order if d in directions), order[0])
    return SpriteAtlas(
        texture_id=texture_id,
        image_size=(width, height),
        frames_per_direction=frames_per_direction,
        direction_order=list(order),
        directions=directions,
        default_direction=default_direction,
        frame_width=frame_size,
        frame_height=frame_size,
        row_padding=0,
    )
