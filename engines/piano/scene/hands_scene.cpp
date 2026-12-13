// ============================================================================
//  hands_scene.cpp — Style "hands" : deux mains dessinées qui jouent vraiment, sur un clavier illustré.
//   - les mains (position de la paume et des 10 doigts à chaque image) viennent de hands.py : anim.bin ;
//   - chaque main est dessinée par UN shader : os arrondis fondus ensemble (hauteur + normale), contour à l'encre,
//     ongles, plis ; aucune image importée. Manches de la couleur des notes : bleu = gauche, corail = droite ;
//   - caméra calculée par hands_prepare.py (largeur de touche et décalage, par image) : près au début, puis plus large.
//  Unités du clavier : largeurs de touche blanche (x depuis le la grave, y depuis le bord avant des touches).
// ============================================================================
#include "piano_common.h"

static const int BONES = 20;                         // 5 doigts x 3 os, puis 5 os de paume

static const char* HAND_FS = R"(#version 330
in vec2 fragTexCoord;
in vec4 fragColor;
out vec4 finalColor;
uniform vec2 org;            // coin haut-gauche du rectangle (repère de la main droite, en largeurs de touche)
uniform vec2 ext;
uniform vec4 A[20];          // os : x, y, hauteur, rayon (début)
uniform vec4 B[20];          //      idem (fin)
uniform int mode;            // 0 main, 1 ombre
uniform float flip;          // -1 = main gauche (lumière inversée)
uniform vec3 skin, shade, ink, lite;
uniform float blurw;

float smin(float a, float b, float k) { float h = max(k - abs(a - b), 0.0) / k; return min(a, b) - h * h * k * 0.25; }

void main() {
    vec2 p = org + fragTexCoord * vec2(ext.x, -ext.y);
    float px = abs(ext.x) * fwidth(fragTexCoord.x);
    float F[5];
    float Zf[5];
    float palm = 1e3, zp = -9.0;
    vec3 N = vec3(0.0);
    float W = 1e-6;
    for (int i = 0; i < 20; i++) {
        vec2 a = A[i].xy, ba = B[i].xy - a, pa = p - a;
        float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-4), 0.0, 1.0);
        vec2 q = pa - ba * h;
        float d = length(q), r = mix(A[i].w, B[i].w, h), sd = d - r;
        float zc = mix(A[i].z, B[i].z, h);
        float z = d < r ? zc + sqrt(r * r - d * d) : zc - (d - r) * 5.0;
        int f = i / 3;
        if (i < 15) {
            if (i % 3 == 0) { F[f] = sd; Zf[f] = z; }
            else { F[f] = smin(F[f], sd, 0.06); Zf[f] = max(Zf[f], z); }
            if (i == 0) { palm = min(palm, sd); zp = max(zp, z); }
        } else { palm = smin(palm, sd, 0.40); zp = max(zp, z); }
        float w = exp(z * 8.0);
        float k = clamp(d / r, 0.0, 1.0);
        N += w * vec3(d > 1e-4 ? q / d * k : vec2(0.0), sqrt(max(1.0 - k * k, 0.02)));
        W += w;
    }
    float D = palm;
    for (int f = 0; f < 5; f++) D = smin(D, F[f], f == 0 ? 0.34 : 0.16);
    if (mode == 1) {
        float a = 1.0 - smoothstep(-blurw, blurw, D);
        finalColor = vec4(ink * 0.5, a * fragColor.a);
        return;
    }
    float alpha = clamp(0.5 - (D - 0.035) / px, 0.0, 1.0);
    if (alpha <= 0.0) discard;
    vec3 n = normalize(N / W);
    n.x *= flip;
    vec3 L = normalize(vec3(-0.45, 0.62, 0.78));
    float l = dot(n, L);
    // ombrage illustré : deux tons, passage doux
    vec3 col = mix(shade, skin, smoothstep(0.22, 0.62, l));
    col = mix(col, lite, smoothstep(0.86, 1.0, l) * 0.55);
    // creux entre deux doigts voisins
    float first = 9.0, second = 9.0;
    for (int f = 0; f < 5; f++) { if (F[f] < first) { second = first; first = F[f]; } else second = min(second, F[f]); }
    col = mix(col, shade, (1.0 - smoothstep(0.0, 0.34, second)) * smoothstep(-0.02, -0.30, palm + 0.35) * 0.0);

    float lw = max(0.050, 1.5 * px);
    // contour intérieur : bord d'un doigt posé devant un autre ou au-dessus de la paume
    float inner = 0.0;
    for (int f = 0; f < 5; f++) {
        float other = zp;
        for (int g = 0; g < 5; g++) if (g != f) other = max(other, Zf[g]);
        float edge = 1.0 - smoothstep(lw * 0.45, lw * 0.45 + 1.2 * px, abs(F[f] + lw * 0.2));
        float on = smoothstep(0.02, 0.28, Zf[f] - other + 0.10) ;
        inner = max(inner, edge * on);
    }
    col = mix(col, ink, inner * 0.85);

    // plis des phalanges et ongles
    for (int f = 0; f < 5; f++) {
        int tip = f * 3 + 2;
        vec2 t = B[tip].xy, dir = normalize(t - A[tip].xy + vec2(1e-5));
        float r = B[tip].w;
        bool top = Zf[f] >= zp - 0.05;
        for (int g = 0; g < 5; g++) if (g != f && Zf[g] > Zf[f]) top = false;
        if (!top) continue;
        for (int j = (f == 0 ? 2 : 1); j < 3; j++) {
            vec2 c = A[f * 3 + j].xy;
            vec2 dj = normalize(B[f * 3 + j].xy - c + vec2(1e-5));
            vec2 q = p - c;
            float along = dot(q, dj), across = dot(q, vec2(-dj.y, dj.x));
            float bend = along + 0.22 * across * across / A[f * 3 + j].w;
            float m = (1.0 - smoothstep(0.012, 0.012 + 1.4 * px, abs(bend) - 0.004)) * (1.0 - smoothstep(0.35, 0.62, abs(across) / A[f * 3 + j].w));
            col = mix(col, mix(shade, ink, 0.45), m * 0.60);
        }
        vec2 c = t - dir * (f == 0 ? 0.02 : 0.00);
        vec2 q = p - c;
        vec2 e = vec2(dot(q, dir), dot(q, vec2(-dir.y, dir.x)));
        vec2 half_ = vec2(r * 0.74, r * 0.60);
        vec2 u = abs(e) - half_ + vec2(r * 0.42);
        float nd = length(max(u, 0.0)) + min(max(u.x, u.y), 0.0) - r * 0.42;
        float na = clamp(0.5 - nd / px, 0.0, 1.0);
        vec3 nail = mix(vec3(0.98, 0.76, 0.72), vec3(1.0, 0.92, 0.90), smoothstep(-0.1, 0.9, e.x / half_.x));
        nail = mix(nail, vec3(1.0), 0.6 * (1.0 - smoothstep(0.0, 0.10, abs(e.y * flip + half_.y * 0.38))) * smoothstep(-0.7, 0.2, e.x / half_.x));
        col = mix(col, mix(shade, ink, 0.35), clamp(0.5 - (nd - 0.030) / px, 0.0, 1.0) * 0.75);
        col = mix(col, nail, na);
    }
    // contour extérieur à l'encre
    col = mix(col, ink, smoothstep(-lw - 0.8 * px, -lw + 0.8 * px, D - 0.035));
    finalColor = vec4(col, alpha * fragColor.a);
}
)";

