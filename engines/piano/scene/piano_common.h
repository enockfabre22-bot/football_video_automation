// ============================================================================
//  piano_common.h — Briques partagées par les scènes piano (raylib) :
//  shaders anticrénelés, halo lumineux (bloom), clavier, notes, réglages, étincelles et
//  poussières. Utilisé par piano_scene.cpp (falling + create_scene), premium_scene.cpp et neon_scene.cpp.
// ============================================================================
#pragma once

#include "anim_runtime.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <string>
#include <vector>

// ---------------------------------------------------------------------------
// Shaders
// ---------------------------------------------------------------------------
// Formes arrondies anticrénelées (champ de distance) :
// 0 note lumineuse, 1 touche blanche, 2 touche noire laquée, 5 note en verre (premium),
// 9 note néon pleine, 10 touche jouée colorée, 11 touche 2D plate, 12 touche noire 2D plate,
// 13 note "liquide" (veines lumineuses animées), 14 note plate vive, 15 encre sur papier (pure).
static const char* SHAPE_FS = R"(#version 330
in vec2 fragTexCoord;
in vec4 fragColor;
out vec4 finalColor;
uniform int style;
uniform float radius;
uniform float time;      // style 13 : animation interne de la matière
uniform float scroll;    // style 13 : défilement des notes (pixels de rendu) -> la texture suit la note
uniform float zoom;      // style 13 : pixels de rendu par unité logique
float h21(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float vnoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
float fbm(vec2 p) {
    float v = 0.0, a = 0.5;
    for (int i = 0; i < 4; i++) { v += a * vnoise(p); p *= 2.03; a *= 0.5; }
    return v;
}
float sdRB(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}
void main() {
    vec2 uv = fragTexCoord;
    vec2 size = 1.0 / max(fwidth(uv), vec2(1e-5));
    vec2 p = (uv - 0.5) * size;
    float r = min(radius, 0.5 * min(size.x, size.y));
    float d = sdRB(p, 0.5 * size, r);
    float aa = clamp(0.5 - d, 0.0, 1.0);
    vec3 base = fragColor.rgb;
    vec3 col;
    float extra_a = 1.0;
    if (style == 0) {
        col = base * mix(0.58, 1.10, smoothstep(0.0, 1.0, uv.y));
        float rim = smoothstep(-3.2, -1.0, d);
        col = mix(col, min(base * 1.25 + 0.30, vec3(1.0)), rim * 0.80);
        float hl = smoothstep(0.05, 0.15, uv.x) * (1.0 - smoothstep(0.15, 0.32, uv.x));
        col += hl * 0.12;
    } else if (style == 1) {
        col = base * mix(0.80, 1.0, smoothstep(0.0, 0.22, uv.y));
        col *= mix(1.0, 0.86, smoothstep(0.93, 1.0, uv.y));
        float side = smoothstep(-2.2, -0.4, d);
        col = mix(col, base * 0.62, side * 0.7);
    } else if (style == 2) {
        float bevel = smoothstep(0.80, 0.86, uv.y) * (1.0 - smoothstep(0.93, 0.99, uv.y));
        col = base * (0.85 + 0.9 * bevel);
        float hl = smoothstep(0.12, 0.25, uv.x) * (1.0 - smoothstep(0.25, 0.45, uv.x));
        col += vec3(0.11) * hl * (1.0 - uv.y * 0.7);
        float rim = smoothstep(-2.0, -0.3, d);
        col = mix(col, vec3(0.0), rim * 0.55);
    } else if (style == 5) {
        // note en verre : corps sombre teinté, contour lumineux, fin reflet, extrémité basse plus claire
        float inner = smoothstep(-7.0, -0.8, d);
        vec3 glass = base * mix(0.20, 0.42, uv.y);
        vec3 rimc = min(base * 1.2 + 0.28, vec3(1.0));
        col = mix(glass, rimc, inner * 0.92);
        float core = smoothstep(0.10, 0.16, uv.x) * (1.0 - smoothstep(0.16, 0.25, uv.x));
        col += vec3(0.20) * core * (0.35 + 0.65 * uv.y);
        col = mix(col, rimc, smoothstep(0.80, 1.0, uv.y) * 0.35);
    } else if (style == 9) {
        // note néon pleine : couleur saturée, liseré clair net, léger dégradé, reflet en haut
        float rim = smoothstep(-3.2, -1.1, d);
        col = base * mix(0.90, 1.06, uv.y);
        col = mix(col, min(base * 0.55 + 0.50, vec3(1.0)), rim * 0.9);
        col += vec3(0.10) * (1.0 - smoothstep(0.0, 0.10, uv.y)) * (1.0 - rim);
    } else if (style == 10) {
        // touche jouée : couleur vive qui s'éclaircit vers la ligne de frappe (lumière qui entre)
        col = mix(min(base * 1.1 + 0.25, vec3(1.0)), base * 0.85, smoothstep(0.0, 0.7, uv.y));
        float side = smoothstep(-2.0, -0.4, d);
        col = mix(col, min(base + 0.45, vec3(1.0)), side * 0.6);
    } else if (style == 13) {
        // note "liquide" : veines lumineuses qui ondulent (or / eau en fusion), accrochées à la note
        vec2 P = vec2(gl_FragCoord.x, gl_FragCoord.y + scroll) / max(zoom, 0.01);
        vec2 q = vec2(P.x * 0.05, P.y * 0.016);
        float n = fbm(q + vec2(0.0, time * 0.30));
        float n2 = fbm(q * 1.6 + vec2(5.2, -time * 0.20));
        float v = abs(sin((q.y * 1.2 + n * 3.5 + n2 * 1.8) * 3.14159));
        float ridge = pow(1.0 - v, 2.6);                       // marbrures larges et fluides
        float pool = smoothstep(0.35, 0.95, n2);               // zones plus lumineuses
        col = base * (0.40 + 0.55 * n) + mix(base, vec3(1.0), 0.45) * ridge * 0.75 + base * pool * 0.28;
        float rim = smoothstep(-2.6, -0.7, d);
        col = mix(col, min(base * 1.1 + 0.35, vec3(1.0)), rim * 0.65);
    } else if (style == 11) {
        // touche 2D plate : dégradé très léger, liseré fin (aucun relief)
        col = base * mix(0.92, 1.0, smoothstep(0.0, 0.4, uv.y));
        col = mix(col, base * 0.80, smoothstep(-1.6, -0.3, d) * 0.45);
    } else if (style == 12) {
        // touche noire 2D plate : légèrement plus claire vers le bas
        col = base + vec3(0.07) * smoothstep(0.55, 1.0, uv.y);
        col = mix(col, base * 0.6, smoothstep(-1.4, -0.3, d) * 0.5);
    } else if (style == 14) {
        // note vive et plate (style pure) : à peine plus claire en haut, bord fin éclairci
        col = base * mix(1.0, 0.90, uv.y);
        col = mix(col, min(base * 0.8 + 0.30, vec3(1.0)), smoothstep(-2.6, -1.0, d) * 0.55);
    } else if (style == 15) {
        // encre sur papier : aplat de couleur, contour noir épais, petit reflet
        float hl = smoothstep(0.17, 0.21, uv.x) * (1.0 - smoothstep(0.27, 0.31, uv.x)) * step(9.0, -d);
        col = mix(base, vec3(1.0), hl * 0.35);
        col = mix(col, vec3(0.085, 0.075, 0.105), smoothstep(-5.0, -3.8, d));
    } else {
        col = base;
    }
    finalColor = vec4(col, fragColor.a * aa * extra_a);
}
)";

