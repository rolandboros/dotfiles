//!PARAM k
//!TYPE DYNAMIC float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.0

//!HOOK MAIN
//!BIND HOOKED
//!DESC test tint
vec4 hook() {
    vec4 c = HOOKED_texOff(0);
    c.rgb = mix(c.rgb, vec3(1.0, 0.0, 0.6), k * 0.5);
    return c;
}
