# obj_loader.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Optional, Callable
import os
import re

from OpenGL.GL import *


# ============================================================
#  MATERIALS
# ============================================================

@dataclass
class ObjMaterial:
    name: str
    Ka: Tuple[float, float, float] = (0.2, 0.2, 0.2)
    Kd: Tuple[float, float, float] = (0.8, 0.8, 0.8)
    Ks: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    Ns: float = 0.0
    d: float = 1.0
    map_Kd: Optional[str] = None
    texture_id: Optional[int] = None


def load_mtl(path: str, texture_loader: Optional[Callable[[str], int]] = None) -> Dict[str, ObjMaterial]:
    materials: Dict[str, ObjMaterial] = {}
    cur: Optional[ObjMaterial] = None

    dirname = os.path.dirname(path)

    if not os.path.isfile(path):
        return materials

    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.split()
            cmd = parts[0]

            if cmd == "newmtl":
                name = parts[1]
                cur = ObjMaterial(name=name)
                materials[name] = cur

            elif cur is None:
                continue

            elif cmd == "Ka" and len(parts) >= 4:
                cur.Ka = tuple(map(float, parts[1:4]))
            elif cmd == "Kd" and len(parts) >= 4:
                cur.Kd = tuple(map(float, parts[1:4]))
            elif cmd == "Ks" and len(parts) >= 4:
                cur.Ks = tuple(map(float, parts[1:4]))
            elif cmd == "Ns" and len(parts) >= 2:
                cur.Ns = float(parts[1])
            elif cmd in ("d", "Tr") and len(parts) >= 2:
                cur.d = float(parts[1])
            elif cmd == "map_Kd" and len(parts) >= 2:
                tex_name = " ".join(parts[1:])
                tex_path = os.path.join(dirname, tex_name)
                cur.map_Kd = tex_path
                if texture_loader is not None and os.path.isfile(tex_path):
                    cur.texture_id = texture_loader(tex_path)

    return materials


# ============================================================
#  GEOMETRY
# ============================================================

@dataclass
class Triangle:
    pos: List[Tuple[float, float, float]] = field(default_factory=list)
    uv: List[Tuple[float, float]] = field(default_factory=list)
    norm: List[Tuple[float, float, float]] = field(default_factory=list)


class ObjSubmesh:
    def __init__(self, name: str):
        self.name = name
        self.material_name: Optional[str] = None
        self.triangles: List[Triangle] = []

    def compute_bbox_xz(self) -> Tuple[float, float, float, float]:
        xs: List[float] = []
        zs: List[float] = []
        for tri in self.triangles:
            for (x, y, z) in tri.pos:
                xs.append(x)
                zs.append(z)
        if not xs or not zs:
            return 0.0, 0.0, 1.0, 1.0
        min_x, max_x = min(xs), max(xs)
        min_z, max_z = min(zs), max(zs)
        size_x = max_x - min_x or 1.0
        size_z = max_z - min_z or 1.0
        cx = 0.5 * (min_x + max_x)
        cz = 0.5 * (min_z + max_z)
        return cx, cz, size_x, size_z


class ObjModel:
    def __init__(
        self,
        path: str,
        materials: Dict[str, ObjMaterial],
        texture_loader: Optional[Callable[[str], int]] = None,  # kept for compatibility (unused)
    ):
        self.path = path
        self.materials = materials
        self.submeshes: Dict[str, ObjSubmesh] = {}
        # maps group name -> object name (o ...)
        self.group_to_object: Dict[str, str] = {}

        self._load_obj(path)

    # --------------------------------------------------------
    #  OBJ PARSER
    # --------------------------------------------------------
    def _load_obj(self, path: str) -> None:
        dirname = os.path.dirname(path)

        positions: List[Tuple[float, float, float]] = [None]  # 1-indexed
        texcoords: List[Tuple[float, float]] = [None]
        normals: List[Tuple[float, float, float]] = [None]

        current_submesh: Optional[ObjSubmesh] = None
        current_obj_name: str = ""
        current_mtl: Optional[str] = None

        face_re = re.compile(r"(\d+)(?:/(\d*)?(?:/(\d+))?)?")

        if not os.path.isfile(path):
            return

        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split()
                cmd = parts[0]

                if cmd == "v" and len(parts) >= 4:
                    positions.append(tuple(map(float, parts[1:4])))

                elif cmd == "vt" and len(parts) >= 3:
                    u, v = map(float, parts[1:3])
                    texcoords.append((u, v))

                elif cmd == "vn" and len(parts) >= 4:
                    normals.append(tuple(map(float, parts[1:4])))

                elif cmd == "o" and len(parts) >= 2:
                    current_obj_name = parts[1]

                elif cmd == "g" and len(parts) >= 2:
                    gname = parts[1]
                    if gname not in self.submeshes:
                        self.submeshes[gname] = ObjSubmesh(gname)
                    current_submesh = self.submeshes[gname]
                    current_submesh.material_name = current_mtl
                    if current_obj_name:
                        self.group_to_object[gname] = current_obj_name

                elif cmd == "usemtl" and len(parts) >= 2:
                    current_mtl = parts[1]
                    if current_submesh is not None:
                        current_submesh.material_name = current_mtl

                elif cmd == "f" and len(parts) >= 4:
                    if current_submesh is None:
                        # fallback submesh if no "g" was specified
                        gname = "default"
                        if gname not in self.submeshes:
                            self.submeshes[gname] = ObjSubmesh(gname)
                        current_submesh = self.submeshes[gname]
                        current_submesh.material_name = current_mtl

                    verts = parts[1:]
                    # fan triangulation for ngons
                    for i in range(1, len(verts) - 1):
                        idxs = [verts[0], verts[i], verts[i + 1]]
                        tri = Triangle()

                        for token in idxs:
                            m = face_re.match(token)
                            if not m:
                                continue
                            vi = int(m.group(1)) if m.group(1) else 0
                            ti = int(m.group(2)) if m.group(2) else 0
                            ni = int(m.group(3)) if m.group(3) else 0

                            tri.pos.append(positions[vi] if 0 < vi < len(positions) else (0.0, 0.0, 0.0))
                            tri.uv.append(texcoords[ti] if 0 < ti < len(texcoords) else (0.0, 0.0))
                            tri.norm.append(normals[ni] if 0 < ni < len(normals) else (0.0, 1.0, 0.0))

                        current_submesh.triangles.append(tri)

                # ignore other commands

    # --------------------------------------------------------
    #  DRAW
    # --------------------------------------------------------
    def draw_submesh(self, name: str) -> None:
        sub = self.submeshes.get(name)
        if sub is None:
            return

        mat: Optional[ObjMaterial] = None
        if sub.material_name:
            mat = self.materials.get(sub.material_name)

        # material / texture
        if mat and mat.texture_id:
            glEnable(GL_TEXTURE_2D)
            glBindTexture(GL_TEXTURE_2D, mat.texture_id)
            glColor4f(1.0, 1.0, 1.0, mat.d)
        else:
            glDisable(GL_TEXTURE_2D)
            if mat:
                r, g, b = mat.Kd
                glColor4f(r, g, b, mat.d)
            else:
                glColor4f(1.0, 1.0, 1.0, 1.0)

        glBegin(GL_TRIANGLES)
        for tri in sub.triangles:
            for (pos, uv, norm) in zip(tri.pos, tri.uv, tri.norm):
                glNormal3f(*norm)
                glTexCoord2f(*uv)
                glVertex3f(*pos)
        glEnd()

        if mat and mat.texture_id:
            glBindTexture(GL_TEXTURE_2D, 0)