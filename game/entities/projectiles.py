from __future__ import annotations

import math
import os
import tempfile
from dataclasses import dataclass, field
from typing import List, Tuple, TYPE_CHECKING

from OpenGL.GL import *
from PIL import Image

from game.entities.player import SpriteLoader
from game.rendering.perspective import iso_half_extents
from game.rendering.shader_program import ShaderProgram
from game.assets_loaders.sprite_atlas import SpriteAnimationSet, load_sprite_atlas

if TYPE_CHECKING:
    from game.entities.enemies import Enemy
    from game.entities.player import Player


ARROW_DIRECTION_ORDER: Tuple[str, ...] = (
    "E",
    "ENE",
    "NE",
    "NNE",
    "N",
    "NNW",
    "NW",
    "WNW",
    "W",
    "WSW",
    "SW",
    "SSW",
    "S",
    "SSE",
    "SE",
    "ESE",
)

ARROW_ATLAS_ROW_ORDER: Tuple[str, ...] = (
    "S",
    "SSW",
    "SW",
    "WSW",
    "W",
    "WNW",
    "NW",
    "NNW",
    "N",
    "NNE",
    "NE",
    "ENE",
    "E",
    "ESE",
    "SE",
    "SSE",
)

ARROW_FRAME_SIZE = 96
ARROW_ROW_PADDING = 1
ARROW_COL_PADDING = 1
ARROW_EDGE_PADDING = 1


@dataclass
class Projectile:
    x: float
    z: float
    vx: float
    vz: float
    speed: float
    lifetime: float
    sprite: SpriteLoader
    radius: float = 0.2
    elapsed: float = 0.0
    active: bool = True

    def update(self, dt: float) -> None:
        if not self.active:
            return
        self.elapsed += dt
        if self.elapsed >= self.lifetime:
            self.active = False
            return
        self.x += self.vx * self.speed * dt
        self.z += self.vz * self.speed * dt
        self.sprite.update(dt, True)

    def render(
        self,
        view,
        dungeon,
        screen_w: int,
        screen_h: int,
        iso_tile_width: float,
        iso_aspect: float,
        shader: ShaderProgram | None = None,
    ) -> None:
        if not self.active:
            return

        vx, _, vz = dungeon.voxel_scale
        center_tx = float(view.tile_x)
        center_tz = float(view.tile_y)
        tx = self.x / vx
        tz = self.z / vz
        center_sx = screen_w // 2
        center_sy = screen_h // 2
        half_w, half_h = iso_half_extents(iso_tile_width, iso_aspect)
        tile_h = half_h * 2.0
        dx = tx - center_tx
        dz = tz - center_tz
        sx = center_sx + (dx - dz) * half_w
        sy = center_sy + (dx + dz) * half_h
        frame_w, frame_h = self.sprite.get_frame_pixel_size()
        base_px = ARROW_FRAME_SIZE
        width_scale = frame_w / base_px if base_px > 0 else 1.0
        height_scale = frame_h / base_px if base_px > 0 else 1.0
        sprite_w = iso_tile_width * 0.45 * width_scale
        sprite_h = tile_h * 0.45 * height_scale
        left = sx - sprite_w / 2.0
        right = sx + sprite_w / 2.0
        bottom = sy
        top = sy - sprite_h
        u0, v0, u1, v1 = self.sprite.get_current_uv()
        texture_id = self.sprite.get_current_texture_id()
        if texture_id is None:
            return

        glPushAttrib(GL_ENABLE_BIT | GL_CURRENT_BIT | GL_DEPTH_BUFFER_BIT)
        glDisable(GL_LIGHTING)
        glDisable(GL_DEPTH_TEST)
        glEnable(GL_TEXTURE_2D)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glDepthMask(GL_FALSE)

        glMatrixMode(GL_PROJECTION)
        glPushMatrix()
        glLoadIdentity()
        glOrtho(0, screen_w, screen_h, 0, -1, 1)

        glMatrixMode(GL_MODELVIEW)
        glPushMatrix()
        glLoadIdentity()

        glBindTexture(GL_TEXTURE_2D, texture_id)
        glColor4f(1.0, 1.0, 1.0, 1.0)
        if shader is not None:
            shader.use()
            shader.set_uniform_1i("u_texture", 0)
            shader.set_uniform_4f("u_tint", 1.0, 1.0, 1.0, 1.0)
        else:
            glUseProgram(0)

        glBegin(GL_QUADS)
        glTexCoord2f(u0, v0)
        glVertex2f(left, top)
        glTexCoord2f(u1, v0)
        glVertex2f(right, top)
        glTexCoord2f(u1, v1)
        glVertex2f(right, bottom)
        glTexCoord2f(u0, v1)
        glVertex2f(left, bottom)
        glEnd()

        glPopMatrix()
        glMatrixMode(GL_PROJECTION)
        glPopMatrix()
        glMatrixMode(GL_MODELVIEW)

        if shader is not None:
            shader.stop()

        glPopAttrib()


