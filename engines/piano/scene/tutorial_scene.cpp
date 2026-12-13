// ============================================================================
//  tutorial_scene.cpp — Style "tutorial" : tutoriels FACILES, notes géantes, peu de touches.
//   - notes « bonbon de verre » très larges avec leur lettre (ou leur numéro) en grand ;
//   - grand clavier 2D plat et fixe ; la pastille d'une touche se remplit juste avant qu'il faille la jouer ;
//   - décor peint par tutorial_themes.py + ambiance animée (neige, lucioles, bulles, étoiles...) ;
//   - sections (sections.txt) : chaque chanson d'un medley ou chaque niveau a son décor, ses couleurs, son titre ;
//   - 16:9 (tutoriel complet, medley) et 9:16 (Shorts : code chiffré, deux mains, niveaux, devine la chanson).
//  Unité u = hauteur / 1080 en paysage, largeur / 1080 en portrait.
// ============================================================================
#include "piano_common.h"

#include <set>
#include <sstream>

// style 0 note, 1 touche blanche, 2 touche noire, 3 aplat arrondi, 4 anneau (épaisseur = param),
// 5 ombre douce (étalement = param)
static const char* TUT_FS = R"(#version 330
in vec2 fragTexCoord;
in vec4 fragColor;
out vec4 finalColor;
uniform int style;
uniform float radius;
uniform float u;         // pixels par unité
uniform float param;     // note : 0 = en attente, 1 = jouée ; touche : 0..1 = lumière ; anneau : épaisseur
uniform vec3 tint;       // touche : couleur de la main qui joue
float sdRB(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}
void main() {
    vec2 uv = fragTexCoord;
    vec2 size = 1.0 / max(fwidth(uv), vec2(1e-5));
    vec2 px = uv * size;
    vec2 p = px - 0.5 * size;
    float r = min(radius, 0.5 * min(size.x, size.y));
    float d = sdRB(p, 0.5 * size, r);
    vec3 base = fragColor.rgb;
    vec3 col = base;
    float a = clamp(0.5 - d, 0.0, 1.0);
    if (style == 0) {
        float fromBottom = size.y - px.y;
        // corps : profond en haut, lumineux vers le bord qui frappe la touche
        float down = exp(-fromBottom / (150.0 * u));
        col = mix(base * 0.80, base * 1.04, down);
        // volume : bords un peu plus denses, ventre clair
        float belly = smoothstep(0.0, 22.0 * u, -d);
        col *= mix(0.74, 1.0, belly);
        // reflet de verre : bande douce en haut à gauche, qui suit l'arrondi
        float di = sdRB(p, 0.5 * size - vec2(8.0 * u), max(r - 8.0 * u, 1.0));
        float gloss = smoothstep(0.0, 1.5 * u, -di) * (1.0 - smoothstep(7.0 * u, 26.0 * u, -di));
        float dirl = clamp(dot(normalize(p / size + vec2(1e-4)), normalize(vec2(-0.8, -0.7))), 0.0, 1.0);
        col += vec3(0.34) * gloss * dirl * dirl;
        // liseré clair net
        float rim = smoothstep(-3.4 * u, -1.6 * u, d);
        col = mix(col, min(base * 0.62 + vec3(0.46), vec3(1.0)), rim * 0.85);
        // note jouée : elle s'illumine de l'intérieur, surtout près du clavier
        float lit = param * (0.16 + 0.42 * exp(-fromBottom / (90.0 * u)));
        col = mix(col, vec3(1.0), lit);
    } else if (style == 1) {
        float y = uv.y;
        vec3 ivory = mix(vec3(0.905, 0.910, 0.930), vec3(0.985, 0.985, 0.990), smoothstep(0.0, 0.55, y));
        ivory *= mix(0.80, 1.0, smoothstep(0.0, 46.0 * u, px.y));        // ombre douce sous la ligne de frappe
        float side = smoothstep(-5.0 * u, 0.0, d);
        ivory *= 1.0 - 0.10 * side;
        vec3 on = mix(mix(tint, vec3(1.0), 0.42), tint, smoothstep(0.0, 0.5, y));
        on = mix(on, tint * 0.86, smoothstep(0.72, 1.0, y) * 0.6);
        on = mix(on, mix(tint, vec3(1.0), 0.55), smoothstep(-4.0 * u, -1.0 * u, d) * 0.6);
        col = mix(ivory, on, param);
    } else if (style == 2) {
        vec3 ink = mix(vec3(0.060, 0.064, 0.085), vec3(0.135, 0.140, 0.175), smoothstep(0.15, 1.0, uv.y));
        float sheen = smoothstep(0.10, 0.22, uv.x) * (1.0 - smoothstep(0.22, 0.50, uv.x));
        ink += vec3(0.045) * sheen;
        ink = mix(ink, vec3(0.26, 0.27, 0.33), smoothstep(-2.6 * u, -0.8 * u, d) * 0.55);
        vec3 on = mix(mix(tint, vec3(1.0), 0.25), tint * 0.9, smoothstep(0.0, 0.6, uv.y));
        col = mix(ink, on, param);
    } else if (style == 5) {
        a = 1.0 - smoothstep(-param, 0.0, d);        // ombre douce : s'efface sur `param` pixels
        a *= a;
    } else if (style == 4) {
        a *= clamp(d + param + 0.5, 0.0, 1.0);
    }
    finalColor = vec4(min(col, vec3(1.0)), fragColor.a * a);
}
)";

struct TutNote { Rectangle r; Color c; int idx; float lit; };
struct Bubble { float x, y, vx, vy, life, max_life, size; Color col; };
struct Flake { float x, y, r, speed, phase, a; };
struct ChordEv { float t0, t1; std::string name; };
struct CodeEv { float t; int line; std::string label; int hand; };
struct Section { float t0, t1; int bg; Color col[2]; std::string title, artist, badge, ambience; };

