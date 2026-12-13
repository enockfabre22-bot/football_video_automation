// ============================================================================
//  pure_scene.cpp — Style "pure" : tutoriel « notes qui tombent », sans mains, sans décor (pure_prepare.py).
//   - fond uni : noir (mono = une seule couleur vive, duo = deux, liquid = matière lumineuse) ou papier (encre) ;
//   - caméra en plans FIXES (shots.txt) : gros plan sur la mélodie, un cran plus large quand la 2e main arrive ;
//   - tout suit le zoom, comme une vraie caméra : touches, hauteur du clavier, vitesse de chute ;
//   - nom écrit en gros sur chaque note, volutes de fumée colorée à l'impact.
// ============================================================================
#include "piano_common.h"

// espace anonyme obligatoire : liquid_scene.cpp a aussi une structure Wisp, d'une autre taille (sinon mémoire corrompue sous Linux)
namespace {
struct Shot { float t, x0, keys; };
struct VNote { Rectangle r; Color c; int idx; bool active, black; };
struct Wisp { float x, y, vx, vy, life, max_life, size; Color col; };
}

class PureScene : public Scene {
    Settings cfg;
    float W = 1080, H = 1920, sc = 1, duration = 90, both = 0, speed = 430, scroll = 0;
    bool paper = false, liquid = false, zoom_in = true, flats = false, has_font = false, ok_names = false;
    Color right{}, left{}, bg{}, ink{};
    std::vector<Shot> shots;
    std::vector<float> bars;
    std::vector<Wisp> wisps;
    NoteTrack track;
    size_t next_hit = 0;
    Gfx g;
    Font font{};
    RenderTexture2D smoke_rt{};
    Texture2D names{}, lab[4]{};
    bool ok_lab[4]{};
    float x0 = 0, ww = 60, keyH = 280, hitY = 1280, kbB = 1565, pps = 430;      // caméra courante

    static float white_idx(int p) {
        static const int deg[12] = {0, 0, 1, 1, 2, 3, 3, 4, 4, 5, 5, 6};
        int q = is_black(p) ? p - 1 : p;
        return (float)((q / 12 - 1) * 7 + deg[q % 12] - 5);
    }
    float kw(int p) const { return is_black(p) ? ww * 0.62f : ww; }
    float kx(int p) const {
        static const float sh[12] = {0, -0.08f, 0, 0.08f, 0, 0, -0.10f, 0, 0, 0, 0.10f, 0};
        return (white_idx(p) - x0 + (is_black(p) ? 1.0f + sh[p % 12] - 0.31f : 0)) * ww;
    }
    float kc(int p) const { return kx(p) + kw(p) / 2; }
    float klen(int p) const { return is_black(p) ? keyH * 0.62f : keyH; }
    Color color(const NoteEv& n) const { return n.hand ? left : right; }

    void set_camera(float t) {
        if (shots.empty()) return;
        size_t k = 0;
        for (size_t i = 1; i < shots.size(); ++i) if (t >= shots[i].t - 0.75f) k = i;
        Shot s = shots[k];
        if (k > 0) {
            const Shot& a = shots[k - 1];
            float e = smooth01((t - (s.t - 0.75f)) / 1.0f);
            s.keys = a.keys * std::pow(s.keys / a.keys, e);
            float ca = a.x0 + a.keys / 2, cb = shots[k].x0 + shots[k].keys / 2;
            s.x0 = ca + (cb - ca) * e - s.keys / 2;
        }
        if (zoom_in && t < 1.3f) {                                  // ouverture : la caméra fonce sur le clavier
            float q = 1 - clamp01(t / 1.3f), e = q * q * q, keys = std::min(50.0f, s.keys * (1 + 0.95f * e));
            s.x0 = std::min(52 - keys, std::max(0.0f, s.x0 + s.keys / 2 - keys / 2));
            s.keys = keys;
        }
        x0 = s.x0;
        ww = W / s.keys;
        keyH = std::min(310 * sc, std::max(140 * sc, ww * 4.5f));
        hitY = kbB - keyH;
        pps = speed * sc * std::pow(ww / (64 * sc), 0.55f);
    }