// Flou gaussien séparable (5 échantillons linéaires = 9 taps) pour le halo lumineux
static const char* BLUR_FS = R"(#version 330
in vec2 fragTexCoord;
in vec4 fragColor;
out vec4 finalColor;
uniform sampler2D texture0;
uniform vec2 dir;
void main() {
    vec3 c = texture(texture0, fragTexCoord).rgb * 0.2270270270;
    c += texture(texture0, fragTexCoord + dir * 1.3846153846).rgb * 0.3162162162;
    c += texture(texture0, fragTexCoord - dir * 1.3846153846).rgb * 0.3162162162;
    c += texture(texture0, fragTexCoord + dir * 3.2307692308).rgb * 0.0702702703;
    c += texture(texture0, fragTexCoord - dir * 3.2307692308).rgb * 0.0702702703;
    finalColor = vec4(c, 1.0);
}
)";

// ---------------------------------------------------------------------------
// Outils
// ---------------------------------------------------------------------------
static inline float clamp01(float v) { return v < 0 ? 0 : (v > 1 ? 1 : v); }
static inline float smooth01(float v) { v = clamp01(v); return v * v * (3 - 2 * v); }

static inline Color mixc(Color a, Color b, float t) {
    t = clamp01(t);
    return Color{(unsigned char)(a.r + (b.r - a.r) * t), (unsigned char)(a.g + (b.g - a.g) * t),
                 (unsigned char)(a.b + (b.b - a.b) * t), (unsigned char)(a.a + (b.a - a.a) * t)};
}
static inline Color scalec(Color c, float k, float alpha = 1.0f) {
    auto ch = [&](unsigned char v) { return (unsigned char)std::min(255.0f, v * k); };
    return Color{ch(c.r), ch(c.g), ch(c.b), (unsigned char)(255 * clamp01(alpha))};
}
static inline Color withA(Color c, float a) { c.a = (unsigned char)(255 * clamp01(a)); return c; }
static inline bool is_black(int p) { int m = p % 12; return m == 1 || m == 3 || m == 6 || m == 8 || m == 10; }