class TutorialScene : public Scene {
    std::string dir;                  // dossier des données ; <dir>/thumb = mini-scène de la miniature
    Settings cfg;
    float W = 2560, H = 1440, u = 1.333f;
    float duration = 60, lookahead = 3.0f, end_t = 1e9f, reveal_t = -1;
    float hitY = 900, kbBottom = 1430, pps = 300, headH = 108;
    bool is_thumb = false, portrait = false;
    std::string mode, hook, outro;

    Keyboard kb;
    NoteTrack track;
    std::vector<ChordEv> chords;
    std::vector<CodeEv> code;
    std::vector<Section> sections;
    std::vector<float> bars;
    std::map<int, std::string> key_label;       // touche -> lettre ou numéro affiché
    std::vector<Bubble> bubbles;
    std::vector<Flake> flakes;
    size_t next_hit = 0;

    Gfx g;
    Shader fs{};
    int l_style = -1, l_radius = -1, l_u = -1, l_param = -1, l_tint = -1;
    std::vector<Texture2D> bgs;
    bool has_font = false, has_font2 = false;
    Font font{}, font2{};             // Poppins Bold / SemiBold

    struct Keys {                     // état lumineux des touches à un instant donné
        float light[128], since[128], soon[128];
        Color col[128], next[128];
    };

public:
    explicit TutorialScene(const std::string& d) : dir(d) {}

    // ================================================================ initialisation
    static Font load_font(const std::string& path, int size, bool& ok) {
        Font f = load_font_opt(path, size, ok);
        if (ok) {                                    // texte net à toutes les tailles
            GenTextureMipmaps(&f.texture);
            SetTextureFilter(f.texture, TEXTURE_FILTER_TRILINEAR);
        }
        return f;
    }

    void init(AnimContext& ctx) override {
        W = (float)ctx.width;
        H = (float)ctx.height;
        portrait = H > W;
        u = portrait ? W / 1080.0f : H / 1080.0f;
        cfg.load(dir + "/scene.txt");
        is_thumb = cfg.integer("thumb", 0) != 0;
        duration = cfg.num("duration", duration);
        lookahead = cfg.num("lookahead", lookahead);
        end_t = cfg.num("end_t", end_t);
        reveal_t = cfg.num("reveal_t", reveal_t);
        mode = cfg.str("mode", "song");
        hook = cfg.str("hook");
        outro = cfg.str("outro");
        kb.lo = cfg.integer("key_lo", kb.lo);
        kb.hi = cfg.integer("key_hi", kb.hi);
        track.load(dir + "/notes.txt", kb.lo, kb.hi);
        load_lists();

        hitY = H * cfg.num("hit", portrait ? 0.583f : 0.655f);
        headH = is_thumb ? 0 : cfg.num("head", 108) * u;
        kbBottom = portrait ? hitY + cfg.num("key_h", 470) * u : H - 10 * u;
        kb.layout(W, hitY, kbBottom - hitY, u);
        kb.felt = 0;
        kb.blackW = kb.whiteW * 0.58f;
        kb.blackH = kb.keyH * 0.60f;
        for (int p = kb.lo; p <= kb.hi; ++p)         // largeur réduite : on recentre les touches noires
            if (is_black(p)) { kb.x[p] += (kb.w[p] - kb.blackW) / 2; kb.w[p] = kb.blackW; }
        pps = (hitY - headH) / lookahead;

        g.init(W, H);
        g.spreads = {1.0f, 2.4f, 5.0f};
        for (Texture2D* t : {&g.vgrad, &g.glowA.texture, &g.glowB.texture}) SetTextureWrap(*t, TEXTURE_WRAP_CLAMP);
        fs = LoadShaderFromMemory(nullptr, TUT_FS);
        l_style = GetShaderLocation(fs, "style");
        l_radius = GetShaderLocation(fs, "radius");
        l_u = GetShaderLocation(fs, "u");
        l_param = GetShaderLocation(fs, "param");
        l_tint = GetShaderLocation(fs, "tint");
        SetShaderValue(fs, l_u, &u, SHADER_UNIFORM_FLOAT);
        int n_bg = 1;
        for (const auto& s : sections) n_bg = std::max(n_bg, s.bg + 1);
        for (int i = 0; i < n_bg; ++i) {
            bool ok;
            bgs.push_back(load_tex_opt(dir + "/bg_" + std::to_string(i) + ".png", ok));
            SetTextureWrap(bgs.back(), TEXTURE_WRAP_CLAMP);
        }
        font = load_font(dir + "/font.ttf", 160, has_font);
        font2 = load_font(dir + "/font2.ttf", 96, has_font2);
        bubbles.reserve(2000);
        for (int i = 0; i < 130 && !is_thumb; ++i)
            flakes.push_back({ctx.randf(0, 1), ctx.randf(0, 1), std::pow(ctx.randf(0.0f, 1.0f), 2.2f), ctx.randf(0.6f, 1.4f),
                              ctx.randf(0, 6.28f), ctx.randf(0.35f, 1.0f)});
    }

    void load_lists() {
        std::string line;
        std::ifstream in(dir + "/chords.txt");
        ChordEv c;
        while (in >> c.t0 >> c.t1 >> c.name) chords.push_back(c);
        std::ifstream ib(dir + "/bars.txt");
        float t;
        while (ib >> t) bars.push_back(t);
        std::ifstream ic(dir + "/code.txt");
        CodeEv e;
        while (ic >> e.t >> e.line >> e.label >> e.hand) code.push_back(e);
        std::ifstream il(dir + "/labels.txt");
        int p;
        std::string lab;
        while (il >> p >> lab) key_label[p] = lab;
        std::ifstream is(dir + "/sections.txt");     // t0 | t1 | fond | droite | gauche | ambiance | titre | artiste | badge
        while (std::getline(is, line)) {
            std::vector<std::string> f;
            std::stringstream ss(line);
            for (std::string x; std::getline(ss, x, '\t');) f.push_back(x);
            while (f.size() < 9) f.push_back("");
            while (!f[8].empty() && f[8].back() == '\r') f[8].pop_back();
            sections.push_back({std::stof(f[0]), std::stof(f[1]), std::stoi(f[2]), {parse_color(f[3]), parse_color(f[4])},
                                f[6], f[7], f[8], f[5]});
        }
        if (sections.empty()) sections.push_back({0, 1e9f, 0, {{168, 242, 60, 255}, {72, 184, 255, 255}}, "", "", "", "dust"});
    }