    // champ de vitesse tourbillonnant (rotationnel d'un bruit lisse) : les particules dessinent des volutes
    static float hash(int x, int y) { unsigned h = (unsigned)x * 374761393u + (unsigned)y * 668265263u; h = (h ^ (h >> 13)) * 1274126177u; return (float)((h ^ (h >> 16)) & 0xffff) / 65535.0f; }
    static float noise(float x, float y) {
        int ix = (int)std::floor(x), iy = (int)std::floor(y);
        float fx = x - ix, fy = y - iy;
        fx = fx * fx * fx * (fx * (fx * 6 - 15) + 10); fy = fy * fy * fy * (fy * (fy * 6 - 15) + 10);
        float a = hash(ix, iy), b = hash(ix + 1, iy), c = hash(ix, iy + 1), d = hash(ix + 1, iy + 1);
        return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy;
    }
    static float field(float x, float y, float t) { return noise(x, y + t * 0.5f) + 0.5f * noise(x * 2.1f + 7, y * 2.1f + t * 0.8f); }

public:
    void init(AnimContext& ctx) override {
        std::string dir = piano_dir();
        W = (float)ctx.width; H = (float)ctx.height; sc = W / 1080.0f;
        cfg.load(dir + "/scene.txt");
        duration = cfg.num("duration", 90);
        both = cfg.num("both", 0);
        speed = cfg.num("speed", 430);
        paper = cfg.str("look") == "paper";
        liquid = cfg.str("look") == "liquid";
        zoom_in = cfg.integer("zoom_in", 1);
        flats = cfg.integer("flats", 0);
        right = parse_color(cfg.str("right")); left = parse_color(cfg.str("left"));
        bg = paper ? Color{246, 241, 230, 255} : Color{0, 0, 0, 255};
        ink = Color{22, 19, 27, 255};
        kbB = H * 0.815f;
        track.load(dir + "/notes.txt", 21, 108);
        std::ifstream fs(dir + "/shots.txt"), fb(dir + "/bars.txt");
        Shot s;
        while (fs >> s.t >> s.x0 >> s.keys) shots.push_back(s);
        float b;
        while (fb >> b) bars.push_back(b);
        g.init(W, H);
        g.spreads = {1.0f, 2.2f, 4.5f};
        smoke_rt = LoadRenderTexture((int)(W / 3), (int)(H / 3));
        SetTextureFilter(smoke_rt.texture, TEXTURE_FILTER_BILINEAR);
        font = load_font_opt(dir + "/font.ttf", 48, has_font);
        names = load_tex_opt(dir + "/names.png", ok_names);
        if (ok_names) { GenTextureMipmaps(&names); SetTextureFilter(names, TEXTURE_FILTER_TRILINEAR); }
        const char* files[4] = {"/label_title.png", "/label_a.png", "/label_b.png", "/label_c.png"};
        for (int i = 0; i < 4; ++i) lab[i] = load_tex_opt(dir + files[i], ok_lab[i]);
        set_camera(0);
    }

    void smoke(AnimContext& ctx, const NoteEv& n, int count, float vmin, float vmax) {
        for (int i = 0; i < count && wisps.size() < 6500; ++i) {
            Wisp m;
            m.x = kc(n.pitch) + ctx.randf(-0.5f, 0.5f) * kw(n.pitch) * 0.9f;
            m.y = hitY - ctx.randf(0, 8) * sc;
            m.vx = ctx.randf(-60, 60) * sc;
            m.vy = -ctx.randf(vmin, vmax) * sc;
            m.life = m.max_life = ctx.randf(0.5f, 2.6f);
            m.size = ctx.randf(1.2f, 2.5f) * sc;
            m.col = paper ? mixc(color(n), ink, ctx.randf(0, 1) < 0.4f ? 1.0f : 0.1f) : mixc(color(n), WHITE, ctx.randf(0, 0.35f));
            if (paper) { m.size *= 2.0f; m.life = m.max_life = ctx.randf(0.25f, 0.7f); m.vx *= 4.0f; m.vy *= 1.2f; }
            wisps.push_back(m);
        }
    }

