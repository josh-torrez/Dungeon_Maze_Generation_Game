from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, Optional, Sequence

from game.assets_loaders.sprite_atlas import (
    SpriteAnimationSet,
    SpriteAtlas,
    load_sprite_atlas,
    build_placeholder_sprite_atlas,
    DEFAULT_DIRECTION_ORDER,
)


@dataclass(frozen=True)
class AnimationSpec:
    filename: str
    frames: int
    row_padding: int = 1
    direction_order: Sequence[str] | None = None
    cell_size: tuple[int, int] | None = None


PLAYER_PLACEHOLDER_COLORS = {
    "idle": (180, 80, 255, 255),
    "walk": (80, 200, 255, 255),
    "attack": (255, 140, 60, 255),
    "death": (200, 40, 40, 255),
    "hit": (255, 220, 120, 255),
}


PLAYER_ANIMATION_SPECS: Dict[str, AnimationSpec] = {
    "idle": AnimationSpec(
        filename="player_atlas_idle.png",
        frames=8,
        row_padding=1,
        direction_order=DEFAULT_DIRECTION_ORDER,
        cell_size=(96, 96),
    ),
    "walk": AnimationSpec(
        filename="player_atlas_walk.png",
        frames=8,
        row_padding=1,
        direction_order=DEFAULT_DIRECTION_ORDER,
        cell_size=(96, 96),
    ),
    "attack": AnimationSpec(
        filename="player_atlas_attack.png",
        frames=12,
        row_padding=1,
        direction_order=DEFAULT_DIRECTION_ORDER,
        cell_size=(128, 128),
    ),
    "death": AnimationSpec(
        filename="player_atlas_death.png",
        frames=20,
        row_padding=1,
        direction_order=DEFAULT_DIRECTION_ORDER,
        cell_size=(128, 96),
    ),
    "hit": AnimationSpec(
        filename="player_atlas_hit.png",
        frames=7,
        row_padding=1,
        direction_order=DEFAULT_DIRECTION_ORDER,
        cell_size=(96, 96),
    ),
}


def load_player_animation_set(
    load_texture_func,
    *,
    assets_dir: str,
) -> SpriteAnimationSet:
    states: Dict[str, SpriteAtlas] = {}
    for state, spec in PLAYER_ANIMATION_SPECS.items():
        image_path = os.path.join(assets_dir, spec.filename)
        placeholder_color = PLAYER_PLACEHOLDER_COLORS.get(state, (255, 0, 255, 255))
        try:
            if not os.path.exists(image_path):
                raise FileNotFoundError(image_path)
            atlas = load_sprite_atlas(
                load_texture_func,
                image_path,
                frames_per_direction=spec.frames,
                row_padding=spec.row_padding,
                direction_order=spec.direction_order,
            )
        except Exception as exc:
            print(f"[player_animations] Failed to load '{state}' atlas ({exc}); using placeholder.")
            atlas = build_placeholder_sprite_atlas(
                load_texture_func,
                label=f"player_{state}_placeholder",
                color=placeholder_color,
                frames_per_direction=max(1, spec.frames),
                direction_order=spec.direction_order or DEFAULT_DIRECTION_ORDER,
            )
        states[state] = atlas
    default_state = "idle" if "idle" in states else next(iter(states))
    return SpriteAnimationSet(states=states, default_state=default_state)