    // ================================================================ sections
    int section_at(float t) const {
        int k = 0;
        for (size_t i = 0; i < sections.size(); ++i) if (t >= sections[i].t0 - 1e-3f) k = (int)i;
        return k;
    }
    const Section& now(float t) const { return sections[section_at(t + 0.35f)]; }     // l'en-tête change juste avant la 1re note
    Color note_color(const NoteEv& n) const { return sections[section_at(n.t0 + 0.01f)].col[n.hand]; }

    // ================================================================ état : bulles lumineuses
    void update(AnimContext& ctx, float dt) override {
        float t0 = (float)ctx.time, t1 = t0 + dt;
        const auto& notes = track.notes;
        while (next_hit < notes.size() && notes[next_hit].t0 < t1) {
            const NoteEv& n = notes[next_hit++];
            if (n.t0 < t0 - 0.05f) continue;
            int count = n.hand == 0 ? 16 : 10;
            for (int i = 0; i < count; ++i) {
                Bubble b;
                b.x = kb.center(n.pitch) + ctx.randf(-0.5f, 0.5f) * kb.whiteW;
                b.y = hitY - ctx.randf(0, 8) * u;
                b.vx = ctx.randf(-100, 100) * u;
                b.vy = -ctx.randf(90, 420) * u;
                b.max_life = b.life = ctx.randf(0.5f, 1.25f);
                b.size = ctx.randf(1.6f, 4.6f) * u;
                b.col = mixc(note_color(n), WHITE, ctx.randf(0.15f, 0.75f));
                bubbles.push_back(b);
            }
        }
        if (reveal_t > 0 && t0 < reveal_t && t1 >= reveal_t) {       // « devine la chanson » : gerbe à la révélation
            for (int i = 0; i < 160; ++i) {
                Bubble b;
                b.x = W / 2 + ctx.randf(-0.36f, 0.36f) * W;
                b.y = 290 * u + ctx.randf(-40, 40) * u;
                float an = ctx.randf(0, 6.283f), v = ctx.randf(80, 620) * u;
                b.vx = std::cos(an) * v;
                b.vy = std::sin(an) * v;
                b.max_life = b.life = ctx.randf(0.6f, 1.6f);
                b.size = ctx.randf(2.5f, 7.0f) * u;
                b.col = mixc(sections[0].col[i % 2], WHITE, ctx.randf(0.0f, 0.5f));
                bubbles.push_back(b);
            }
        }
        float drag = std::exp(-dt * 2.4f);
        for (auto& b : bubbles) {
            b.vx *= drag;
            b.vy = b.vy * drag - 14 * u * dt;
            b.x += b.vx * dt;
            b.y += b.vy * dt;
            b.life -= dt;
        }
        bubbles.erase(std::remove_if(bubbles.begin(), bubbles.end(), [](const Bubble& b) { return b.life <= 0; }), bubbles.end());
    }

    // ================================================================ outils de dessin
    void shape(int style, Rectangle r, float radius, Color c, float param = 0, Color tint = WHITE) const {
        float tc[3] = {tint.r / 255.0f, tint.g / 255.0f, tint.b / 255.0f};
        SetShaderValue(fs, l_style, &style, SHADER_UNIFORM_INT);
        SetShaderValue(fs, l_radius, &radius, SHADER_UNIFORM_FLOAT);
        SetShaderValue(fs, l_param, &param, SHADER_UNIFORM_FLOAT);
        SetShaderValue(fs, l_tint, tc, SHADER_UNIFORM_VEC3);
        BeginShaderMode(fs);
        g.rect(r, c);
        EndShaderMode();
    }

    static float text_w(const Font& f, const std::string& s, float size) { return MeasureTextEx(f, s.c_str(), size, 0).x; }

    // texte dont les CAPITALES sont centrées verticalement sur cy ; ax = 0 gauche, 0.5 centre, 1 droite
    static void text(const Font& f, const std::string& s, float x, float cy, float size, Color c, float ax = 0.5f) {
        int gi = GetGlyphIndex(f, 'H');
        float k = size / f.baseSize;
        float cap = (f.glyphs[gi].offsetY + f.glyphs[gi].image.height * 0.5f) * k;
        DrawTextEx(f, s.c_str(), Vector2{x - text_w(f, s, size) * ax, cy - cap}, size, 0, c);
    }
    void text_shadow(const Font& f, const std::string& s, float x, float cy, float size, Color c, float ax = 0.5f) const {
        float w = text_w(f, s, size), a = c.a / 255.0f;
        shape(5, Rectangle{x - w * ax - size * 0.7f, cy - size * 0.95f, w + size * 1.4f, size * 1.9f}, size * 0.9f,
              withA(Color{2, 3, 12, 255}, 0.50f * a), size * 0.9f);
        text(f, s, x, cy, size, c, ax);
    }

    static Color ink(Color c) { return Color{(unsigned char)(c.r * 0.11f), (unsigned char)(c.g * 0.13f), (unsigned char)(c.b * 0.17f), 255}; }

    std::string label_of(int p) const {
        auto it = key_label.find(p);
        return it == key_label.end() ? (key_label.empty() ? NOTE_NAMES[p % 12] : "") : it->second;
    }