// manche : repère le long de l'avant-bras (s = distance depuis le poignet, v = écart à l'axe)
static const char* SLEEVE_FS = R"(#version 330
in vec2 fragTexCoord;
in vec4 fragColor;
out vec4 finalColor;
uniform vec2 ext;            // demi-largeur et longueur du rectangle (largeurs de touche)
uniform vec3 ink;
uniform float flip;
uniform int mode;
void main() {
    float v = (fragTexCoord.x * 2.0 - 1.0) * ext.x, s = fragTexCoord.y * ext.y - 0.5;
    float px = 2.0 * ext.x * fwidth(fragTexCoord.x);
    float cuff = 1.05;
    float hw = 1.22 + 0.085 * s + (s < cuff ? 0.13 * smoothstep(0.0, 0.16, s) * (1.0 - smoothstep(cuff - 0.14, cuff, s)) : 0.0);
    float u = v / hw;
    float curve = 0.20 * (1.0 - u * u);                       // ouverture arrondie de la manche
    float d = max(abs(v) - hw, -(s + curve) * 0.96);
    if (mode == 1) { finalColor = vec4(ink * 0.5, fragColor.a * (1.0 - smoothstep(-0.25, 0.25, d))); return; }
    float a = clamp(0.5 - d / px, 0.0, 1.0);
    if (a <= 0.0) discard;
    vec3 base = fragColor.rgb;
    float nx = clamp(u, -1.0, 1.0) * flip;
    float l = dot(vec3(nx, 0.15, sqrt(max(1.0 - nx * nx, 0.0))), normalize(vec3(-0.5, 0.2, 0.8)));
    vec3 col = mix(base * 0.66, base, smoothstep(0.15, 0.62, l));
    col = mix(col, mix(base, vec3(1.0), 0.38), smoothstep(0.88, 1.0, l) * 0.6);
    float sc = s + curve;
    float lw = max(0.050, 1.5 * px);
    if (sc < cuff) {                                          // bord-côte
        float rib = abs(fract(asin(clamp(u, -1.0, 1.0)) * 3.6) - 0.5) * 2.0;
        col = mix(col, base * 0.60, smoothstep(0.70, 0.95, rib) * 0.55);
    }
    float seam = abs(sc - cuff);
    col = mix(col, ink, 1.0 - smoothstep(lw * 0.5, lw * 0.5 + 1.2 * px, seam));
    for (int i = 0; i < 3; i++) {                             // plis du tissu
        float c = cuff + 0.55 + float(i) * 1.25, side = (i % 2 == 0 ? 1.0 : -1.0) * flip;
        float y = sc - c - 0.35 * u * side;
        float m = (1.0 - smoothstep(0.018, 0.018 + 1.3 * px, abs(y))) * smoothstep(0.05, 0.75, u * side) * (1.0 - smoothstep(0.96, 1.0, abs(u)));
        col = mix(col, base * 0.45, m * 0.75);
    }
    col = mix(col, ink, smoothstep(-lw - 0.8 * px, -lw + 0.8 * px, d));
    finalColor = vec4(col, a * fragColor.a);
}
)";

