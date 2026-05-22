# cursor.py

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

from OpenGL.GL import (
    GL_BLEND,
    GL_ONE,
    GL_ONE_MINUS_SRC_ALPHA,
    GL_QUADS,
    GL_SRC_ALPHA,
    GL_TEXTURE_2D,
    glBegin,
    glBlendFunc,
    glColor4f,
    glDisable,
    glEnable,
    glEnd,
    glUseProgram,
    glVertex2f,
)

from game.entities.enemies import Enemy, pick_enemy_at_screen_pos
from game.rendering.perspective import iso_half_extents
from game.rendering.shader_program import ShaderProgram


@dataclass
class CursorManager:
    exit_tile: tuple[int, int] | None = None
    hovered_enemy: Enemy | None = None
    exit_hovered: bool = False

    def update(
        self,
        enemies: list[Enemy],
        view,
        dungeon,
        screen_w: int,
        screen_h: int,
        iso_tile_width: float,
        iso_aspect: float,
        mouse_pos: tuple[int, int],
    ) -> None:
        self.hovered_enemy = pick_enemy_at_screen_pos(
            enemies,
            view,
            dungeon,
            screen_w,
            screen_h,
            iso_tile_width,
            iso_aspect,
            mouse_pos,
        )
        self.exit_hovered = self._is_mouse_over_exit(
            view,
            dungeon,
            screen_w,
            screen_h,
            iso_tile_width,
            iso_aspect,
            mouse_pos,
        )

    def render_exit_highlight(
        self,
        view,
        dungeon,
        screen_w: int,
        screen_h: int,
        iso_tile_width: float,
        iso_aspect: float,
        shader: ShaderProgram | None = None,
    ) -> None:
        if not self.exit_tile or not self.exit_hovered:
            return
        projected = self._project_exit_tile(
            view,
            dungeon,
            screen_w,
            screen_h,
            iso_tile_width,
            iso_aspect,
        )
        if projected is None:
            return
        sx, sy, half_w, half_h = projected

        pad = 6.0
        top = (sx, sy - half_h - pad)
        right = (sx + half_w + pad, sy + pad)
        bottom = (sx, sy + half_h + pad)
        left = (sx - half_w - pad, sy + pad)

        glBlendFunc(GL_SRC_ALPHA, GL_ONE)
        if shader:
            shader.use()
            shader.set_uniform_1i("u_texture", 0)
            shader.set_uniform_1i("u_alpha_only", 1)
            shader.set_uniform_4f("u_tint", 1.0, 1.0, 1.0, 0.85)
        else:
            glUseProgram(0)
            glColor4f(1.0, 1.0, 1.0, 0.85)

        glDisable(GL_TEXTURE_2D)
        glBegin(GL_QUADS)
        glVertex2f(*top)
        glVertex2f(*right)
        glVertex2f(*bottom)
        glVertex2f(*left)
        glEnd()
        glEnable(GL_TEXTURE_2D)

        if shader:
            shader.set_uniform_1i("u_alpha_only", 0)
            shader.stop()

        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    def _is_mouse_over_exit(
        self,
        view,
        dungeon,
        screen_w: int,
        screen_h: int,
        iso_tile_width: float,
        iso_aspect: float,
        mouse_pos: tuple[int, int],
    ) -> bool:
        if not self.exit_tile:
            return False
        projected = self._project_exit_tile(
            view,
            dungeon,
            screen_w,
            screen_h,
            iso_tile_width,
            iso_aspect,
        )
        if projected is None:
            return False
        sx, sy, half_w, half_h = projected
        mx, my = mouse_pos
        if half_w <= 0 or half_h <= 0:
            return False
        rel = abs(mx - sx) / half_w + abs(my - sy) / half_h
        return rel <= 1.0

    def _project_exit_tile(
        self,
        view,
        dungeon,
        screen_w: int,
        screen_h: int,
        iso_tile_width: float,
        iso_aspect: float,
    ) -> tuple[float, float, float, float] | None:
        if not self.exit_tile:
            return None
        vx, _, vz = dungeon.voxel_scale
        center_tx = float(view.tile_x)
        center_tz = float(view.tile_y)
        tx = self.exit_tile[0] + 0.5
        tz = self.exit_tile[1] + 0.5
        dx = tx - center_tx
        dz = tz - center_tz
        center_sx = screen_w // 2
        center_sy = screen_h // 2
        half_w, half_h = iso_half_extents(iso_tile_width, iso_aspect)
        sx = center_sx + (dx - dz) * half_w
        sy = center_sy + (dx + dz) * half_h
        return sx, sy, half_w, half_h