    // ================================================================ calculs sans état
    void collect(float t, std::vector<TutNote>& wv, std::vector<TutNote>& bv) const {
        const auto& notes = track.notes;
        for (size_t i = track.first_visible(t); i < notes.size(); ++i) {
            const NoteEv& n = notes[i];
            if (n.t0 > t + lookahead + 0.6f) break;
            float gapY = 7 * u;
            float yb = hitY - (n.t0 - t) * pps;
            float h = track.min_height(i, std::min(kb.whiteW, 96 * u) * 0.86f, pps, gapY) - gapY * 0.5f;
            float yt = yb - h;
            if (yt >= hitY - 1 || yb < -40 * u) continue;
            bool blk = is_black(n.pitch);
            float gap = blk ? 1.5f * u : std::min(6 * u, kb.whiteW * 0.07f);
            float lit = (n.t0 <= t && t < n.t1 + 0.05f) ? 0.55f + 0.45f * std::exp(-(t - n.t0) / 0.18f) : 0.0f;
            (blk ? bv : wv).push_back({{kb.x[n.pitch] + gap, yt, kb.w[n.pitch] - 2 * gap, h}, note_color(n), (int)i, lit});
        }
    }

    // light : pleine à l'attaque puis s'éteint en douceur ; soon : 0 -> 1 pendant la seconde qui précède l'attaque
    void key_state(float t, Keys& k) const {
        for (int p = 0; p < 128; ++p) { k.light[p] = k.soon[p] = 0; k.since[p] = 99; k.col[p] = k.next[p] = WHITE; }
        for (size_t i = track.first_visible(t); i < track.notes.size(); ++i) {
            const NoteEv& n = track.notes[i];
            if (n.t0 > t + 1.0f) break;
            if (n.t0 > t) {
                float v = 1 - (n.t0 - t);
                if (v > k.soon[n.pitch]) { k.soon[n.pitch] = v; k.next[n.pitch] = note_color(n); }
                continue;
            }
            float v = clamp01((t - n.t0) / 0.03f + 0.4f) * (t < n.t1 ? 1.0f : std::exp(-(t - n.t1) / 0.09f));
            if (v > 0.02f && v >= k.light[n.pitch] * 0.5f) { k.light[n.pitch] = v; k.col[n.pitch] = note_color(n); k.since[n.pitch] = t - n.t0; }
        }
    }

    // ================================================================ décor
    void bg_mix(float t, int& a, int& b, float& k) const {
        a = b = sections[section_at(t)].bg;
        k = 0;
        for (size_t i = 1; i < sections.size(); ++i) {
            float v = clamp01((t - sections[i].t0 + 0.55f) / 0.8f);
            if (v > 0 && v < 1) { a = sections[i - 1].bg; b = sections[i].bg; k = smooth01(v); }
        }
    }
    void draw_bg(float t, Rectangle src, float alpha) const {        // src = bande de l'écran à redessiner
        int a, b; float k;
        bg_mix(t, a, b, k);
        float sx = bgs[a].width / W, sy = bgs[a].height / H;
        Rectangle s = {src.x * sx, src.y * sy, src.width * sx, src.height * sy};
        DrawTexturePro(bgs[a], s, src, Vector2{0, 0}, 0, withA(WHITE, alpha));
        if (k > 0 && a != b) DrawTexturePro(bgs[b], s, src, Vector2{0, 0}, 0, withA(WHITE, alpha * k));
    }

    // ambiances sans état (fonctions du temps), derrière les notes
    void draw_ambience(float t) const {
        const std::string& kind = now(t).ambience;
        bool snow = kind == "snow", fire = kind == "fireflies", bub = kind == "bubbles", star = kind == "stars", emb = kind == "embers";
        size_t n = snow ? flakes.size() : star ? 70 : bub ? 46 : fire ? 44 : 50;
        Color c = snow ? Color{222, 233, 255, 255} : fire ? Color{226, 255, 120, 255} : bub ? Color{150, 240, 255, 255}
                : emb ? Color{255, 196, 110, 255} : Color{180, 204, 255, 255};
        for (size_t i = 0; i < n && i < flakes.size(); ++i) {
            const Flake& f = flakes[i];
            float v = snow ? 30 + 34 * f.r : star ? 0 : bub ? -(26 + 46 * f.r) : fire ? -5 * f.speed : emb ? -16 * f.speed : -9 * f.speed;
            float y = f.y * hitY + v * f.speed * u * t;
            y -= std::floor(y / hitY) * hitY;
            float x = f.x * W + std::sin(t * (fire ? 0.35f : 0.5f) * f.speed + f.phase) * (fire ? 60 : 16) * u;
            float r = (snow ? 2.0f + 6.5f * f.r : star ? 1.2f + 3.0f * f.r : bub ? 3.0f + 9.0f * f.r : fire ? 2.4f + 2.6f * f.r : 1.8f + 7.0f * f.r) * u;
            float tw = fire ? std::pow(0.5f + 0.5f * std::sin(t * 1.5f * f.speed + f.phase * 3), 3.0f)
                     : star ? std::pow(0.5f + 0.5f * std::sin(t * 2.2f * f.speed + f.phase * 3), 4.0f) : 0.7f + 0.3f * std::sin(t + f.phase);
            float a = f.a * tw * clamp01((hitY - y) / (60 * u)) * (snow ? 0.55f : star ? 0.9f : fire ? 0.95f : bub ? 0.34f : 0.26f);
            if (bub) {
                shape(4, Rectangle{x - r, y - r, 2 * r, 2 * r}, r, withA(c, a * 1.3f), 1.6f * u);
                g.glow_at(x - r * 0.35f, y - r * 0.35f, r * 0.9f, r * 0.9f, withA(WHITE, a * 1.6f));
                continue;
            }
            g.glow_at(x, y, r * 4.2f, r * 4.2f, withA(c, a));
            if (fire) g.glow_at(x, y, r * 13, r * 13, withA(c, a * 0.22f));
            if (star) {
                g.rect(Rectangle{x - r * 3.4f, y - 0.6f * u, r * 6.8f, 1.2f * u}, withA(WHITE, a * 0.45f));
                g.rect(Rectangle{x - 0.6f * u, y - r * 3.4f, 1.2f * u, r * 6.8f}, withA(WHITE, a * 0.45f));
            }
        }
    }