    void update(AnimContext& ctx, float dt) override {
        float t1 = (float)ctx.time + dt;
        set_camera(t1);
        scroll += pps * dt;
        int chord = 0;                                                    // un accord dense ne doit pas noyer les notes suivantes
        for (size_t i = next_hit; i < track.notes.size() && track.notes[i].t0 < t1; ++i) ++chord;
        while (next_hit < track.notes.size() && track.notes[next_hit].t0 < t1) {
            const NoteEv& n = track.notes[next_hit++];
            smoke(ctx, n, paper ? 9 : (int)((46 + n.vel / 3) / std::sqrt((float)chord)), 40, 430);
        }
        if (!paper)
            for (size_t i = track.first_visible(t1); i < track.notes.size(); ++i) {
                const NoteEv& n = track.notes[i];
                if (n.t0 > t1) break;
                if (t1 < n.t1 && ctx.randf(0, 1) < 50 * dt) smoke(ctx, n, 4, 40, 260);
            }
        float follow = 1 - std::exp(-dt * 3.2f), f = 1 / (150 * sc), e = 0.08f;
        for (auto& m : wisps) {
            if (paper) m.vy += 900 * sc * dt;
            else {
                float px = m.x * f, py = m.y * f, n0 = field(px, py, t1);
                float ux = (field(px, py + e, t1) - n0) / e, uy = -(field(px + e, py, t1) - n0) / e;
                m.vx += (ux * 150 * sc - m.vx) * follow;
                m.vy += (uy * 150 * sc - 95 * sc - m.vy) * follow;
            }
            m.x += m.vx * dt; m.y += m.vy * dt; m.life -= dt;
        }
        wisps.erase(std::remove_if(wisps.begin(), wisps.end(), [&](const Wisp& m) { return m.life <= 0 || m.y > hitY + 4; }), wisps.end());
    }

    void collect(float t, std::vector<VNote>& out) const {
        std::vector<VNote> bl;
        const float look = hitY / pps;
        for (size_t i = track.first_visible(t); i < track.notes.size(); ++i) {
            const NoteEv& n = track.notes[i];
            if (n.t0 > t + look + 0.1f) break;
            if (n.t1 < t) continue;
            bool blk = is_black(n.pitch);
            float x = kx(n.pitch), w = kw(n.pitch), gap = blk ? 0 : ww * 0.05f;
            if (x > W || x + w < 0) continue;
            float yb = hitY - (n.t0 - t) * pps;
            float yt = std::min(hitY - (n.t1 - t) * pps, yb - track.min_height(i, std::min(ww * 0.86f, 52 * sc), pps, 5 * sc)) + 4 * sc;
            if (yt >= hitY - 1) continue;
            Color c = color(n);
            if (blk) c = scalec(c, 0.82f);
            (blk ? bl : out).push_back({{x + gap, yt, w - 2 * gap, yb - yt}, c, (int)i, n.t0 <= t, blk});
        }
        out.insert(out.end(), bl.begin(), bl.end());
    }

    void draw_wisps(float k, float size) const {
        for (const auto& m : wisps) {
            float q = clamp01(m.life / m.max_life);
            if (paper) { g.tex(g.white, Rectangle{m.x - m.size / 2, m.y - m.size / 2, m.size, m.size}, withA(m.col, std::min(1.0f, q * 2))); continue; }
            float a = std::min(1.0f, q * 1.7f) * k;
            float v = std::sqrt(m.vx * m.vx + m.vy * m.vy) + 1, len = std::max(m.size, std::min(15 * sc, v * 0.040f));
            DrawLineEx(Vector2{m.x, m.y}, Vector2{m.x - m.vx / v * len, m.y - m.vy / v * len}, m.size * size, withA(m.col, a * 0.55f));
        }
    }

    // corps de la fumée : halos très doux qui se fondent entre eux, dessinés au tiers de la résolution (VPS sans GPU)
    void render_smoke() {
        Camera2D cam{};
        cam.zoom = smoke_rt.texture.width / W;
        BeginTextureMode(smoke_rt);
        ClearBackground(BLACK);
        BeginMode2D(cam);
        BeginBlendMode(BLEND_ADDITIVE);
        for (const auto& m : wisps) {
            float q = clamp01(m.life / m.max_life), r = (13 + 30 * (1 - q)) * sc;
            g.glow_at(m.x, m.y, r * 2, r * 2, withA(m.col, 0.056f * std::min(1.0f, q * 1.7f)));
        }
        EndBlendMode();
        EndMode2D();
        EndTextureMode();
    }