// 0 note, 1 touche blanche, 2 touche noire, 3 aplat arrondi, 5 ombre douce
static const char* FLAT_FS = R"(#version 330
in vec2 fragTexCoord;
in vec4 fragColor;
out vec4 finalColor;
uniform int style;
uniform float radius;
uniform float line;          // épaisseur du trait (pixels logiques)
uniform float lit;           // 0..1
uniform vec3 ink, tint;
uniform vec2 size;           // taille logique
float sdRB(vec2 p, vec2 b, float r) { vec2 q = abs(p) - b + vec2(r); return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
void main() {
    vec2 q = fragTexCoord * size, p = q - 0.5 * size;
    float px = size.x * fwidth(fragTexCoord.x);
    float r = min(radius, 0.5 * min(size.x, size.y));
    float d = sdRB(p, 0.5 * size, r);
    float a = clamp(0.5 - d / px, 0.0, 1.0);
    vec3 base = fragColor.rgb, col = base;
    float edge = smoothstep(-line - 0.7 * px, -line + 0.7 * px, d);
    if (style == 0) {
        col = mix(base, base * 0.88, smoothstep(0.45, 1.0, fragTexCoord.x));                    // côté ombré
        float hl = sdRB(p - vec2(-size.x * 0.5 + line + size.x * 0.17, 0.0), vec2(size.x * 0.045, size.y * 0.5 - line - size.x * 0.22), size.x * 0.045);
        col = mix(col, vec3(1.0), 0.55 * clamp(0.5 - hl / px, 0.0, 1.0));
        col = mix(col, mix(base, vec3(1.0), 0.65), lit);
        col = mix(col, ink, edge);
    } else if (style == 1) {
        col = mix(base, base * 0.955, smoothstep(0.72, 1.0, fragTexCoord.x));
        col *= mix(0.86, 1.0, smoothstep(0.0, 26.0, q.y));
        col = mix(col, mix(tint, vec3(1.0), 0.28 * (1.0 - fragTexCoord.y)), lit);
        col = mix(col, ink, edge);
    } else if (style == 2) {
        col = base;
        float bevel = sdRB(p + vec2(0.0, size.y * 0.055), vec2(size.x * 0.5 - size.x * 0.17, size.y * 0.5 - size.y * 0.085), size.x * 0.12);
        float in_ = clamp(0.5 - bevel / px, 0.0, 1.0);
        col = mix(col, mix(base, vec3(1.0), 0.13), in_);
        col = mix(col, mix(base, vec3(1.0), 0.34), in_ * (1.0 - smoothstep(0.0, size.x * 0.10, abs(p.x + size.x * 0.20))) * 0.7);
        col = mix(col, mix(tint, tint * 0.72, 1.0 - in_), lit);
        col = mix(col, ink, edge);
    } else if (style == 5) {
        a = 1.0 - smoothstep(-radius, 0.0, d);
        a *= a;
    }
    finalColor = vec4(col, fragColor.a * a);
}
)";

struct HandFrame { float tip[5][3]; float px, py, hop, on, energy; };
struct Frame { float w, x0; HandFrame h[2]; };            // caméra : largeur d'une touche blanche, x du bord gauche
struct Puff { float x, y, vx, vy, life, max_life, size, rot; int kind; Color c; };

class HandsScene : public Scene {
    Settings cfg;
    float W = 1080, H = 1920, u = 1, hitY = 1030, duration = 30, lookahead = 2.4f;
    static constexpr float KH = 6.0f, BLACK_LEN = 0.63f, BLACK_W = 0.60f;
    Color bg0{}, bg1{}, ink{}, col[2]{}, skin{}, shade{}, lite{}, keyc{};
    Gfx g;
    Shader hand{}, sleeve{}, flat{};
    std::map<std::string, int> lh, ls, lf;
    Font font{}, font2{};
    NoteTrack track;
    std::vector<Frame> fr;
    std::vector<float> bars;
    std::vector<Puff> puffs;
    size_t next_hit = 0;
    Frame cur{};
    std::string title, artist;
    bool flats = false, has_font = false;