    void draw_lanes(float t, const Keys& k) const {
        for (int p = kb.lo; p <= kb.hi; ++p)
            if (p % 12 == 0 || p % 12 == 5)          // repères discrets : do et fa (groupes de touches noires)
                g.rect(Rectangle{kb.x[p] - 0.75f * u, headH, 1.5f * u, hitY - headH}, withA(WHITE, p % 12 == 0 ? 0.11f : 0.05f));
        for (float b : bars) {                       // barres de mesure : elles descendent avec les notes
            float y = hitY - (b - t) * pps;
            if (y > headH && y < hitY - 2) g.rect(Rectangle{0, y - 0.75f * u, W, 1.5f * u}, withA(WHITE, 0.06f));
        }
        BeginBlendMode(BLEND_ADDITIVE);              // couloir de lumière au-dessus de la touche jouée
        for (int p = kb.lo; p <= kb.hi; ++p)
            if (k.light[p] > 0.02f)
                g.tex(g.vgrad, Rectangle{kb.x[p], hitY - 430 * u, kb.w[p], 430 * u}, withA(k.col[p], 0.20f * k.light[p]));
        EndBlendMode();
    }

    void draw_notes(const std::vector<TutNote>& v) const {
        float radius = std::min(22 * u, kb.whiteW * 0.26f);
        for (const auto& d : v) {                    // ombre portée douce : la note se détache du fond
            Rectangle s = {d.r.x - 14 * u, d.r.y - 8 * u, d.r.width + 28 * u, d.r.height + 34 * u};
            shape(5, s, radius + 14 * u, withA(Color{1, 2, 10, 255}, 0.62f), 26 * u);
        }
        for (const auto& d : v) shape(0, d.r, std::min(radius, d.r.height * 0.5f), d.c, d.lit);
        if (!has_font) return;
        BeginScissorMode(0, 0, (int)W, (int)hitY);
        for (const auto& d : v) {
            std::string name = label_of(track.notes[d.idx].pitch);
            if (name.empty()) continue;
            float size = std::min(std::min(d.r.width * (name.size() > 1 ? 0.62f : 0.86f), d.r.height * 0.86f), 84 * u);
            float room = std::min(d.r.height, std::min(d.r.width, 100 * u));      // lettre dans le « bout rond » du bas
            float cy = d.r.y + d.r.height - room * 0.5f;
            cy = std::min(cy, std::max(hitY - room * 0.5f, d.r.y + room * 0.5f));
            text(font, name, d.r.x + d.r.width / 2, cy, size, ink(d.c));
        }
        EndScissorMode();
    }

    void draw_keyboard(const Keys& k) const {
        Color frame = {9, 10, 18, 255};
        if (portrait) {                              // ombre du clavier posé sur le décor
            g.vgrad_down(Rectangle{0, kbBottom + 8 * u, W, 60 * u}, withA(BLACK, 0.55f));
            g.rect(Rectangle{0, hitY, W, kbBottom + 8 * u - hitY}, frame);
        } else {
            g.rect(Rectangle{0, hitY, W, H - hitY}, frame);
        }
        BeginScissorMode(0, (int)hitY, (int)W, (int)(H - hitY));      // le haut arrondi des touches reste caché
        for (int p = kb.lo; p <= kb.hi; ++p)
            if (!is_black(p))
                shape(1, Rectangle{kb.x[p] + 1.2f * u, hitY - 12 * u, kb.whiteW - 2.4f * u, kb.keyH + 12 * u}, 10 * u, WHITE, k.light[p], k.col[p]);
        float chip = std::min(kb.whiteW * 0.74f, 96 * u), cy = kbBottom - std::min(kb.whiteW * 0.62f, 82 * u);
        for (int p = kb.lo; p <= kb.hi && has_font; ++p) {
            if (is_black(p)) continue;
            float cx = kb.center(p), a = smooth01(k.soon[p]) * (1 - k.light[p]);
            if (a > 0.01f) {                         // elle se remplit, puis la touche s'allume
                Color c = k.next[p];
                float s = chip * (0.80f + 0.20f * a);
                shape(3, Rectangle{cx - s / 2, cy - s / 2, s, s}, s / 2, withA(c, 0.92f * a));
                float ring = chip * (1.75f - 0.75f * k.soon[p]);
                shape(4, Rectangle{cx - ring / 2, cy - ring / 2, ring, ring}, ring / 2, withA(scalec(c, 0.82f), 0.55f * a), 3.0f * u);
            }
            std::string lab = label_of(p);
            bool numbers = !key_label.empty(), c4 = p == 60 && !numbers && !portrait;
            Color idle = c4 || numbers ? Color{70, 76, 96, 255} : Color{134, 140, 160, 255};
            Color tc = mixc(mixc(idle, ink(k.next[p]), a), ink(k.col[p]), k.light[p]);
            text(font, lab, cx, cy, std::min(kb.whiteW * 0.50f, (numbers ? 72 : 62) * u), tc);
            if (c4) g.rect(Rectangle{cx - 9 * u, cy + kb.whiteW * 0.33f, 18 * u, 3 * u}, tc);      // repère du do central
        }
        for (int p = kb.lo; p <= kb.hi; ++p) {
            if (!is_black(p)) continue;
            g.vgrad_down(Rectangle{kb.x[p] + 2 * u, hitY + kb.blackH - 6 * u, kb.blackW - 4 * u, 18 * u}, withA(Color{20, 24, 40, 255}, 0.35f));
            shape(2, Rectangle{kb.x[p], hitY - 12 * u, kb.blackW, kb.blackH + 12 * u}, 8 * u, WHITE, k.light[p], k.col[p]);
            float a = smooth01(k.soon[p]) * (1 - k.light[p]), s = std::min(kb.blackW * 0.72f, 64 * u);
            float by = hitY + kb.blackH - s * 0.85f;
            if (a > 0.01f) shape(3, Rectangle{kb.center(p) - s / 2, by - s / 2, s, s}, s / 2, withA(k.next[p], a));
            if (!key_label.empty() && has_font)
                text(font, label_of(p), kb.center(p), by, s * 0.8f, mixc(mixc(Color{190, 196, 214, 255}, ink(k.next[p]), a), ink(k.col[p]), k.light[p]));
        }
        EndScissorMode();
        // ligne de frappe
        g.vgrad_down(Rectangle{0, hitY, W, 26 * u}, withA(Color{6, 8, 18, 255}, 0.55f));
        g.rect(Rectangle{0, hitY - 2.5f * u, W, 5 * u}, Color{226, 232, 250, 255});
        for (int p = kb.lo; p <= kb.hi; ++p)
            if (k.light[p] > 0.02f)
                g.rect(Rectangle{kb.x[p], hitY - 2.5f * u, kb.w[p], 5 * u}, withA(mixc(k.col[p], WHITE, 0.5f), k.light[p]));
    }