static inline Color parse_color(const std::string& s) {
    int r = 255, g = 255, b = 255;
    sscanf(s.c_str(), "%d,%d,%d", &r, &g, &b);
    return Color{(unsigned char)r, (unsigned char)g, (unsigned char)b, 255};
}

static inline std::string piano_dir() {
    const char* env = getenv("PIANO_DIR");
    return env ? env : "/work/piano";
}

// Réglages clé=valeur (scene.txt)
struct Settings {
    std::map<std::string, std::string> kv;
    void load(const std::string& path) {
        std::ifstream in(path);
        std::string line;
        while (std::getline(in, line)) {
            size_t eq = line.find('=');
            if (eq == std::string::npos) continue;
            std::string v = line.substr(eq + 1);
            while (!v.empty() && (v.back() == '\r' || v.back() == ' ')) v.pop_back();
            kv[line.substr(0, eq)] = v;
        }
    }
    bool has(const char* k) const { return kv.count(k) > 0; }
    std::string str(const char* k, const std::string& d = "") const { auto it = kv.find(k); return it == kv.end() ? d : it->second; }
    float num(const char* k, float d) const { auto it = kv.find(k); return it == kv.end() ? d : std::stof(it->second); }
    int integer(const char* k, int d) const { auto it = kv.find(k); return it == kv.end() ? d : std::stoi(it->second); }
};

// ---------------------------------------------------------------------------
// Notes (temps vidéo)
// ---------------------------------------------------------------------------
struct NoteEv { float t0, t1; int pitch, vel, hand; };

struct NoteTrack {
    std::vector<NoteEv> notes;
    float max_dur = 1;

    void load(const std::string& path, int lo, int hi) {
        FILE* f = fopen(path.c_str(), "r");
        if (!f) { printf("[RUNTIME] notes introuvables : %s\n", path.c_str()); return; }
        NoteEv n;
        while (fscanf(f, "%f %f %d %d %d", &n.t0, &n.t1, &n.pitch, &n.vel, &n.hand) == 5) {
            if (n.pitch < lo || n.pitch > hi) continue;
            n.hand = n.hand ? 1 : 0;
            notes.push_back(n);
            max_dur = std::max(max_dur, n.t1 - n.t0);
        }
        fclose(f);
        std::sort(notes.begin(), notes.end(), [](const NoteEv& a, const NoteEv& b) { return a.t0 < b.t0; });
        // attaque suivante sur la même touche (pour que les notes courtes allongées ne se chevauchent pas)
        next_on.assign(notes.size(), 1e9f);
        float last[128];
        for (int p = 0; p < 128; ++p) last[p] = 1e9f;
        for (size_t i = notes.size(); i-- > 0;) {
            next_on[i] = last[notes[i].pitch];
            last[notes[i].pitch] = notes[i].t0;
        }
    }