    static float white_idx(int p) {
        static const int deg[12] = {0, 0, 1, 1, 2, 3, 3, 4, 4, 5, 5, 6};
        int q = is_black(p) ? p - 1 : p;
        return (float)((q / 12 - 1) * 7 + deg[q % 12] - 5);
    }
    static float key_x(int p) {
        static const float sh[12] = {0, -0.10f, 0, 0.10f, 0, 0, -0.13f, 0, 0, 0, 0.13f, 0};
        return white_idx(p) + (is_black(p) ? 1.0f + sh[p % 12] : 0.5f);
    }
    float sx(float kx) const { return (kx - cur.x0) * cur.w; }
    float sy(float ky) const { return hitY + (KH - ky) * cur.w; }

    static void v3(const Shader& s, int loc, Color c) { float v[3] = {c.r / 255.0f, c.g / 255.0f, c.b / 255.0f}; SetShaderValue(s, loc, v, SHADER_UNIFORM_VEC3); }

    void shape(int style, Rectangle r, float radius, Color c, float lit = 0, Color tint = WHITE, float line = 2.5f) {
        float size[2] = {r.width, r.height}, ln = line * u;
        SetShaderValue(flat, lf["style"], &style, SHADER_UNIFORM_INT);
        SetShaderValue(flat, lf["radius"], &radius, SHADER_UNIFORM_FLOAT);
        SetShaderValue(flat, lf["line"], &ln, SHADER_UNIFORM_FLOAT);
        SetShaderValue(flat, lf["lit"], &lit, SHADER_UNIFORM_FLOAT);
        SetShaderValue(flat, lf["size"], size, SHADER_UNIFORM_VEC2);
        v3(flat, lf["ink"], ink);
        v3(flat, lf["tint"], tint);
        BeginShaderMode(flat);
        g.rect(r, c);
        EndShaderMode();
    }
    void text(const Font& f, const std::string& s, float x, float cy, float size, Color c) const {
        int gi = GetGlyphIndex(f, 'H');
        float k = size / f.baseSize, cap = (f.glyphs[gi].offsetY + f.glyphs[gi].image.height * 0.5f) * k;
        float w = MeasureTextEx(f, s.c_str(), size, 0).x;
        DrawTextEx(f, s.c_str(), Vector2{x - w / 2, cy - cap}, size, 0, c);
    }
    std::string name(int p) const {
        static const char* S[12] = {"C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"};
        static const char* F[12] = {"C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"};
        return (flats ? F : S)[p % 12];
    }

public:
    void init(AnimContext& ctx) override {
        std::string dir = piano_dir();
        cfg.load(dir + "/scene.txt");
        W = ctx.width; H = ctx.height;
        u = std::min(W, H) / 1080.0f;
        hitY = H * cfg.num("hit", 0.54f);
        duration = cfg.num("duration", 30);
        lookahead = cfg.num("lookahead", 2.4f);
        flats = cfg.integer("flats", 0) != 0;
        title = cfg.str("title"); artist = cfg.str("artist");
        auto c = [&](const char* k) { return parse_color(cfg.str(k, "255,255,255")); };
        bg0 = c("bg0"); bg1 = c("bg1"); ink = c("ink"); keyc = c("key");
        col[0] = c("right"); col[1] = c("left");
        skin = c("skin"); shade = c("shade"); lite = c("lite");
        g.init(W, H);
        hand = LoadShaderFromMemory(nullptr, HAND_FS);
        sleeve = LoadShaderFromMemory(nullptr, SLEEVE_FS);
        flat = LoadShaderFromMemory(nullptr, FLAT_FS);
        for (const char* n : {"org", "ext", "A", "B", "mode", "flip", "skin", "shade", "ink", "lite", "blurw"}) lh[n] = GetShaderLocation(hand, n);
        for (const char* n : {"ext", "ink", "flip", "mode"}) ls[n] = GetShaderLocation(sleeve, n);
        for (const char* n : {"style", "radius", "line", "lit", "ink", "tint", "size"}) lf[n] = GetShaderLocation(flat, n);
        int cps[224];
        for (int i = 0; i < 224; ++i) cps[i] = 32 + i;
        font = LoadFontEx((dir + "/font.ttf").c_str(), (int)(96 * u), cps, 224);
        font2 = LoadFontEx((dir + "/font2.ttf").c_str(), (int)(60 * u), cps, 224);
        GenTextureMipmaps(&font.texture);
        SetTextureFilter(font.texture, TEXTURE_FILTER_TRILINEAR);
        SetTextureFilter(font2.texture, TEXTURE_FILTER_BILINEAR);
        has_font = font.glyphCount > 0;
        track.load(dir + "/notes.txt", 21, 108);
        std::ifstream in(dir + "/anim.bin", std::ios::binary);
        Frame f;
        while (in.read((char*)&f, sizeof f)) fr.push_back(f);
        std::ifstream b(dir + "/bars.txt");
        float v;
        while (b >> v) bars.push_back(v);
        if (fr.empty()) { printf("[RUNTIME] anim.bin introuvable\n"); fr.push_back(Frame{40, 10, {}}); }
        cur = fr[0];
    }