    void draw_impacts(const Keys& k, float strength) const {
        float kw = std::min(kb.whiteW, 110 * u);
        for (int p = kb.lo; p <= kb.hi; ++p) {
            if (k.since[p] > 3) continue;
            float burst = std::exp(-k.since[p] / 0.16f);
            float a = strength * (0.42f * k.light[p] + 0.58f * burst);
            if (a < 0.01f) continue;
            g.glow_at(kb.center(p), hitY, kw * (2.4f + 1.8f * burst), 62 * u * (1 + 0.8f * burst), withA(mixc(k.col[p], WHITE, 0.35f), a));
            g.glow_at(kb.center(p), hitY, kw * 1.2f, 22 * u, withA(WHITE, a * 0.85f));
        }
    }

    void draw_bubbles(float k, float grow) const {
        for (const auto& b : bubbles) {
            float v = clamp01(b.life / b.max_life), r = b.size * grow * (0.6f + 0.4f * v);
            g.glow_at(b.x, b.y, r * 5.0f, r * 5.0f, withA(b.col, 0.55f * k * v));
            g.glow_at(b.x, b.y, r * 2.2f, r * 2.2f, withA(WHITE, 0.8f * k * v));
        }
    }

    // le haut du décor est redessiné par-dessus les notes, en fondu : elles sortent du ciel sous le titre
    void draw_top_fade(float t) const {
        const int step = 2, n = (int)(90 * u) / step;             // bandes calées sur les pixels (aucun recouvrement)
        float y0 = std::floor(headH - 20 * u);
        draw_bg(t, Rectangle{0, 0, W, y0}, 1);
        for (int i = 0; i < n; ++i)
            draw_bg(t, Rectangle{0, y0 + i * step, W, (float)step}, 1 - smooth01((i + 0.5f) / n));
        g.vgrad_down(Rectangle{0, 0, W, headH * 1.15f}, withA(Color{3, 4, 14, 255}, portrait ? 0.45f : 0.62f));
    }

    // ================================================================ en-têtes
    void pill(float cx, float cy, float h, const std::string& s, Color fill, Color tc, float a, float max_w = 1e9f) const {
        float size = h * 0.56f, w = text_w(font, s, size) + h * 0.95f;
        if (w > max_w) { size *= (max_w - h * 0.95f) / (w - h * 0.95f); w = max_w; }
        shape(5, Rectangle{cx - w / 2 - 16 * u, cy - h / 2 - 8 * u, w + 32 * u, h + 34 * u}, h / 2 + 16 * u, withA(Color{1, 2, 10, 255}, 0.5f * a), 28 * u);
        shape(3, Rectangle{cx - w / 2, cy - h / 2, w, h}, h / 2, withA(fill, a));
        text(font, s, cx, cy, size, withA(tc, a));
    }

    void draw_hands(const Section& s, float cx, float cy, float size, bool centered) const {
        const char* lab[2] = {"RIGHT HAND", "LEFT HAND"};
        float d = size * 0.96f, gap = size * 0.4f, sep = size * 1.9f, x = cx;
        if (centered) x = cx + (text_w(font2, lab[0], size) + text_w(font2, lab[1], size) + 2 * (d + gap) + sep) / 2;
        for (int h = 0; h < 2; ++h) {
            float w = text_w(font2, lab[h], size);
            text_shadow(font2, lab[h], x, cy, size, Color{226, 231, 246, 255}, 1);
            shape(3, Rectangle{x - w - d - gap, cy - d / 2, d, d}, d * 0.3f, s.col[h]);
            x -= w + d + gap + sep;
        }
    }

