# obj_loader.py - Assimp-based FBX and 3D Model Loader
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Callable
import os

from OpenGL.GL import *

try:
    import pyassimp
    from pyassimp import load as assimp_load
    from pyassimp import postprocess
    ASSIMP_AVAILABLE = True
except ImportError:
    ASSIMP_AVAILABLE = False
    print("Warning: pyassimp not installed. Install with: pip install pyassimp")
except Exception as e:
    ASSIMP_AVAILABLE = False
    print(f"Warning: Could not load assimp library: {e}")


# ============================================================
#  ASSIMP-BASED LOADER (FBX and other formats)
# ============================================================

@dataclass
class AssimpMaterial:
    """Material loaded via Assimp"""
    name: str
    diffuse: Tuple[float, float, float, float] = (0.8, 0.8, 0.8, 1.0)
    ambient: Tuple[float, float, float, float] = (0.2, 0.2, 0.2, 1.0)
    specular: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    shininess: float = 0.0
    texture_path: Optional[str] = None
    texture_id: Optional[int] = None


@dataclass
class AssimpMesh:
    """Mesh data loaded via Assimp"""
    name: str
    vertices: List[Tuple[float, float, float]] = field(default_factory=list)
    normals: List[Tuple[float, float, float]] = field(default_factory=list)
    texcoords: List[Tuple[float, float]] = field(default_factory=list)
    indices: List[int] = field(default_factory=list)
    material_index: Optional[int] = None