    void update(AnimContext& ctx, float dt) override {
        float t = (float)ctx.time;
        cur = fr[std::min((size_t)std::lround(t * ctx.fps), fr.size() - 1)];
        while (next_hit < track.notes.size() && track.notes[next_hit].t0 <= t) {       // petits éclats dessinés à la frappe
            const NoteEv& n = track.notes[next_hit++];
            if (t - n.t0 > 0.1f) continue;
            int k = 3;
            for (int i = 0; i < k; ++i) {
                Puff p;
                float an = -1.5708f + (i - (k - 1) / 2.0f) * 0.62f + ctx.randf(-0.15f, 0.15f);
                float v = ctx.randf(260, 420) * u * (0.6f + 0.5f * n.vel / 127.0f);
                p.x = key_x(n.pitch); p.y = 0;
                p.vx = std::cos(an) * v; p.vy = std::sin(an) * v;
                p.max_life = p.life = ctx.randf(0.28f, 0.46f);
                p.size = ctx.randf(5.0f, 9.0f) * u; p.rot = an; p.kind = 0;
                p.c = mixc(col[n.hand], WHITE, ctx.randf(0.0f, 0.35f));
                puffs.push_back(p);
            }
        }
        for (auto& p : puffs) p.life -= dt;
        puffs.erase(std::remove_if(puffs.begin(), puffs.end(), [](const Puff& p) { return p.life <= 0; }), puffs.end());
    }

    // ---------------------------------------------------------------- mains
    struct Bones { Vector4 a[BONES], b[BONES]; float minx, maxx, miny, maxy; Vector2 wrist, elbow; };

    Bones bones(const HandFrame& h, int side) const {         // repère « main droite » (x inversé pour la gauche)
        float s = side ? -1.0f : 1.0f;
        Bones o;
        Vector2 P = {h.px * s, h.py};
        float body = 25.0f * s, ex = body + 5.0f + 0.72f * (P.x - body);
        float phi = std::atan2(P.x - ex, 15.0f);              // avant-bras : vient du coude
        float th = std::max(-0.34f, std::min(0.30f, 0.60f * phi));
        float bob = -0.10f * h.energy;
        float cs = std::cos(th), sn = std::sin(th);
        auto loc = [&](float x, float y) { y += bob; return Vector2{P.x + x * cs + y * sn, P.y - x * sn + y * cs}; };
        float spread = 0;
        for (int f = 1; f < 5; ++f) spread = std::max(spread, std::fabs(h.tip[f][0] * s - P.x));
        float k = 1.0f + 0.05f * clamp01((spread - 2.0f) / 2.5f);
        const Vector2 mcp[5] = {{-1.72f, -2.05f}, {-1.14f, -0.62f}, {-0.36f, -0.42f}, {0.42f, -0.55f}, {1.14f, -0.92f}};
        const float r0[5] = {0.52f, 0.47f, 0.48f, 0.46f, 0.41f}, r1[5] = {0.45f, 0.40f, 0.41f, 0.39f, 0.345f},
                    r2[5] = {0.40f, 0.355f, 0.36f, 0.345f, 0.305f}, r3[5] = {0.335f, 0.295f, 0.30f, 0.285f, 0.25f};
        auto V = [](Vector2 p, float z, float r) { return Vector4{p.x, p.y, z, r}; };
        for (int f = 0; f < 5; ++f) {
            Vector2 B = loc(mcp[f].x * k, mcp[f].y), T = {h.tip[f][0] * s, h.tip[f][1]};
            float zt = 0.30f + h.tip[f][2] * 0.9f;
            T.y -= r3[f] * 0.35f;                             // la pulpe touche, l'ongle est juste derrière
            Vector2 d = {T.x - B.x, T.y - B.y};
            float L = std::sqrt(d.x * d.x + d.y * d.y) + 1e-4f, curl = clamp01((2.9f - L) / 1.4f);
            Vector2 nrm = {-d.y / L, d.x / L};
            float bow = f == 0 ? 0.16f : (f - 2.2f) * -0.05f;
            Vector2 p1 = {B.x + d.x * 0.45f + nrm.x * bow, B.y + d.y * 0.45f + nrm.y * bow};
            Vector2 p2 = {B.x + d.x * 0.76f + nrm.x * bow * 0.7f, B.y + d.y * 0.76f + nrm.y * bow * 0.7f};
            if (f == 0) {                                     // pouce : base charnue sous la paume
                Vector2 c = loc(-0.80f, -3.45f);
                o.a[0] = V(c, 0.55f, 0.86f); o.b[0] = V(B, 0.62f, r0[0]);
                o.a[1] = V(B, 0.62f, r0[0]); Vector2 ip = {B.x + d.x * 0.52f + nrm.x * bow, B.y + d.y * 0.52f + nrm.y * bow};
                o.b[1] = V(ip, 0.60f, r2[0]);
                o.a[2] = V(ip, 0.60f, r2[0]); o.b[2] = V(T, zt, r3[0]);
            } else {
                o.a[f * 3] = V(B, 1.02f, r0[f]);            o.b[f * 3] = V(p1, 1.12f + 0.35f * curl, r1[f]);
                o.a[f * 3 + 1] = V(p1, 1.12f + 0.35f * curl, r1[f]); o.b[f * 3 + 1] = V(p2, 0.78f + 0.2f * curl, r2[f]);
                o.a[f * 3 + 2] = V(p2, 0.78f + 0.2f * curl, r2[f]);  o.b[f * 3 + 2] = V(T, zt, r3[f]);
            }
        }
        Vector2 w = loc(0.02f, -4.35f);
        for (int i = 0; i < 4; ++i) {
            Vector2 a = loc(-0.36f + 0.25f * i, -4.4f), b = loc(mcp[i + 1].x * k, mcp[i + 1].y);
            o.a[15 + i] = V(a, 0.80f, 0.78f); o.b[15 + i] = V(b, 0.92f, 0.56f);
        }
        o.a[19] = V(loc(0.55f, -3.2f), 0.72f, 0.84f); o.b[19] = V(loc(0.72f, -1.7f), 0.84f, 0.70f);
        o.minx = o.miny = 1e9f; o.maxx = o.maxy = -1e9f;
        for (int i = 0; i < BONES; ++i)
            for (const Vector4* q : {&o.a[i], &o.b[i]}) {
                o.minx = std::min(o.minx, q->x - 1.1f); o.maxx = std::max(o.maxx, q->x + 1.1f);
                o.miny = std::min(o.miny, q->y - 1.1f); o.maxy = std::max(o.maxy, q->y + 1.1f);
            }
        o.wrist = w;
        o.elbow = {w.x - std::sin(phi) * 30, w.y - std::cos(phi) * 30};
        return o;
    }