    std::vector<float> next_on;

    // hauteur minimale d'une note courte, sans empiéter sur la note suivante de la même touche
    float min_height(size_t i, float want, float pps, float gap) const {
        float room = (next_on[i] - notes[i].t0) * pps - gap;
        return std::max(std::min(want, room), (notes[i].t1 - notes[i].t0) * pps);
    }

    size_t first_visible(float t) const {
        float tmin = t - max_dur - 0.5f;
        auto it = std::lower_bound(notes.begin(), notes.end(), tmin,
                                   [](const NoteEv& a, float v) { return a.t0 < v; });
        return (size_t)(it - notes.begin());
    }

    // touche enfoncée -> main, temps depuis l'attaque, vélocité ; hand = -1 si relâchée
    void key_states(float t, int* hand, float* since, float* vel) const {
        for (int p = 0; p < 128; ++p) { hand[p] = -1; since[p] = 99; vel[p] = 0; }
        for (size_t i = first_visible(t); i < notes.size(); ++i) {
            const NoteEv& n = notes[i];
            if (n.t0 > t) break;
            if (n.t0 <= t && t < n.t1 && t - n.t0 <= since[n.pitch]) {
                hand[n.pitch] = n.hand;
                since[n.pitch] = t - n.t0;
                vel[n.pitch] = n.vel / 127.0f;
            }
        }
    }
};

// ---------------------------------------------------------------------------
// Ressources graphiques + halo lumineux (bloom au quart de résolution)
// ---------------------------------------------------------------------------
struct Gfx {
    Texture2D white{}, glow{}, vgrad{};
    Shader shape{}, blur{};
    int loc_style = -1, loc_radius = -1, loc_dir = -1, loc_time = -1, loc_scroll = -1, loc_zoom = -1;
    RenderTexture2D glowA{}, glowB{};
    int gw = 270, gh = 480;
    std::vector<float> spreads = {1.0f, 2.2f};   // passes de flou du halo ; ajouter 4.5 = bloom multi-échelle
    float W = 1080, H = 1920;

    static Texture2D make_glow_texture(int n) {
        Color* px = (Color*)MemAlloc(n * n * sizeof(Color));
        for (int y = 0; y < n; ++y)
            for (int x = 0; x < n; ++x) {
                float dx = (x + 0.5f) / n * 2 - 1, dy = (y + 0.5f) / n * 2 - 1;
                float a = std::exp(-(dx * dx + dy * dy) * 4.0f);
                if (dx * dx + dy * dy > 1) a = 0;
                px[y * n + x] = Color{255, 255, 255, (unsigned char)(255 * a)};
            }
        Image img = {px, n, n, 1, PIXELFORMAT_UNCOMPRESSED_R8G8B8A8};
        Texture2D t = LoadTextureFromImage(img);
        UnloadImage(img);
        SetTextureFilter(t, TEXTURE_FILTER_BILINEAR);
        return t;
    }

    // dégradé vertical : transparent en haut -> opaque en bas
    static Texture2D make_vgrad_texture(int n) {
        Color* px = (Color*)MemAlloc(n * sizeof(Color));
        for (int y = 0; y < n; ++y) {
            float a = (float)y / (n - 1);
            px[y] = Color{255, 255, 255, (unsigned char)(255 * a * a)};
        }
        Image img = {px, 1, n, 1, PIXELFORMAT_UNCOMPRESSED_R8G8B8A8};
        Texture2D t = LoadTextureFromImage(img);
        UnloadImage(img);
        SetTextureFilter(t, TEXTURE_FILTER_BILINEAR);
        return t;
    }

