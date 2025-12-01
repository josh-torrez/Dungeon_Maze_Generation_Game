#version 120

uniform sampler2D u_texture;
uniform vec4 u_tint;
uniform int u_alpha_only;

varying vec2 v_texcoord;
varying vec4 v_color;

void main() {
    vec4 tex_color = texture2D(u_texture, v_texcoord);
    float alpha = tex_color.a * u_tint.a * v_color.a;
    if (alpha <= 0.001) {
        discard;
    }
    if (u_alpha_only == 1) {
        gl_FragColor = vec4(u_tint.rgb, alpha);
    } else {
        vec3 rgb = tex_color.rgb * u_tint.rgb * v_color.rgb;
        gl_FragColor = vec4(rgb, alpha);
    }
}