    void draw_hand(int side, bool shadow) {
        const HandFrame& h = cur.h[side];
        if (h.on < 0.5f) return;
        Bones b = bones(h, side);
        float s = side ? -1.0f : 1.0f, w = cur.w;
        float off = shadow ? (0.16f + 0.30f * h.hop) * w : 0;
        // --- manche (repère de l'avant-bras)
        auto draw_sleeve = [&]() {
            Vector2 a = {sx(b.wrist.x * s), sy(b.wrist.y)}, e = {sx(b.elbow.x * s), sy(b.elbow.y)};
            float L = std::min(std::hypot(e.x - a.x, e.y - a.y), H * 1.2f), ang = std::atan2(e.y - a.y, e.x - a.x) * RAD2DEG - 90;
            float half = 3.6f, ext[2] = {half, L / w}, fl = 1.0f;
            int mode = shadow;
            SetShaderValue(sleeve, ls["ext"], ext, SHADER_UNIFORM_VEC2);
            SetShaderValue(sleeve, ls["flip"], &fl, SHADER_UNIFORM_FLOAT);
            SetShaderValue(sleeve, ls["mode"], &mode, SHADER_UNIFORM_INT);
            v3(sleeve, ls["ink"], ink);
            BeginShaderMode(sleeve);
            DrawTexturePro(g.white, Rectangle{0, 0, 1, 1}, Rectangle{a.x + off * 0.6f, a.y + off, 2 * half * w, L}, Vector2{half * w, 0}, ang,
                           shadow ? withA(WHITE, 0.16f) : mixc(col[side], ink, 0.06f));
            EndShaderMode();
        };
        if (shadow) draw_sleeve();
        // --- main
        float ext[2] = {b.maxx - b.minx, b.maxy - b.miny}, org[2] = {b.minx, b.maxy};
        if (side) { org[0] = b.maxx; ext[0] = -ext[0]; }      // miroir : x local décroît vers la droite de l'écran
        float fl = s, blurw = 0.16f + 0.30f * h.hop;
        int mode = shadow;
        SetShaderValue(hand, lh["org"], org, SHADER_UNIFORM_VEC2);
        SetShaderValue(hand, lh["ext"], ext, SHADER_UNIFORM_VEC2);
        SetShaderValue(hand, lh["flip"], &fl, SHADER_UNIFORM_FLOAT);
        SetShaderValue(hand, lh["mode"], &mode, SHADER_UNIFORM_INT);
        SetShaderValue(hand, lh["blurw"], &blurw, SHADER_UNIFORM_FLOAT);
        SetShaderValueV(hand, lh["A"], b.a, SHADER_UNIFORM_VEC4, BONES);
        SetShaderValueV(hand, lh["B"], b.b, SHADER_UNIFORM_VEC4, BONES);
        v3(hand, lh["skin"], skin); v3(hand, lh["shade"], shade); v3(hand, lh["lite"], lite); v3(hand, lh["ink"], shadow ? ink : mixc(ink, Color{96, 40, 34, 255}, 0.55f));
        float X0 = side ? -b.maxx : b.minx;
        Rectangle r = {sx(X0) + off * 0.6f, sy(b.maxy) + off, (b.maxx - b.minx) * w, (b.maxy - b.miny) * w};
        BeginShaderMode(hand);
        g.rect(r, shadow ? withA(WHITE, 0.26f) : WHITE);
        EndShaderMode();
        if (!shadow) draw_sleeve();
    }

