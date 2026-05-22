from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable

from OpenGL.GL import (
    GL_COMPILE_STATUS,
    GL_FRAGMENT_SHADER,
    GL_LINK_STATUS,
    GL_VERTEX_SHADER,
    glAttachShader,
    glCompileShader,
    glCreateProgram,
    glCreateShader,
    glDeleteProgram,
    glDeleteShader,
    glDetachShader,
    glGetProgramInfoLog,
    glGetProgramiv,
    glGetShaderInfoLog,
    glGetShaderiv,
    glGetUniformLocation,
    glLinkProgram,
    glShaderSource,
    glUniform1i,
    glUniform4f,
    glUseProgram,
)


@dataclass
class ShaderProgram:
    """Runtime information for a linked shader program."""

    name: str
    program_id: int
    uniform_locations: Dict[str, int] = field(default_factory=dict)

    def use(self) -> None:
        glUseProgram(self.program_id)

    def stop(self) -> None:
        glUseProgram(0)

    def set_uniform_1i(self, name: str, value: int) -> None:
        location = self.uniform_locations.get(name, -1)
        if location != -1:
            glUniform1i(location, value)

    def set_uniform_4f(self, name: str, x: float, y: float, z: float, w: float) -> None:
        location = self.uniform_locations.get(name, -1)
        if location != -1:
            glUniform4f(location, x, y, z, w)

    def delete(self) -> None:
        glDeleteProgram(self.program_id)


def load_shader_program(
    name: str,
    vertex_path: str,
    fragment_path: str,
    uniform_names: Iterable[str] = (),
) -> ShaderProgram:
    """Compile and link a shader program defined by two GLSL files."""

    vertex_source = _read_shader_file(vertex_path)
    fragment_source = _read_shader_file(fragment_path)

    vertex_shader = _compile_shader(GL_VERTEX_SHADER, vertex_source, vertex_path)
    fragment_shader = _compile_shader(GL_FRAGMENT_SHADER, fragment_source, fragment_path)

    program_id = glCreateProgram()
    glAttachShader(program_id, vertex_shader)
    glAttachShader(program_id, fragment_shader)
    glLinkProgram(program_id)

    link_status = glGetProgramiv(program_id, GL_LINK_STATUS)
    if not link_status:
        log = glGetProgramInfoLog(program_id).decode("utf-8", errors="ignore")
        glDeleteProgram(program_id)
        glDeleteShader(vertex_shader)
        glDeleteShader(fragment_shader)
        raise RuntimeError(f"[shader] Failed to link '{name}': {log}")

    glDetachShader(program_id, vertex_shader)
    glDetachShader(program_id, fragment_shader)
    glDeleteShader(vertex_shader)
    glDeleteShader(fragment_shader)

    uniform_locations: Dict[str, int] = {}
    for uniform in uniform_names:
        location = glGetUniformLocation(program_id, uniform)
        uniform_locations[uniform] = location

    return ShaderProgram(name=name, program_id=program_id, uniform_locations=uniform_locations)


def _compile_shader(shader_type: int, source: str, label: str) -> int:
    shader_id = glCreateShader(shader_type)
    glShaderSource(shader_id, source)
    glCompileShader(shader_id)

    status = glGetShaderiv(shader_id, GL_COMPILE_STATUS)
    if not status:
        log = glGetShaderInfoLog(shader_id).decode("utf-8", errors="ignore")
        glDeleteShader(shader_id)
        raise RuntimeError(f"[shader] Failed to compile '{label}': {log}")
    return shader_id


def _read_shader_file(path: str) -> str:
    with open(path, "r", encoding="utf-8") as shader_file:
        return shader_file.read()