    // anneau fin (onde de choc), alpha en gaussienne autour du rayon 0.82
    static Texture2D make_ring_texture(int n) {
        Color* px = (Color*)MemAlloc(n * n * sizeof(Color));
        for (int y = 0; y < n; ++y)
            for (int x = 0; x < n; ++x) {
                float dx = (x + 0.5f) / n * 2 - 1, dy = (y + 0.5f) / n * 2 - 1;
                float r = std::sqrt(dx * dx + dy * dy);
                float a = std::exp(-std::pow((r - 0.82f) / 0.09f, 2.0f));
                px[y * n + x] = Color{255, 255, 255, (unsigned char)(255 * a)};
            }
        Image img = {px, n, n, 1, PIXELFORMAT_UNCOMPRESSED_R8G8B8A8};
        Texture2D t = LoadTextureFromImage(img);
        UnloadImage(img);
        SetTextureFilter(t, TEXTURE_FILTER_BILINEAR);
        return t;
    }

    void init(float w, float h) {
        W = w; H = h;
        white = LoadTextureFromImage(GenImageColor(1, 1, WHITE));
        glow = make_glow_texture(128);
        vgrad = make_vgrad_texture(256);
        shape = LoadShaderFromMemory(nullptr, SHAPE_FS);
        loc_style = GetShaderLocation(shape, "style");
        loc_radius = GetShaderLocation(shape, "radius");
        loc_time = GetShaderLocation(shape, "time");
        loc_scroll = GetShaderLocation(shape, "scroll");
        loc_zoom = GetShaderLocation(shape, "zoom");
        blur = LoadShaderFromMemory(nullptr, BLUR_FS);
        loc_dir = GetShaderLocation(blur, "dir");
        gw = std::max(64, (int)(W / 4));
        gh = std::max(64, (int)(H / 4));
        glowA = LoadRenderTexture(gw, gh);
        glowB = LoadRenderTexture(gw, gh);
        SetTextureFilter(glowA.texture, TEXTURE_FILTER_BILINEAR);
        SetTextureFilter(glowB.texture, TEXTURE_FILTER_BILINEAR);
    }

    void unload() {
        UnloadRenderTexture(glowA);
        UnloadRenderTexture(glowB);
        UnloadShader(shape);
        UnloadShader(blur);
        UnloadTexture(white);
        UnloadTexture(glow);
        UnloadTexture(vgrad);
    }

    void tex(const Texture2D& t, Rectangle dst, Color c) const {
        DrawTexturePro(t, Rectangle{0, 0, (float)t.width, (float)t.height}, dst, Vector2{0, 0}, 0, c);
    }
    // dégradé inversé (opaque en haut -> transparent en bas)
    void vgrad_down(Rectangle dst, Color c) const {
        DrawTexturePro(vgrad, Rectangle{0, 0, 1, -(float)vgrad.height}, dst, Vector2{0, 0}, 0, c);
    }
    void rect(Rectangle r, Color c) const {
        DrawTexturePro(white, Rectangle{0, 0, 1, 1}, r, Vector2{0, 0}, 0, c);
    }
    void glow_at(float x, float y, float w, float h, Color c) const {
        tex(glow, Rectangle{x - w / 2, y - h / 2, w, h}, c);
    }
    void begin_shape(int style, float radius) {
        SetShaderValue(shape, loc_style, &style, SHADER_UNIFORM_INT);
        SetShaderValue(shape, loc_radius, &radius, SHADER_UNIFORM_FLOAT);
        BeginShaderMode(shape);
    }
    void end_shape() { EndShaderMode(); }
    // style 13 : temps, défilement (pixels de rendu) et zoom (rendu / logique) — à régler avant begin_shape
    void set_liquid(float t, float scroll_px, float z) {
        SetShaderValue(shape, loc_time, &t, SHADER_UNIFORM_FLOAT);
        SetShaderValue(shape, loc_scroll, &scroll_px, SHADER_UNIFORM_FLOAT);
        SetShaderValue(shape, loc_zoom, &z, SHADER_UNIFORM_FLOAT);
    }