    // ---------------------------------------------------------------- image
    void draw(AnimContext& ctx) override {
        float t = (float)ctx.time, w = cur.w, pps = hitY / lookahead;
        DrawRectangleGradientV(0, 0, (int)W, (int)H, bg0, bg1);
        int lo = 21, hi = 108;
        // décor : lueur douce et poussières qui dérivent lentement (derrière tout le reste)
        Color air = mixc(bg1, WHITE, bg0.r + bg0.g + bg0.b < 300 ? 0.22f : 0.75f);
        g.glow_at(W * 0.5f, hitY - 240 * u, W * 1.9f, H * 0.95f, withA(air, 0.55f));
        for (int i = 0; i < 46; ++i) {
            float a = std::fmod(i * 0.61803f, 1.0f), b = std::fmod(i * 0.75488f + 0.2f, 1.0f), c = std::fmod(i * 0.56984f + 0.5f, 1.0f);
            float y = std::fmod(b * H + H - t * (8 + 14 * c) * u, H), x = a * W + std::sin(t * (0.2f + 0.3f * c) + i) * 18 * u;
            float r = (2.0f + 4.0f * c) * u;
            DrawCircleV(Vector2{x, y}, r, withA(air, (0.35f + 0.35f * std::sin(t * 0.8f + i * 1.7f)) * 0.8f));
        }
        // repères : une ligne discrète à chaque do, une barre à chaque mesure
        for (int p = 24; p <= 108; p += 12) {
            float x = sx(white_idx(p));
            if (x > -4 && x < W + 4) g.rect(Rectangle{x - 1 * u, 0, 2 * u, hitY}, withA(ink, 0.08f));
        }
        for (float b : bars) {
            float y = hitY - (b - t) * pps;
            if (y > -4 && y < hitY) g.rect(Rectangle{0, y - 1 * u, W, 2 * u}, withA(ink, 0.07f));
        }
        // notes
        BeginScissorMode(0, 0, (int)W, (int)hitY);
        for (int pass = 0; pass < 2; ++pass)
            for (size_t i = track.first_visible(t); i < track.notes.size(); ++i) {
                const NoteEv& n = track.notes[i];
                if (n.t0 > t + lookahead + 0.3f) break;
                bool bl = is_black(n.pitch);
                if (bl != (pass == 1) || n.t1 < t) continue;
                float nw = w * (bl ? 0.80f : 0.92f), gap = 5 * u;
                float hgt = std::max(track.min_height(i, nw * 0.9f, pps, gap), 10 * u) - gap;
                float y1 = hitY - (n.t0 - t) * pps, y0 = y1 - hgt;
                if (y1 < 0) continue;
                Rectangle r = {sx(key_x(n.pitch)) - nw / 2, y0, nw, hgt};
                Color c = bl ? mixc(col[n.hand], ink, 0.22f) : col[n.hand];
                float lit = n.t0 <= t ? 0.35f + 0.45f * std::exp(-(t - n.t0) / 0.10f) : 0;
                float rad = std::min(nw * 0.26f, hgt * 0.45f);
                shape(3, Rectangle{r.x + 5 * u, r.y + 6 * u, r.width, r.height}, rad, withA(ink, 0.16f));
                shape(0, r, rad, c, lit, WHITE, std::max(2.2f, std::min(3.4f, w / u * 0.06f)));
                float fs = std::min(nw * (name(n.pitch).size() > 1 ? 0.66f : 0.80f), hgt * 0.72f);
                bool tiny = fs < 20 * u;                      // clavier très large : lettre plus grande que la note, cernée d'encre
                if (tiny) fs = 20 * u;
                if (has_font && hgt > fs * 0.8f && n.t0 > t - 0.02f) {
                    float lx = r.x + nw / 2, ly = y1 - std::min(hgt / 2, std::max(nw * 0.50f, fs * 0.62f));
                    if (tiny)
                        for (int k = 0; k < 8; ++k) text(font, name(n.pitch), lx + std::cos(k * 0.785f) * 2.2f * u, ly + std::sin(k * 0.785f) * 2.2f * u, fs, mixc(c, ink, 0.55f));
                    text(font, name(n.pitch), lx, ly, fs, WHITE);
                }
            }
        EndScissorMode();
        for (const auto& p : puffs) {                         // éclats : petits traits qui s'ouvrent
            float k = 1 - p.life / p.max_life, e = 1 - (1 - k) * (1 - k), L = p.max_life * 0.55f;
            float x = sx(p.x) + p.vx * e * L, y = hitY - 6 * u + p.vy * e * L, len = p.size * 3.2f * (1 - k);
            DrawLineEx(Vector2{x, y}, Vector2{x + std::cos(p.rot) * len, y + std::sin(p.rot) * len}, p.size * 0.75f * (1 - 0.5f * k), withA(mixc(p.c, ink, 0.12f), 1 - k * k));
        }
        draw_keyboard(t, lo, hi);
        float kb = sy(0);
        // ombres puis mains (la plus haute devant)
        BeginScissorMode(0, (int)(hitY - 0.4f * w), (int)W, (int)(H - hitY + 0.4f * w) + 1);
        draw_hand(1, true); draw_hand(0, true);
        EndScissorMode();
        draw_hand(1, false); draw_hand(0, false);
        (void)kb;
        draw_title(t);
        float remain = duration - t;
        if (remain < 0.35f) g.rect(Rectangle{0, 0, W, H}, withA(bg1, 1 - remain / 0.35f));
    }