    void draw_header(float t) const {
        const Section& s = now(t);
        float cy = 54 * u, x = 44 * u, pop = 1 + 0.10f * std::exp(-std::max(0.0f, t - s.t0 + 0.35f) / 0.14f) * (s.t0 > 1 ? 1 : 0);
        float tw = text_w(font, s.title, 44 * u);
        text_shadow(font, s.title, x, cy, 44 * u * pop, WHITE, 0);
        if (!s.artist.empty()) text(font2, s.artist, x + tw * pop + 22 * u, cy + 4 * u, 29 * u, Color{198, 206, 230, 255}, 0);
        draw_hands(s, W - 44 * u, cy, 25 * u, false);

        // au centre : l'argument du morceau pendant quelques secondes, puis l'accord en cours
        float intro = s.badge.empty() ? 0 : clamp01((s.t0 + 5.2f - t) / 0.5f);
        if (intro > 0) pill(W / 2, cy, 60 * u, s.badge, Color{255, 211, 77, 255}, Color{44, 30, 0, 255}, intro);
        if (intro < 1 && t < end_t) {
            for (size_t i = 0; i < chords.size(); ++i) {
                if (t < chords[i].t0 || t >= chords[i].t1) continue;
                float kick = std::exp(-(t - chords[i].t0) / 0.12f), a = 1 - intro;
                bool fresh = i == 0 || chords[i - 1].name != chords[i].name;
                text(font2, "CHORD", W / 2 - 46 * u, cy, 22 * u, withA(Color{190, 199, 226, 255}, a), 1);
                text_shadow(font, chords[i].name, W / 2 - 26 * u, cy, 52 * u * (1 + (fresh ? 0.12f * kick : 0)), withA(WHITE, a), 0);
            }
        }
        // progression (une portion par section)
        for (size_t i = 0; i < sections.size(); ++i) {
            float a = std::max(0.0f, i ? sections[i].t0 : 0.0f), b = std::min(i + 1 < sections.size() ? sections[i + 1].t0 : end_t, end_t);
            float x0 = W * a / end_t, x1 = W * b / end_t - (i + 1 < sections.size() ? 4 * u : 0);
            g.rect(Rectangle{x0, 0, x1 - x0, 6 * u}, withA(WHITE, 0.16f));
            g.rect(Rectangle{x0, 0, (x1 - x0) * clamp01((t - a) / std::max(0.1f, b - a)), 6 * u}, sections[i].col[0]);
        }
    }

    // Shorts : accroche, titre, et la mécanique du format (code chiffré, niveaux, devinette)
    void draw_header_portrait(float t) const {
        const Section& s = now(t);
        float cx = W / 2, y_hook = 170 * u, y_title = 276 * u;
        bool hidden = reveal_t > 0 && t < reveal_t;
        std::string top = hidden || reveal_t < 0 ? hook : "IT WAS...";
        float hs = 74 * u, hw = MeasureTextEx(font, top.c_str(), hs, 0).x;
        text_shadow(font, top, cx, y_hook, hw > W * 0.88f ? hs * W * 0.88f / hw : hs, WHITE);
        float kick = reveal_t > 0 && t >= reveal_t ? 1 + 0.35f * std::exp(-(t - reveal_t) / 0.10f) : 1;
        if (hidden) pill(cx, y_title, 108 * u, "?  ?  ?", Color{255, 211, 77, 255}, Color{44, 30, 0, 255}, 1);
        else pill(cx, y_title, 108 * u * kick, s.title, reveal_t > 0 ? s.col[0] : WHITE, reveal_t > 0 ? ink(s.col[0]) : Color{16, 18, 34, 255}, 1, W - 90 * u);

        if (mode == "guess") {                       // combien de notes t'a-t-il fallu ?
            int n = 0;
            for (const auto& q : track.notes) n += q.hand == 0 && q.t0 <= t;
            if (n > 0 && hidden) {
                float last = 0;
                for (const auto& q : track.notes) if (q.hand == 0 && q.t0 <= t) last = q.t0;
                text_shadow(font, "NOTE " + std::to_string(n), cx, 386 * u, 46 * u * (1 + 0.16f * std::exp(-(t - last) / 0.10f)), s.col[0]);
            }
        }
        if (mode == "levels") {
            int cur = section_at(t + 0.35f), n = (int)sections.size();
            float w = 150 * u, gap = 14 * u, x0 = cx - (n * w + (n - 1) * gap) / 2, y = 448 * u;
            for (int i = 0; i < n; ++i) {
                float f = clamp01((t - sections[i].t0) / std::max(0.1f, (i + 1 < n ? sections[i + 1].t0 : duration) - sections[i].t0));
                shape(3, Rectangle{x0 + i * (w + gap), y, w, 14 * u}, 7 * u, withA(WHITE, 0.25f));
                if (f > 0) shape(3, Rectangle{x0 + i * (w + gap), y, std::max(14 * u, w * f), 14 * u}, 7 * u, sections[i].col[0]);
            }
            float pop = cur ? 1 + 0.30f * std::exp(-std::max(0.0f, t - s.t0 + 0.35f) / 0.12f) : 1;
            text_shadow(font, s.badge, cx, 392 * u, 48 * u * pop, s.col[0]);
        }
        if (!code.empty()) draw_code(t, 400 * u);
        if (mode == "hands" || mode == "levels") draw_hands(s, cx, kbBottom + 64 * u, 31 * u, true);
    }

    // la mélodie comme un code à retenir : la ligne en cours en grand, la suivante en dessous
    void draw_code(float t, float y) const {
        int cur = code.back().line;
        for (const auto& e : code) if (e.t > t - 0.14f) { cur = e.line; break; }
        for (int row = 0; row < 2; ++row) {
            std::vector<const CodeEv*> ev;
            for (const auto& e : code) if (e.line == cur + row) ev.push_back(&e);
            if (ev.empty()) continue;
            float d = row == 0 ? std::min(92 * u, (W - 100 * u) / ev.size() - 8 * u) : std::min(58 * u, (W - 200 * u) / ev.size() - 6 * u);
            float gap = row == 0 ? 8 * u : 5 * u, cy = row == 0 ? y : y + 92 * u;
            float x = W / 2 - (ev.size() * d + (ev.size() - 1) * gap) / 2;
            for (const CodeEv* e : ev) {
                Color c = sections[section_at(e->t + 0.01f)].col[0];
                float hit = t - e->t, done = clamp01(hit / 0.05f + 1), pop = hit >= 0 ? std::exp(-hit / 0.12f) : 0;
                float s = d * (1 + 0.22f * pop);
                Rectangle r = {x + d / 2 - s / 2, cy - s / 2, s, s};
                shape(3, r, s * 0.30f, withA(Color{8, 10, 26, 255}, row == 0 ? 0.66f : 0.42f));
                if (row == 0 && done > 0) shape(3, r, s * 0.30f, withA(c, done));
                text(font, e->label, x + d / 2, cy, s * 0.66f, row == 0 ? mixc(WHITE, ink(c), done) : withA(WHITE, 0.62f));
                x += d + gap;
            }
        }
    }

