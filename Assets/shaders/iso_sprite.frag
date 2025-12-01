#version 120

uniform sampler2D u_texture;
uniform vec4 u_tint;

varying vec2 v_texcoord;
varying vec4 v_color;

void main() {
    vec4 tex_color = texture2D(u_texture, v_texcoord);
    vec4 color = tex_color * u_tint * v_color;
    if (color.a <= 0.001) {
        discard;
    }
    gl_FragColor = color;
}