    void draw_keyboard(float t, int lo, int hi) {
        int hnd[128];
        float since[128], vel[128], w = cur.w, kh = KH * w;
        track.key_states(t, hnd, since, vel);
        shape(5, Rectangle{-60 * u, hitY + kh - 40 * u, W + 120 * u, 90 * u}, 46 * u, withA(ink, 0.22f));
        g.rect(Rectangle{0, hitY, W, kh + 10 * u}, ink);
        float line = std::max(1.6f, std::min(3.2f, w / u * 0.05f));
        for (int p = lo; p <= hi; ++p) {
            if (is_black(p)) continue;
            float x = sx(white_idx(p));
            if (x > W || x + w < 0) continue;
            bool on = hnd[p] >= 0;
            float dy = on ? 0.07f * w * clamp01(since[p] / 0.03f) : 0;
            float lit = on ? 0.72f + 0.20f * std::exp(-since[p] / 0.15f) : 0;
            shape(1, Rectangle{x - line * u * 0.5f, hitY - 14 * u, w + line * u, kh + 14 * u - 0.12f * w + dy + (on ? 0.04f * w : 0)}, 0.16f * w, keyc, lit, on ? col[hnd[p]] : WHITE, line);
            if (has_font && p % 12 == 0)
                text(font2, "C" + std::to_string(p / 12 - 1), x + w / 2, hitY + kh - 0.48f * w + dy, std::min(0.42f * w, 26 * u), withA(on ? WHITE : ink, on ? 0.9f : 0.40f));
        }
        for (int p = lo; p <= hi; ++p) {
            if (!is_black(p)) continue;
            float bw = BLACK_W * w, x = sx(key_x(p)) - bw / 2;
            if (x > W || x + bw < 0) continue;
            bool on = hnd[p] >= 0;
            float press = on ? clamp01(since[p] / 0.03f) : 0, len = kh * BLACK_LEN;
            shape(3, Rectangle{x + 0.10f * w * (1 - press * 0.6f), hitY, bw, len + 0.12f * w * (1 - press * 0.7f)}, 0.12f * w, withA(ink, 0.22f));
            shape(2, Rectangle{x, hitY - 14 * u, bw, len + 14 * u - 0.05f * w * press}, 0.12f * w, mixc(ink, BLACK, 0.25f), on ? 0.82f + 0.18f * std::exp(-since[p] / 0.15f) : 0,
                  on ? col[hnd[p]] : WHITE, line);
        }
        // feutre : bande colorée au ras de la ligne de frappe
        g.rect(Rectangle{0, hitY - 7 * u, W, 11 * u}, ink);
        g.rect(Rectangle{0, hitY - 4 * u, W, 5 * u}, mixc(ink, WHITE, 0.30f));
    }

    void draw_title(float t) {
        if (!has_font || title.empty()) return;
        float hold = cfg.num("title_hold", 4.5f), a = 1 - smooth01((t - hold) / 0.5f);
        if (a <= 0) return;
        float cy = H * 0.135f - 30 * u * (1 - a), size = 74 * u, mw = W * 0.80f;
        float tw = MeasureTextEx(font, title.c_str(), size, 0).x;
        if (tw > mw) { size *= mw / tw; tw = mw; }
        float bw = tw + 110 * u, bh = 196 * u;
        shape(3, Rectangle{W / 2 - bw / 2 + 8 * u, cy - bh / 2 + 10 * u, bw, bh}, 46 * u, withA(ink, 0.22f * a));
        shape(0, Rectangle{W / 2 - bw / 2, cy - bh / 2, bw, bh}, 46 * u, withA(WHITE, a), 1, WHITE, 4.5f);
        text(font, title, W / 2, cy - 30 * u, size, withA(ink, a));
        text(font2, artist, W / 2, cy + 46 * u, 40 * u, withA(mixc(ink, WHITE, 0.25f), a));
    }
};

Scene* make_hands_scene() { return new HandsScene(); }