    void draw_outro(float t) const {
        float a = smooth01((t - end_t) / 0.6f);
        if (a <= 0 || !has_font || outro.empty()) return;
        const Section& s = sections.back();
        g.rect(Rectangle{0, 0, W, hitY - 2.5f * u}, withA(Color{6, 8, 18, 255}, 0.66f * a));
        float cy = hitY * 0.5f, rise = (1 - a) * 26 * u;
        std::string big = cfg.str("outro_title", s.title);
        text(font2, cfg.str("outro_small", "YOU CAN PLAY"), W / 2, cy - 118 * u + rise, 34 * u, withA(Color{206, 213, 236, 255}, a));
        float size = 104 * u, w = text_w(font, big, size);
        if (w > W * 0.86f) size *= W * 0.86f / w;
        text(font, big, W / 2, cy - 30 * u + rise, size, withA(WHITE, a));
        float b = smooth01((t - end_t - 0.5f) / 0.5f);
        if (b > 0) pill(W / 2, cy + 92 * u, 72 * u, outro, s.col[0], ink(s.col[0]), b);
    }

    // ================================================================ halo (bloom)
    void render_offscreen(AnimContext& ctx) override {
        float t = (float)ctx.time;
        Keys k;
        std::vector<TutNote> wv, bv;
        collect(t, wv, bv);
        key_state(t, k);
        g.begin_glow();
        for (auto* v : {&wv, &bv})
            for (const auto& d : *v)
                if (d.r.y + d.r.height > headH) DrawRectangleRounded(d.r, 0.4f, 6, withA(d.c, 0.30f + 0.55f * d.lit));
        draw_impacts(k, 1.0f);
        draw_bubbles(0.8f, 1.3f);
        for (int p = kb.lo; p <= kb.hi; ++p)
            if (k.light[p] > 0.02f) DrawRectangleRec(Rectangle{kb.x[p], hitY, kb.w[p], kb.key_len(p)}, withA(k.col[p], 0.34f * k.light[p]));
        g.end_glow();
    }

    void draw(AnimContext& ctx) override {
        float t = (float)ctx.time;
        Keys k;
        std::vector<TutNote> wv, bv;
        collect(t, wv, bv);
        key_state(t, k);

        ClearBackground(Color{7, 9, 20, 255});
        draw_bg(t, Rectangle{0, 0, W, H}, 1);
        draw_ambience(t);
        draw_lanes(t, k);
        g.composite_glow(0.75f);
        BeginBlendMode(BLEND_ADDITIVE);
        draw_bubbles(1.0f, 1.0f);                    // derrière les notes : une lettre n'est jamais cachée
        EndBlendMode();
        draw_notes(wv);
        draw_notes(bv);
        if (!is_thumb) draw_top_fade(t);
        draw_keyboard(k);
        g.composite_glow(0.22f);
        BeginBlendMode(BLEND_ADDITIVE);
        draw_impacts(k, 0.62f);
        EndBlendMode();
        if (is_thumb || !has_font || !has_font2) return;
        if (portrait) {
            if (reveal_t > 0 && t >= reveal_t) {     // la gerbe part de DERRIÈRE le titre : il reste lisible
                BeginBlendMode(BLEND_ADDITIVE);
                draw_bubbles(0.8f, 1.0f);
                EndBlendMode();
            }
            draw_header_portrait(t);
            return;                                  // Shorts : la fin s'enchaîne avec le début, pas de fondu
        }
        draw_header(t);
        draw_outro(t);
        float remain = duration - t;
        if (remain < 0.5f) DrawRectangleRec(Rectangle{0, 0, W, H}, withA(BLACK, 1 - remain / 0.5f));
    }

    // Miniature : mini-scène (dossier thumb/) avec quelques touches géantes, rendue par le même code
    static void render_thumb(const AnimContext& main_ctx, const std::string& base) {
        if (!FileExists((base + "/thumb/scene.txt").c_str())) return;
        Settings s;
        s.load(base + "/thumb/scene.txt");
        const int fps = 60, shot = (int)(s.num("shot", 1.0f) * fps);
        AnimContext ctx = main_ctx;
        ctx.fps = fps;
        TutorialScene scene(base + "/thumb");
        ctx.frame = 0; ctx.time = 0;
        scene.init(ctx);
        for (int f = 0; f < shot; ++f) {
            ctx.frame = f; ctx.time = (double)f / fps;
            scene.update(ctx, 1.0f / fps);
        }
        ctx.frame = shot; ctx.time = (double)shot / fps;
        RenderTexture2D rt = LoadRenderTexture(ctx.width, ctx.height);
        scene.render_offscreen(ctx);
        BeginTextureMode(rt);
        scene.draw(ctx);
        EndTextureMode();
        Image img = LoadImageFromTexture(rt.texture);
        ImageFlipVertical(&img);
        ImageFormat(&img, PIXELFORMAT_UNCOMPRESSED_R8G8B8);
        ExportImage(img, (base + "/thumb_raw.png").c_str());
        UnloadImage(img);
        UnloadRenderTexture(rt);
        scene.shutdown(ctx);
    }

    void shutdown(AnimContext& ctx) override {
        if (!is_thumb) render_thumb(ctx, dir);
        g.unload();
        UnloadShader(fs);
        for (auto& b : bgs) UnloadTexture(b);
        if (has_font) UnloadFont(font);
        if (has_font2) UnloadFont(font2);
    }
};

Scene* make_tutorial_scene() { return new TutorialScene(piano_dir()); }