    void draw_flares(const int* hand, const float* since, float k) const {
        for (int p = 21; p <= 108; ++p) {
            if (hand[p] < 0) continue;
            Color c = hand[p] ? left : right;
            float b = std::exp(-since[p] / 0.13f), a = (0.35f + 0.65f * b) * k;
            g.glow_at(kc(p), hitY, kw(p) * (2.6f + 2.2f * b), 46 * sc * (1 + b), withA(mixc(c, WHITE, 0.30f), a));
            g.glow_at(kc(p), hitY, kw(p) * 1.25f, 26 * sc * (1 + b), withA(WHITE, 0.75f * a));
        }
    }

    void render_offscreen(AnimContext& ctx) override {
        if (paper) return;
        float t = (float)ctx.time, since[128], vel[128];
        int hand[128];
        std::vector<VNote> v;
        collect(t, v);
        track.key_states(t, hand, since, vel);
        g.begin_glow();
        for (const auto& d : v) DrawRectangleRec(d.r, withA(d.c, d.active ? 0.85f : 0.45f));
        draw_flares(hand, since, 1.2f);
        draw_wisps(0.8f, 1.8f);
        g.end_glow();
        render_smoke();
    }

    void draw_names(const std::vector<VNote>& v) const {
        if (!ok_names) return;
        static const int flat_of[12] = {0, 12, 2, 13, 4, 5, 14, 7, 15, 9, 16, 11};
        for (const auto& d : v) {
            const NoteEv& n = track.notes[d.idx];
            int q = flats ? flat_of[n.pitch % 12] : n.pitch % 12;
            float fs = std::min(50 * sc, std::max(23 * sc, ww * 0.74f)) * (d.black ? 0.84f : 1.0f);
            fs = std::max(18 * sc, std::min(fs, d.r.height * 1.05f));
            float k = fs / 84;
            float cy = d.r.height < fs * 1.5f ? d.r.y + d.r.height / 2 : d.r.y + d.r.height - fs * 0.66f;
            if (cy > hitY + fs) continue;
            DrawTexturePro(names, Rectangle{160.0f * q, 0, 160, 120}, Rectangle{d.r.x + d.r.width / 2 - 80 * k, cy - 60 * k, 160 * k, 120 * k}, Vector2{0, 0}, 0, WHITE);
        }
    }

    void draw_keyboard(const int* hand, const float* since) {
        g.rect(Rectangle{0, hitY, W, H - hitY}, paper ? bg : BLACK);
        g.rect(Rectangle{0, hitY, W, keyH}, paper ? ink : Color{16, 16, 22, 255});
        const float rad = std::min(9 * sc, ww * 0.14f);
        for (int pass = 0; pass < 2; ++pass)
            for (int p = 21; p <= 108; ++p) {
                if (is_black(p) != (pass == 1)) continue;
                float x = kx(p), w = kw(p);
                if (x > W || x + w < 0) continue;
                bool on = hand[p] >= 0;
                Color c = on ? (hand[p] ? left : right) : WHITE;
                Rectangle r{x + (pass ? 0 : 1.1f * sc), hitY - 12 * sc, w - (pass ? 0 : 2.2f * sc), klen(p) + 12 * sc};
                if (paper) {
                    g.begin_shape(15, rad);
                    if (!pass) r = {x - 1.5f * sc, r.y, w + 3 * sc, r.height};
                    g.rect(r, on ? c : pass ? ink : Color{255, 254, 250, 255});
                    g.end_shape();
                } else {
                    if (pass) g.tex(g.glow, Rectangle{x - w * 0.22f, hitY + klen(p) - w * 0.6f, w * 1.44f, w * 1.2f}, withA(BLACK, 0.50f));
                    g.begin_shape(on ? 10 : pass ? 12 : 11, rad);
                    g.rect(r, on ? (pass ? scalec(c, 0.9f) : c) : pass ? Color{17, 17, 24, 255} : Color{246, 246, 250, 255});
                    g.end_shape();
                }
                if (has_font && !pass && ww > 33 * sc) {
                    const char* name = NOTE_NAMES[p % 12];
                    float size = std::min(ww * 0.58f, 34 * sc);
                    Vector2 m = MeasureTextEx(font, name, size, 0);
                    DrawTextEx(font, name, Vector2{x + w / 2 - m.x / 2, kbB - m.y - 10 * sc}, size, 0, on ? (paper ? ink : WHITE) : Color{128, 130, 148, 255});
                }
            }
        if (paper) { g.rect(Rectangle{0, hitY - 4 * sc, W, 8 * sc}, ink); return; }
        g.tex(g.vgrad, Rectangle{0, hitY - 12 * sc, W, 12 * sc}, BLACK);                 // les notes disparaissent derrière le clavier
        g.vgrad_down(Rectangle{0, hitY, W, 26 * sc}, withA(BLACK, 0.38f));
        BeginBlendMode(BLEND_ADDITIVE);
        for (int p = 21; p <= 108; ++p)
            if (hand[p] >= 0) g.vgrad_down(Rectangle{kx(p), hitY, kw(p), klen(p) * 0.8f}, withA(mixc(hand[p] ? left : right, WHITE, 0.5f), 0.25f + 0.45f * std::exp(-since[p] / 0.18f)));
        EndBlendMode();
    }