@dataclass
class ArrowProjectile(Projectile):
    target: "Enemy" | None = None
    damage: int = 0
    applied: bool = False
    impact_delay: float = 0.05
    travel_distance: float = 0.0

    def update(self, dt: float) -> None:
        if not self.active:
            return
        prev_x = self.x
        prev_z = self.z
        super().update(dt)
        if not self.active:
            return
        self.travel_distance += math.hypot(self.x - prev_x, self.z - prev_z)
        if self.target is None or not self.target.is_alive():
            self.active = False
            return
        if self.elapsed < self.impact_delay:
            return
        dx = self.target.x - self.x
        dz = self.target.z - self.z
        distance = math.hypot(dx, dz)
        if distance <= max(self.radius, self.speed * dt * 0.5):
            self.target.apply_damage(self.damage)
            self.applied = True
            self.active = False


def _direction16_from_vector(dx: float, dz: float) -> str:
    angle = math.degrees(math.atan2(-dz, dx))
    if angle < 0:
        angle += 360.0
    sector = int((angle + 11.25) // 22.5) % 16
    return ARROW_DIRECTION_ORDER[sector]


def load_arrow_sprite_set(
    load_texture_func,
    assets_dir: str,
    filename: str = "arrow_atlas.png",
) -> SpriteAnimationSet:
    image_path = os.path.join(assets_dir, filename)
    if not os.path.exists(image_path):
        print(f"[projectiles] Missing arrow atlas at {image_path}; using placeholder.")
        return _build_placeholder_arrow_set(load_texture_func)
    atlas_path = _prepare_arrow_atlas_image(image_path)
    atlas = load_sprite_atlas(
        load_texture_func,
        atlas_path,
        frames_per_direction=1,
        row_padding=0,
        direction_order=ARROW_DIRECTION_ORDER,
    )
    if atlas_path != image_path:
        try:
            os.remove(atlas_path)
        except OSError:
            pass
    return SpriteAnimationSet(states={"default": atlas}, default_state="default")


def _build_placeholder_arrow_set(load_texture_func) -> SpriteAnimationSet:
    order = ARROW_DIRECTION_ORDER
    frame = ARROW_FRAME_SIZE
    rows = len(order)
    width = frame
    height = frame * rows
    placeholder = Image.new("RGBA", (width, height), (255, 255, 0, 255))
    texture_id = load_texture_func(image=placeholder, label="arrow_placeholder")
    placeholder.close()
    atlas = SpriteAtlas(
        texture_id=texture_id,
        image_size=(width, height),
        frames_per_direction=1,
        direction_order=list(order),
        directions={direction: DirectionAnimation(direction, [SpriteFrame(direction, 0, 0, row / rows, 1, (0, 0, frame, frame))]) for row, direction in enumerate(order)},
        default_direction=order[0],
        frame_width=frame,
        frame_height=frame,
        row_padding=0,
    )
    return SpriteAnimationSet(states={"default": atlas}, default_state="default")


def spawn_arrow_projectile(
    player: "Player",
    target: "Enemy",
    damage: int,
    arrow_sprite_set: SpriteAnimationSet,
    *,
    speed: float = 20.0,
    lifetime: float = 2.5,
    impact_delay: float = 0.08,
) -> ArrowProjectile | None:
    if target is None:
        return None
    dx = target.x - player.x
    dz = target.z - player.z
    distance = math.hypot(dx, dz)
    if distance <= 1e-5:
        norm_x, norm_z = 1.0, 0.0
    else:
        norm_x = dx / distance
        norm_z = dz / distance
    loader = SpriteLoader(arrow_sprite_set, frames_per_second=30.0, max_tick=1.0 / 120.0)
    loader.set_state("default")
    loader.set_direction(_direction16_from_vector(norm_x, norm_z))
    start_x = player.x + norm_x * 0.35
    start_z = player.z + norm_z * 0.35
    projectile = ArrowProjectile(
        x=start_x,
        z=start_z,
        vx=norm_x,
        vz=norm_z,
        speed=speed,
        lifetime=lifetime,
        sprite=loader,
        target=target,
        damage=damage,
        radius=0.25,
        impact_delay=impact_delay,
    )
    return projectile


def _prepare_arrow_atlas_image(image_path: str) -> str:
    dest_rows = ARROW_DIRECTION_ORDER
    source_rows = ARROW_ATLAS_ROW_ORDER
    rows = len(dest_rows)
    frame = ARROW_FRAME_SIZE
    row_pad = ARROW_ROW_PADDING
    with Image.open(image_path) as img:
        dest_height = frame * rows
        dest_width = frame
        trimmed = Image.new("RGBA", (dest_width, dest_height))
        for src_index, direction in enumerate(source_rows):
            try:
                dest_index = dest_rows.index(direction)
            except ValueError:
                continue
            src_y = ARROW_EDGE_PADDING + src_index * (frame + row_pad)
            src_box = (
                ARROW_EDGE_PADDING,
                src_y,
                ARROW_EDGE_PADDING + frame,
                src_y + frame,
            )
            region = img.crop(src_box)
            trimmed.paste(region, (0, dest_index * frame))
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
        trimmed.save(tmp.name)
        return tmp.name


def update_projectiles(projectiles: List[Projectile], dt: float) -> None:
    for projectile in projectiles:
        projectile.update(dt)


def render_projectiles(
    projectiles: List[Projectile],
    view,
    dungeon,
    screen_w: int,
    screen_h: int,
    iso_tile_width: float,
    iso_aspect: float,
    shader: ShaderProgram | None,
) -> None:
    for projectile in projectiles:
        projectile.render(view, dungeon, screen_w, screen_h, iso_tile_width, iso_aspect, shader)