    // --- halo : dessiner les éléments lumineux entre begin_glow() et end_glow()
    void begin_glow() {
        Camera2D cam{};
        cam.zoom = (float)gw / W;
        BeginTextureMode(glowA);
        ClearBackground(BLACK);
        BeginMode2D(cam);
        BeginBlendMode(BLEND_ADDITIVE);
    }
    void end_glow() {
        EndBlendMode();
        EndMode2D();
        EndTextureMode();
        for (float sp : spreads) {
            blur_pass(glowA, glowB, sp / gw, 0);
            blur_pass(glowB, glowA, 0, sp / gh);
        }
    }
    void blur_pass(RenderTexture2D& src, RenderTexture2D& dst, float dx, float dy) {
        float d[2] = {dx, dy};
        SetShaderValue(blur, loc_dir, d, SHADER_UNIFORM_VEC2);
        BeginTextureMode(dst);
        ClearBackground(BLACK);
        BeginShaderMode(blur);
        DrawTextureRec(src.texture, Rectangle{0, 0, (float)gw, -(float)gh}, Vector2{0, 0}, WHITE);
        EndShaderMode();
        EndTextureMode();
    }
    void composite_glow(float strength) const {
        BeginBlendMode(BLEND_ADDITIVE);
        DrawTexturePro(glowA.texture, Rectangle{0, 0, (float)gw, -(float)gh}, Rectangle{0, 0, W, H},
                       Vector2{0, 0}, 0, withA(WHITE, std::min(1.0f, strength)));
        if (strength > 1.0f)
            DrawTexturePro(glowA.texture, Rectangle{0, 0, (float)gw, -(float)gh}, Rectangle{0, 0, W, H},
                           Vector2{0, 0}, 0, withA(WHITE, strength - 1.0f));
        EndBlendMode();
    }
};

// ---------------------------------------------------------------------------
// Clavier réaliste
// ---------------------------------------------------------------------------
struct Keyboard {
    int lo = 48, hi = 84;
    float W = 1080, top = 1370, felt = 12, keyH = 250;
    float whiteW = 40, blackW = 24, blackH = 160;
    float x[128] = {0}, w[128] = {0};

    void layout(float width, float top_y, float key_h, float sc) {
        W = width; top = top_y; keyH = key_h;
        felt = std::max(10.0f, 12 * sc);
        int whites = 0;
        for (int p = lo; p <= hi; ++p) if (!is_black(p)) whites++;
        whiteW = W / std::max(1, whites);
        blackW = whiteW * 0.60f;
        blackH = keyH * 0.63f;
        // décalage réaliste des touches noires dans leurs groupes de 2 et 3
        static const float shift[12] = {0, -0.13f, 0, 0.13f, 0, 0, -0.16f, 0, 0, 0, 0.16f, 0};
        int wi = 0;
        for (int p = lo; p <= hi; ++p) {
            if (!is_black(p)) { x[p] = wi * whiteW; w[p] = whiteW; wi++; }
            else { x[p] = wi * whiteW - blackW / 2 + shift[p % 12] * blackW; w[p] = blackW; }
        }
    }
    float center(int p) const { return x[p] + w[p] / 2; }
    float bottom() const { return top + felt + keyH; }
    float key_len(int p) const { return is_black(p) ? blackH : keyH; }

    // hand[p] >= 0 : touche enfoncée, colorée par la main
    void draw(Gfx& g, const int* hand, const float* since, const Color* col, float sc) const {
        g.rect(Rectangle{0, top, W, bottom() - top + 4}, Color{14, 14, 20, 255});
        g.begin_shape(1, 7.0f * sc);
        for (int p = lo; p <= hi; ++p) {
            if (is_black(p)) continue;
            Color base = Color{244, 244, 248, 255};
            float press = 0;
            if (hand[p] >= 0) { press = 1; base = mixc(base, scalec(col[hand[p]], 1.05f), 0.78f); }
            g.rect(Rectangle{x[p] + 1.0f, top + press * 3 * sc, whiteW - 2.0f, felt + keyH - press * 3 * sc}, base);
        }
        g.end_shape();
        for (int p = lo; p <= hi; ++p)           // ombre portée des touches noires
            if (is_black(p))
                g.tex(g.glow, Rectangle{x[p] - blackW * 0.15f, top + felt + blackH - blackW * 0.5f,
                                        blackW * 1.4f, blackW * 1.2f}, withA(BLACK, 0.45f));
        g.begin_shape(2, 4.0f * sc);
        for (int p = lo; p <= hi; ++p) {
            if (!is_black(p)) continue;
            Color base = Color{22, 22, 28, 255};
            float press = 0;
            if (hand[p] >= 0) { press = 1; base = scalec(col[hand[p]], 0.85f); }
            g.rect(Rectangle{x[p], top + press * 3 * sc, blackW, felt + blackH - press * 2 * sc}, base);
        }
        g.end_shape();
        g.rect(Rectangle{0, top, W, felt}, Color{48, 10, 22, 255});       // feutrine
        g.rect(Rectangle{0, top + felt, W, 5 * sc}, withA(BLACK, 0.35f));

        BeginBlendMode(BLEND_ADDITIVE);
        draw_hit_line(g, hand, col, 1.0f);
        for (int p = lo; p <= hi; ++p) {        // lumière sur les touches enfoncées
            if (hand[p] < 0) continue;
            float a = 0.35f + 0.5f * std::exp(-since[p] / 0.18f);
            g.vgrad_down(Rectangle{x[p], top + felt, w[p], key_len(p) * 0.7f},
                         withA(mixc(col[hand[p]], WHITE, 0.3f), a * 0.6f));
        }
        EndBlendMode();
    }