    void draw_label(int i, float cy, float a, float z) const {
        if (!ok_lab[i] || a <= 0.01f) return;
        float w = lab[i].width * sc * z, h = lab[i].height * sc * z;
        g.tex(lab[i], Rectangle{W / 2 - w / 2, cy - h / 2, w, h}, withA(WHITE, a));
    }

    void draw(AnimContext& ctx) override {
        float t = (float)ctx.time, since[128], vel[128];
        int hand[128];
        std::vector<VNote> v;
        collect(t, v);
        track.key_states(t, hand, since, vel);
        ClearBackground(bg);

        // repères très discrets : octaves (tirets sur le papier) et mesures
        for (int p = 24; p <= 108; p += 12) {
            float x = kx(p);
            if (x < 0 || x > W) continue;
            if (paper) for (float y = std::fmod(scroll, 46 * sc) - 46 * sc; y < hitY; y += 46 * sc) g.rect(Rectangle{x - 1.5f * sc, y, 3 * sc, 22 * sc}, withA(ink, 0.30f));
            else g.rect(Rectangle{x - sc, 0, 2 * sc, hitY}, withA(WHITE, 0.10f));
        }
        for (float b : bars) {
            float y = hitY - (b - t) * pps;
            if (y > 0 && y < hitY) g.rect(Rectangle{0, y - sc, W, 2 * sc}, paper ? withA(ink, 0.10f) : withA(WHITE, 0.07f));
        }
        if (paper) draw_wisps(1, 1);
        if (liquid) g.set_liquid(t, scroll, 1.0f);
        g.begin_shape(paper ? 15 : liquid ? 13 : 14, std::min(12 * sc, ww * 0.20f));
        for (const auto& d : v) g.rect(d.r, d.active && !paper ? mixc(d.c, WHITE, 0.16f) : d.c);
        g.end_shape();
        if (!paper) {
            g.composite_glow(0.85f);
            BeginBlendMode(BLEND_ADDITIVE);
            const Texture2D& st = smoke_rt.texture;
            DrawTexturePro(st, Rectangle{0, 0, (float)st.width, -(float)st.height}, Rectangle{0, 0, W, H}, Vector2{0, 0}, 0, WHITE);
            draw_wisps(0.75f, 1.0f);
            EndBlendMode();
        }
        draw_names(v);
        draw_keyboard(hand, since);
        if (!paper) {
            BeginBlendMode(BLEND_ADDITIVE);
            draw_flares(hand, since, 0.95f);
            EndBlendMode();
        }

        // étiquettes : la chanson, puis l'étape
        float y1 = 236 * sc, y2 = 338 * sc, tc = duration - 6.5f;
        auto pop = [&](float t0) { return t < t0 ? 0.0f : 1 + 0.28f * std::exp(-(t - t0) / 0.10f); };
        draw_label(0, y1, 1, 1);
        if (t >= tc) draw_label(3, y2, 1, pop(tc));
        else if (t >= both - 0.1f) draw_label(2, y2, 1, pop(both - 0.1f));
        else draw_label(1, y2, 1, 1);
        float remain = duration - t;
        if (remain < 0.35f) DrawRectangleRec(Rectangle{0, 0, W, H}, withA(bg, 1 - remain / 0.35f));
    }

    void shutdown(AnimContext&) override {
        g.unload();
        UnloadRenderTexture(smoke_rt);
        for (int i = 0; i < 4; ++i) if (ok_lab[i]) UnloadTexture(lab[i]);
        if (ok_names) UnloadTexture(names);
        if (has_font) UnloadFont(font);
    }
};

Scene* make_pure_scene() { return new PureScene(); }