class AssimpModel:
    """
    Loads 3D models using Assimp library.
    Supports FBX, OBJ, DAE, GLTF, and many other formats.
    """

    def __init__(
        self,
        path: str,
        texture_loader: Optional[Callable[[str], int]] = None,
        post_processing_flags: Optional[int] = None,
    ):
        if not ASSIMP_AVAILABLE:
            raise ImportError("pyassimp is not installed. Install it with: pip install pyassimp")

        self.path = path
        self.texture_loader = texture_loader
        self.meshes: List[AssimpMesh] = []
        self.materials: List[AssimpMaterial] = []
        self.scene = None

        # Default post-processing flags for optimal mesh quality
        if post_processing_flags is None:
            post_processing_flags = (
                postprocess.aiProcess_Triangulate |
                postprocess.aiProcess_GenSmoothNormals |
                postprocess.aiProcess_FlipUVs |
                postprocess.aiProcess_JoinIdenticalVertices |
                postprocess.aiProcess_OptimizeMeshes
            )

        self._load_model(path, post_processing_flags)

    def _load_model(self, path: str, flags: int) -> None:
        """Load the model file using Assimp"""
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Model file not found: {path}")

        try:
            # Load the scene - assimp_load returns a context manager
            with assimp_load(path, processing=flags) as scene:
                self.scene = scene

                # Load materials first
                self._load_materials()

                # Then load meshes
                self._load_meshes()

        except Exception as e:
            raise RuntimeError(f"Failed to load model with Assimp: {e}")

    def _load_materials(self) -> None:
        """Extract materials from the Assimp scene"""
        if not self.scene or not hasattr(self.scene, 'materials'):
            return

        dirname = os.path.dirname(self.path)

        for mat in self.scene.materials:
            material = AssimpMaterial(name=str(mat.properties.get(('name', 0), 'default')))

            # Get diffuse color
            diffuse = mat.properties.get(('diffuse', 0))
            if diffuse is not None:
                if len(diffuse) == 3:
                    material.diffuse = (*diffuse, 1.0)
                elif len(diffuse) == 4:
                    material.diffuse = tuple(diffuse)

            # Get ambient color
            ambient = mat.properties.get(('ambient', 0))
            if ambient is not None:
                if len(ambient) == 3:
                    material.ambient = (*ambient, 1.0)
                elif len(ambient) == 4:
                    material.ambient = tuple(ambient)

            # Get specular color
            specular = mat.properties.get(('specular', 0))
            if specular is not None:
                if len(specular) == 3:
                    material.specular = (*specular, 1.0)
                elif len(specular) == 4:
                    material.specular = tuple(specular)

            # Get shininess
            shininess = mat.properties.get(('shininess', 0))
            if shininess is not None:
                material.shininess = float(shininess)

            # Get texture path
            tex_diffuse = mat.properties.get(('file', 1))  # texture type 1 is diffuse
            if tex_diffuse:
                tex_path = os.path.join(dirname, tex_diffuse)
                material.texture_path = tex_path

                # Load texture if loader is provided
                if self.texture_loader and os.path.isfile(tex_path):
                    material.texture_id = self.texture_loader(tex_path)

            self.materials.append(material)

    def _load_meshes(self) -> None:
        """Extract meshes from the Assimp scene"""
        if not self.scene or not hasattr(self.scene, 'meshes'):
            return

        for ai_mesh in self.scene.meshes:
            mesh = AssimpMesh(name=str(ai_mesh.name) if hasattr(ai_mesh, 'name') else 'mesh')

            # Load vertices
            if hasattr(ai_mesh, 'vertices') and ai_mesh.vertices is not None:
                mesh.vertices = [tuple(v) for v in ai_mesh.vertices]

            # Load normals
            if hasattr(ai_mesh, 'normals') and ai_mesh.normals is not None:
                mesh.normals = [tuple(n) for n in ai_mesh.normals]

            # Load texture coordinates (UV)
            if hasattr(ai_mesh, 'texturecoords') and ai_mesh.texturecoords is not None:
                if len(ai_mesh.texturecoords) > 0 and ai_mesh.texturecoords[0] is not None:
                    # Only use first UV channel, extract first 2 components (u, v)
                    mesh.texcoords = [(uv[0], uv[1]) for uv in ai_mesh.texturecoords[0]]

            # Load faces (indices)
            if hasattr(ai_mesh, 'faces') and ai_mesh.faces is not None:
                for face in ai_mesh.faces:
                    mesh.indices.extend(face)

            # Store material index
            if hasattr(ai_mesh, 'materialindex'):
                mesh.material_index = ai_mesh.materialindex

            self.meshes.append(mesh)

    def draw(self) -> None:
        """Draw all meshes in the model"""
        for mesh in self.meshes:
            self.draw_mesh(mesh)

    def draw_mesh(self, mesh: AssimpMesh) -> None:
        """Draw a single mesh with its material"""
        # Apply material
        material = None
        if mesh.material_index is not None and 0 <= mesh.material_index < len(self.materials):
            material = self.materials[mesh.material_index]

        if material:
            # Apply texture if available
            if material.texture_id:
                glEnable(GL_TEXTURE_2D)
                glBindTexture(GL_TEXTURE_2D, material.texture_id)
                glColor4f(*material.diffuse)
            else:
                glDisable(GL_TEXTURE_2D)
                glColor4f(*material.diffuse)

            # Set material properties for lighting
            glMaterialfv(GL_FRONT_AND_BACK, GL_AMBIENT, material.ambient)
            glMaterialfv(GL_FRONT_AND_BACK, GL_DIFFUSE, material.diffuse)
            glMaterialfv(GL_FRONT_AND_BACK, GL_SPECULAR, material.specular)
            glMaterialf(GL_FRONT_AND_BACK, GL_SHININESS, material.shininess)
        else:
            glDisable(GL_TEXTURE_2D)
            glColor4f(1.0, 1.0, 1.0, 1.0)

        # Draw triangles using indexed rendering
        if mesh.indices:
            glBegin(GL_TRIANGLES)
            for idx in mesh.indices:
                if idx < len(mesh.vertices):
                    # Normal
                    if idx < len(mesh.normals):
                        glNormal3f(*mesh.normals[idx])

                    # Texture coordinate
                    if idx < len(mesh.texcoords):
                        glTexCoord2f(*mesh.texcoords[idx])

                    # Vertex position
                    glVertex3f(*mesh.vertices[idx])
            glEnd()
        else:
            # Draw without indices (if no face data)
            glBegin(GL_TRIANGLES)
            for i in range(0, len(mesh.vertices), 3):
                for j in range(3):
                    idx = i + j
                    if idx < len(mesh.vertices):
                        if idx < len(mesh.normals):
                            glNormal3f(*mesh.normals[idx])
                        if idx < len(mesh.texcoords):
                            glTexCoord2f(*mesh.texcoords[idx])
                        glVertex3f(*mesh.vertices[idx])
            glEnd()

        # Cleanup
        if material and material.texture_id:
            glBindTexture(GL_TEXTURE_2D, 0)

    def __del__(self):
        """Cleanup - scene is already released by context manager"""
        # Scene is automatically released by the context manager in _load_model
        # so we don't need to do anything here
        pass


def load_model(
    path: str,
    texture_loader: Optional[Callable[[str], int]] = None,
) -> AssimpModel:
    """
    Convenience function to load a 3D model using Assimp.

    Args:
        path: Path to the model file (FBX, OBJ, DAE, GLTF, etc.)
        texture_loader: Optional function to load textures, returns texture ID

    Returns:
        AssimpModel instance

    Example:
        model = load_model("assets/character.fbx")
        # In render loop:
        model.draw()
    """
    return AssimpModel(path, texture_loader=texture_loader)