    void draw_hit_line(Gfx& g, const int* hand, const Color* col, float strength) const {
        g.rect(Rectangle{0, top - 1.5f, W, 3}, withA(WHITE, 0.35f * strength));
        for (int p = lo; p <= hi; ++p) {
            if (hand[p] < 0) continue;
            g.tex(g.glow, Rectangle{x[p] - w[p] * 0.6f, top - 7, w[p] * 2.2f, 14}, withA(col[hand[p]], 0.9f * strength));
        }
    }

    // à appeler entre begin_glow/end_glow
    void draw_glow(Gfx& g, const int* hand, const Color* col) const {
        draw_hit_line(g, hand, col, 1.2f);
        for (int p = lo; p <= hi; ++p)
            if (hand[p] >= 0)
                DrawRectangleRec(Rectangle{x[p], top + felt, w[p], key_len(p) * 0.5f}, withA(col[hand[p]], 0.55f));
    }

    // sol sous le clavier + reflet des touches jouées
    void draw_floor(Gfx& g, float H, const int* hand, const Color* col, float sc) const {
        float kb = bottom();
        if (kb >= H) return;
        g.rect(Rectangle{0, kb, W, H - kb}, Color{6, 6, 10, 255});
        BeginBlendMode(BLEND_ADDITIVE);
        for (int p = lo; p <= hi; ++p) {
            if (hand[p] < 0) continue;
            g.vgrad_down(Rectangle{x[p], kb, w[p], std::min(H - kb, 150 * sc)}, withA(col[hand[p]], 0.22f));
        }
        EndBlendMode();
        g.tex(g.vgrad, Rectangle{0, kb - 30 * sc, W, 30 * sc}, withA(BLACK, 0.5f));
    }
};

// ---------------------------------------------------------------------------
// Particules
// ---------------------------------------------------------------------------
struct Spark { float x, y, vx, vy, life, max_life, size; Color col; };

struct SparkSystem {
    std::vector<Spark> sparks;
    float gravity = 1500;      // négatif = les étincelles « tombent » vers le haut (monde inversé)
    float size_scale = 1.0f;

    void burst(AnimContext& ctx, float x, float y, float spread_x, Color col, int count, float speed,
               float advance, float ang_min = -2.6f, float ang_max = -0.55f) {
        if (sparks.size() > 2400) count = std::min(count, 2);
        for (int i = 0; i < count; ++i) {
            Spark s;
            s.x = x + ctx.randf(-0.5f, 0.5f) * spread_x;
            s.y = y;
            float ang = ctx.randf(ang_min, ang_max);
            float spd = ctx.randf(0.45f, 1.0f) * speed;
            s.vx = std::cos(ang) * spd;
            s.vy = std::sin(ang) * spd;
            s.max_life = s.life = ctx.randf(0.30f, 0.85f);
            s.size = ctx.randf(2.0f, 4.0f) * (std::fabs(gravity) / 1500.0f) * size_scale;
            s.col = col;
            s.x += s.vx * advance;
            s.y += s.vy * advance;
            s.life -= advance;
            sparks.push_back(s);
        }
    }

    void update(float dt, float H) {
        float drag = std::exp(-dt * 2.2f);
        for (auto& s : sparks) {
            s.vx *= drag;
            s.vy = s.vy * drag + gravity * dt;
            s.x += s.vx * dt;
            s.y += s.vy * dt;
            s.life -= dt;
        }
        sparks.erase(std::remove_if(sparks.begin(), sparks.end(),
                                    [&](const Spark& s) { return s.life <= 0 || s.y > H + 50 || s.y < -50; }),
                     sparks.end());
    }

    void draw(const Gfx& g, float strength) const {
        for (const auto& s : sparks) {
            float k = clamp01(s.life / s.max_life);
            Color c = withA(mixc(s.col, WHITE, 0.55f * k), k * strength);
            DrawLineEx(Vector2{s.x, s.y}, Vector2{s.x - s.vx * 0.022f, s.y - s.vy * 0.022f}, s.size * (0.5f + 0.5f * k), c);
            float r = s.size * 3.2f;
            g.tex(g.glow, Rectangle{s.x - r, s.y - r, 2 * r, 2 * r}, withA(c, 0.5f * k * strength));
        }
    }
};

struct Dust { float x, y0, r, speed, phase, alpha; };

struct DustField {
    std::vector<Dust> dust;
    float height = 1000;
    void init(AnimContext& ctx, float W, float h, int n) {
        height = h;
        for (int i = 0; i < n; ++i) {
            Dust d;
            d.x = ctx.randf(0, W);
            d.y0 = ctx.randf(0, h);
            d.r = ctx.randf(3, 13) * W / 1080;
            d.speed = ctx.randf(10, 34);
            d.phase = ctx.randf(0, 6.28f);
            d.alpha = ctx.randf(0.05f, 0.16f);
            dust.push_back(d);
        }
    }
    // poussières lumineuses (bokeh) qui montent doucement — sans état (fonction du temps)
    void draw(const Gfx& g, float t, Color tint) const {
        for (const auto& d : dust) {
            float y = std::fmod(d.y0 - d.speed * t + 10 * height, height);
            float a = d.alpha * (0.6f + 0.4f * std::sin(d.phase + t * 1.3f)) * (0.3f + 0.7f * y / height);
            float r = d.r * 2.2f;
            g.tex(g.glow, Rectangle{d.x - r, y - r, 2 * r, 2 * r}, withA(mixc(WHITE, tint, 0.5f), a));
        }
    }
};

static inline Texture2D load_tex_opt(const std::string& path, bool& ok) {
    ok = false;
    Texture2D t{};
    if (FileExists(path.c_str())) {
        t = LoadTexture(path.c_str());
        ok = t.id != 0;
        if (ok) SetTextureFilter(t, TEXTURE_FILTER_BILINEAR);
    }
    return t;
}

// Fabriques des scènes (une seule par binaire : create_scene() choisit selon scene.txt "style")
Scene* make_falling_scene();
Scene* make_premium_scene();
Scene* make_neon_scene();
Scene* make_liquid_scene();
Scene* make_noteart_scene();
Scene* make_tutorial_scene();
Scene* make_hands_scene();
Scene* make_playlist_scene();
Scene* make_pure_scene();
Scene* make_hands3d_scene();

static const char* NOTE_NAMES[12] = {"C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"};
static const char* NOTE_NAMES_FLAT[12] = {"C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"};

// Police (font.ttf copiée par prepare.py) avec les caractères latins
static inline Font load_font_opt(const std::string& path, int size, bool& ok) {
    ok = false;
    Font f{};
    if (!FileExists(path.c_str())) return f;
    std::vector<int> cps;
    for (int c = 32; c < 256; ++c) cps.push_back(c);
    f = LoadFontEx(path.c_str(), size, cps.data(), (int)cps.size());
    ok = f.texture.id != 0;
    if (ok) SetTextureFilter(f.texture, TEXTURE_FILTER_BILINEAR);
    return f;
}
