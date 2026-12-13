// ============================================================================
//  playlist_scene.cpp — Style "playlist" : jeu musical, plusieurs chansons connues à la suite.
//   - panneau en verre sombre : une case par chanson, titre caché puis révélé (images préparées par playlist_prepare.py) ;
//   - chaque chanson a SA couleur : case, notes, touches, lueur du décor ;
//   - les notes passent derrière le panneau (atténuées) et éclatent en pleine lumière au-dessus du clavier ;
//   - clavier recadré en douceur entre deux chansons (fixe pendant une chanson) : toujours de grosses touches.
// ============================================================================
#include "piano_common.h"

struct Song { float t0, t1, reveal, x0, keys; int flats; Rectangle cell; Color right, left; Texture2D a, b; };
struct PNote { Rectangle r; Color c; int idx; bool active; };
struct PMote { float x, y, vx, vy, life, max_life, size; Color col; };

class PlaylistScene : public Scene {
    Settings cfg;
    float W = 1080, H = 1920, sc = 1, duration = 60, hitY = 1300, keyH = 250, kbB = 1550, pps = 500;
    static constexpr float LOOK = 2.5f;
    std::vector<Song> songs;
    NoteTrack track;
    std::vector<int> owner;                       // chanson de chaque note
    std::vector<PMote> motes;
    std::vector<Vector4> stars;
    size_t next_hit = 0, next_reveal = 0;
    Gfx g;
    Texture2D title{}, endt{}, cols{};
    bool ok_title = false, ok_end = false, ok_cols = false, has_font = false;
    Font font{};
    Rectangle panel{};
    float x0 = 0, ww = 40;                        // caméra : bord gauche (touches blanches), largeur d'une touche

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

    int current(float t) const { int k = 0; for (size_t i = 0; i < songs.size(); ++i) if (t >= songs[i].t0 - 0.30f) k = (int)i; return k; }
    // passage d'une chanson à l'autre : la caméra glisse juste avant la 1re note
    float blend(int k, float t) const { return k == 0 ? 1.0f : smooth01((t - (songs[k].t0 - 0.55f)) / 0.50f); }
    void set_camera(float t) {
        int k = 0;
        for (size_t i = 0; i < songs.size(); ++i) if (t >= songs[i].t0 - 0.55f) k = (int)i;
        const Song &b = songs[k], &a = songs[std::max(0, k - 1)];
        float e = blend(k, t), keys = a.keys + (b.keys - a.keys) * e;
        x0 = a.x0 + (b.x0 - a.x0) * e;
        ww = W / keys;
    }
    Color ambient(float t) const {
        int k = 0;
        for (size_t i = 0; i < songs.size(); ++i) if (t >= songs[i].t0 - 0.55f) k = (int)i;
        return mixc(songs[std::max(0, k - 1)].right, songs[k].right, blend(k, t));
    }
    Color color(const NoteEv& n, int s) const { return n.hand ? songs[s].left : songs[s].right; }

public:
    void init(AnimContext& ctx) override {
        std::string dir = piano_dir();
        W = (float)ctx.width; H = (float)ctx.height; sc = W / 1080.0f;
        cfg.load(dir + "/scene.txt");
        duration = cfg.num("duration", 60);
        hitY = H * 0.692f; keyH = 236 * sc; kbB = hitY + keyH;
        pps = hitY / LOOK;
        panel = {cfg.num("panel_x0", 50) * sc, cfg.num("panel_y0", 372) * sc, 0, 0};
        panel.width = cfg.num("panel_x1", 1030) * sc - panel.x;
        panel.height = cfg.num("panel_y1", 970) * sc - panel.y;
        std::ifstream in(dir + "/songs.txt");
        Song s;
        int c[6];
        while (in >> s.t0 >> s.t1 >> s.reveal >> s.x0 >> s.keys >> s.flats >> s.cell.x >> s.cell.y >> s.cell.width >> s.cell.height
                  >> c[0] >> c[1] >> c[2] >> c[3] >> c[4] >> c[5]) {
            s.cell = {s.cell.x * sc, s.cell.y * sc, s.cell.width * sc, s.cell.height * sc};
            s.right = {(unsigned char)c[0], (unsigned char)c[1], (unsigned char)c[2], 255};
            s.left = {(unsigned char)c[3], (unsigned char)c[4], (unsigned char)c[5], 255};
            bool ok;
            s.a = load_tex_opt(dir + "/cell_" + std::to_string(songs.size()) + "_a.png", ok);
            s.b = load_tex_opt(dir + "/cell_" + std::to_string(songs.size()) + "_b.png", ok);
            songs.push_back(s);
        }
        // notes : le champ « main » contient main + 2 x chanson
        FILE* f = fopen((dir + "/notes.txt").c_str(), "r");
        std::vector<std::pair<NoteEv, int>> raw;
        NoteEv n;
        while (f && fscanf(f, "%f %f %d %d %d", &n.t0, &n.t1, &n.pitch, &n.vel, &n.hand) == 5) {
            int o = n.hand / 2;
            n.hand &= 1;
            raw.push_back({n, o});
        }
        if (f) fclose(f);
        std::stable_sort(raw.begin(), raw.end(), [](const auto& a, const auto& b) { return a.first.t0 < b.first.t0; });
        float last[128];
        for (float& v : last) v = 1e9f;
        track.next_on.assign(raw.size(), 1e9f);
        for (size_t i = raw.size(); i-- > 0;) { track.next_on[i] = last[raw[i].first.pitch]; last[raw[i].first.pitch] = raw[i].first.t0; }
        for (auto& r : raw) { track.notes.push_back(r.first); owner.push_back(r.second); track.max_dur = std::max(track.max_dur, r.first.t1 - r.first.t0); }

        g.init(W, H);
        g.spreads = {1.0f, 2.2f, 4.5f};
        title = load_tex_opt(dir + "/title.png", ok_title);
        endt = load_tex_opt(dir + "/end.png", ok_end);
        cols = load_tex_opt(dir + "/cols.png", ok_cols);
        font = load_font_opt(dir + "/font.ttf", 72, has_font);
        for (int i = 0; i < 170; ++i) stars.push_back({ctx.randf(0, W), ctx.randf(0, H), ctx.randf(0.8f, 2.4f) * sc, ctx.randf(0, 6.28f)});
        if (!songs.empty()) set_camera(0);
    }

    void spawn(AnimContext& ctx, float x, float spread, Color c, int n, float vmin, float vmax, float life) {
        for (int i = 0; i < n && motes.size() < 5000; ++i) {
            PMote m;
            m.x = x + ctx.randf(-0.5f, 0.5f) * spread; m.y = hitY - ctx.randf(0, 6) * sc;
            m.vx = ctx.randf(-170, 170) * sc; m.vy = -ctx.randf(vmin, vmax) * sc;
            m.life = m.max_life = ctx.randf(0.35f, life);
            m.size = ctx.randf(1.3f, 3.2f) * sc;
            m.col = ctx.randf(0, 1) < 0.35f ? WHITE : mixc(c, WHITE, 0.25f);
            motes.push_back(m);
        }
    }

    void update(AnimContext& ctx, float dt) override {
        float t0 = (float)ctx.time, t1 = t0 + dt;
        set_camera(t0);
        while (next_hit < track.notes.size() && track.notes[next_hit].t0 < t1) {
            const NoteEv& n = track.notes[next_hit];
            Color c = color(n, owner[next_hit++]);
            spawn(ctx, kc(n.pitch), kw(n.pitch) * 0.9f, c, 22 + n.vel / 5, 180, 700, 1.15f);
        }
        for (size_t i = track.first_visible(t1); i < track.notes.size(); ++i) {
            const NoteEv& n = track.notes[i];
            if (n.t0 > t1) break;
            if (t1 < n.t1 && ctx.randf(0, 1) < 40 * dt) spawn(ctx, kc(n.pitch), kw(n.pitch) * 0.8f, color(n, owner[i]), 2, 60, 300, 1.0f);
        }
        while (next_reveal < songs.size() && songs[next_reveal].reveal <= t1) {        // révélation : pluie d'étincelles le long de la case
            const Song& s = songs[next_reveal++];
            for (int i = 0; i < 70; ++i) {
                PMote m;
                m.x = s.cell.x + ctx.randf(0, 1) * s.cell.width; m.y = s.cell.y + s.cell.height * ctx.randf(0.1f, 0.9f);
                float an = ctx.randf(0, 6.28f), v = ctx.randf(60, 420) * sc;
                m.vx = std::cos(an) * v; m.vy = std::sin(an) * v - 80 * sc;
                m.life = m.max_life = ctx.randf(0.3f, 0.9f); m.size = ctx.randf(1.6f, 3.8f) * sc;
                m.col = i % 3 ? mixc(s.right, WHITE, 0.3f) : WHITE;
                motes.push_back(m);
            }
        }
        float drag = std::exp(-dt * 1.7f);
        for (auto& m : motes) { m.vx *= drag; m.vy = m.vy * drag + 280 * sc * dt; m.x += m.vx * dt; m.y += m.vy * dt; m.life -= dt; }
        motes.erase(std::remove_if(motes.begin(), motes.end(), [&](const PMote& m) { return m.life <= 0 || m.y > hitY + 4; }), motes.end());
    }

    void collect(float t, std::vector<PNote>& wv, std::vector<PNote>& bv) const {
        for (size_t i = track.first_visible(t); i < track.notes.size(); ++i) {
            const NoteEv& n = track.notes[i];
            if (n.t0 > t + LOOK + 0.1f) break;
            if (n.t1 < t) continue;
            bool blk = is_black(n.pitch);
            float gap = blk ? ww * 0.02f : ww * 0.07f, w = kw(n.pitch) - 2 * gap;
            float yb = hitY - (n.t0 - t) * pps;
            float yt = std::min(hitY - (n.t1 - t) * pps, yb - track.min_height(i, std::min(ww * 0.95f, 52 * sc), pps, 6 * sc)) + 3 * sc;
            if (yt >= hitY - 1 || yb < -60) continue;
            Color c = color(n, owner[i]);
            if (blk) c = scalec(c, 0.80f);
            (blk ? bv : wv).push_back({{kx(n.pitch) + gap, yt, w, std::min(yb, hitY + 2) - yt}, c, (int)i, n.t0 <= t});
        }
    }

    void states(float t, int* own, float* since, Color* col) const {
        for (int p = 0; p < 128; ++p) { own[p] = -1; since[p] = 99; }
        for (size_t i = track.first_visible(t); i < track.notes.size(); ++i) {
            const NoteEv& n = track.notes[i];
            if (n.t0 > t) break;
            if (t < n.t1 && t - n.t0 <= since[n.pitch]) { own[n.pitch] = owner[i]; since[n.pitch] = t - n.t0; col[n.pitch] = color(n, owner[i]); }
        }
    }

    void draw_labels(const std::vector<PNote>& v) const {
        if (!has_font) return;
        for (const auto& d : v) {
            const NoteEv& n = track.notes[d.idx];
            const char* name = (songs[owner[d.idx]].flats ? NOTE_NAMES_FLAT : NOTE_NAMES)[n.pitch % 12];
            float size = std::min(d.r.width * (name[1] ? 0.62f : 0.78f), 40 * sc);
            Vector2 m = MeasureTextEx(font, name, size, 0);
            float y = d.r.height < size * 2.2f ? d.r.y + d.r.height / 2 - m.y / 2 : d.r.y + d.r.height - m.y - 5 * sc;
            if (d.r.height < size * 0.95f) continue;
            float lum = (0.30f * d.c.r + 0.59f * d.c.g + 0.11f * d.c.b) / 255.0f;
            DrawTextEx(font, name, Vector2{d.r.x + d.r.width / 2 - m.x / 2, y}, size, 0, lum > 0.58f ? Color{16, 18, 30, 255} : WHITE);
        }
    }

    void draw_flares(const int* own, const float* since, const Color* col, float k) const {
        for (int p = 21; p <= 108; ++p) {
            if (own[p] < 0) continue;
            float b = std::exp(-since[p] / 0.16f), a = (0.50f + 0.50f * b) * k;
            g.glow_at(kc(p), hitY, ww * (2.8f + 2.6f * b), 40 * sc * (1 + b), withA(mixc(col[p], WHITE, 0.3f), a));
            g.glow_at(kc(p), hitY, ww * 1.1f, ww * 1.1f, withA(WHITE, 0.7f * a));
        }
    }
    void draw_motes(float k, float size) const {
        for (const auto& m : motes) {
            float q = clamp01(m.life / m.max_life), a = std::min(1.0f, q * 1.6f) * k, r = m.size * size;
            g.rect(Rectangle{m.x - r / 2, m.y - r / 2, r, r}, withA(m.col, a));
            g.glow_at(m.x, m.y, r * 4, r * 4, withA(m.col, 0.35f * a));
        }
    }

    void render_offscreen(AnimContext& ctx) override {
        float t = (float)ctx.time;
        std::vector<PNote> wv, bv;
        collect(t, wv, bv);
        int own[128]; float since[128]; Color col[128];
        states(t, own, since, col);
        g.begin_glow();
        for (auto* v : {&wv, &bv}) for (const auto& d : *v) DrawRectangleRec(d.r, withA(d.c, d.active ? 1.0f : 0.80f));
        draw_flares(own, since, col, 1.3f);
        draw_motes(1.0f, 1.6f);
        g.rect(Rectangle{0, hitY - 3 * sc, W, 6 * sc}, withA(ambient(t), 0.9f));
        g.end_glow();
    }

    void rounded(Rectangle r, float rad, Color c) { g.begin_shape(99, rad); g.rect(r, c); g.end_shape(); }

    void draw_panel(float t) {
        const int k = current(t);
        Color amb = ambient(t);
        rounded(Rectangle{panel.x - 3 * sc, panel.y - 3 * sc, panel.width + 6 * sc, panel.height + 6 * sc}, 37 * sc, withA(mixc(amb, WHITE, 0.15f), 0.55f));
        rounded(panel, 34 * sc, Color{9, 10, 22, 236});
        if (ok_cols) g.tex(cols, Rectangle{0, cfg.num("cols_y", 380) * sc, W, cols.height * sc}, WHITE);
        for (int i = 0; i < (int)songs.size(); ++i) {
            const Song& s = songs[i];
            bool on = i == k && (k == 0 || t >= s.t0 - 0.30f), shown = t >= s.reveal;
            float appear = !on ? 0 : k == 0 ? 1 : smooth01((t - s.t0 + 0.30f) / 0.25f), rad = 18 * sc;
            Rectangle r = s.cell;
            float pop = shown ? std::exp(-(t - s.reveal) / 0.16f) : 0;
            if (pop > 0.01f) { float e = 9 * sc * pop; r = {r.x - e, r.y - e * 0.6f, r.width + 2 * e, r.height + 1.2f * e}; }
            rounded(r, rad, withA(mixc(Color{32, 34, 56, 255}, s.right, on ? 0.34f * appear : shown ? 0.13f : 0), on || shown ? 1.0f : 0.75f));
            if (on && !shown) {                                     // barre de temps avant la réponse
                float q = clamp01((t - s.t0) / std::max(0.2f, s.reveal - s.t0));
                rounded(Rectangle{r.x, r.y, 2 * rad + (r.width - 2 * rad) * q, r.height}, rad, withA(s.right, 0.42f));
            }
            if (pop > 0.01f) rounded(r, rad, withA(WHITE, 0.55f * pop));
            float a = shown ? 1.0f : on ? 1.0f : 0.50f;
            g.tex(shown ? s.b : s.a, r, withA(WHITE, a));
            if (on) {                                               // petit égaliseur : c'est CETTE chanson qui joue
                for (int b = 0; b < 4; ++b) {
                    float h = (0.25f + 0.75f * std::fabs(std::sin(t * (5.1f + 1.7f * b) + b * 1.3f))) * r.height * 0.46f;
                    rounded(Rectangle{r.x + r.width - (66 - 12 * b) * sc, r.y + r.height / 2 + r.height * 0.23f - h, 8 * sc, h}, 4 * sc, withA(mixc(s.right, WHITE, 0.45f), appear));
                }
            }
        }
    }

    void draw(AnimContext& ctx) override {
        float t = (float)ctx.time;
        std::vector<PNote> wv, bv;
        collect(t, wv, bv);
        int own[128]; float since[128]; Color col[128];
        states(t, own, since, col);
        Color amb = ambient(t);

        DrawRectangleGradientV(0, 0, (int)W, (int)H, Color{7, 8, 18, 255}, mixc(Color{9, 9, 20, 255}, amb, 0.10f));
        g.glow_at(W / 2, hitY, W * 1.9f, H * 0.55f, withA(amb, 0.20f));
        for (const auto& s : stars) g.rect(Rectangle{s.x, s.y, s.z, s.z}, withA(WHITE, 0.35f + 0.25f * std::sin(t * 1.4f + s.w)));
        for (int p = 24; p <= 108; p += 12) { float x = kx(p); if (x > 0 && x < W) g.rect(Rectangle{x - sc, 0, 2 * sc, hitY}, withA(WHITE, 0.07f)); }

        float rad = std::min(11 * sc, ww * 0.24f);
        g.begin_shape(9, rad);
        for (const auto& d : wv) g.rect(d.r, d.c);
        for (const auto& d : bv) g.rect(d.r, d.c);
        g.end_shape();
        draw_labels(wv);
        draw_labels(bv);
        g.composite_glow(1.35f);

        // derrière le titre et le panneau, les notes s'effacent : le texte reste net, l'éclat est réservé au clavier
        float dim = panel.y + panel.height;
        g.rect(Rectangle{0, 0, W, dim - 40 * sc}, Color{7, 8, 18, 205});
        DrawRectangleGradientV(0, (int)(dim - 40 * sc), (int)W, (int)(150 * sc), Color{7, 8, 18, 205}, Color{7, 8, 18, 0});

        // clavier
        g.rect(Rectangle{0, hitY, W, keyH}, Color{14, 14, 22, 255});
        for (int pass = 0; pass < 2; ++pass)
            for (int p = 21; p <= 108; ++p) {
                if (is_black(p) != (pass == 1)) continue;
                float x = kx(p), w = kw(p);
                if (x > W || x + w < 0) continue;
                bool on = own[p] >= 0;
                if (pass) g.tex(g.glow, Rectangle{x - w * 0.2f, hitY + klen(p) - w * 0.55f, w * 1.4f, w * 1.1f}, withA(BLACK, 0.45f));
                g.begin_shape(on ? 10 : pass ? 12 : 11, 6 * sc);
                g.rect(Rectangle{x + (pass ? 0 : 1.2f * sc), hitY - 8 * sc, w - (pass ? 0 : 2.4f * sc), klen(p) + 8 * sc}, on ? col[p] : pass ? Color{20, 20, 28, 255} : Color{247, 247, 250, 255});
                g.end_shape();
                if (has_font && !pass) {
                    const char* name = NOTE_NAMES[p % 12];
                    float size = std::min(ww * 0.50f, 30 * sc);
                    Vector2 m = MeasureTextEx(font, name, size, 0);
                    DrawTextEx(font, name, Vector2{x + w / 2 - m.x / 2, kbB - m.y - 10 * sc}, size, 0, on ? WHITE : Color{120, 122, 140, 255});
                }
            }
        BeginBlendMode(BLEND_ADDITIVE);
        for (int p = 21; p <= 108; ++p)
            if (own[p] >= 0) g.vgrad_down(Rectangle{kx(p), hitY, kw(p), klen(p) * 0.8f}, withA(mixc(col[p], WHITE, 0.4f), 0.30f + 0.35f * std::exp(-since[p] / 0.2f)));
        g.rect(Rectangle{0, hitY - 2.5f * sc, W, 5 * sc}, withA(mixc(amb, WHITE, 0.45f), 0.95f));
        EndBlendMode();
        // sol : lueur des touches jouées
        g.rect(Rectangle{0, kbB, W, H - kbB}, Color{7, 8, 16, 255});
        BeginBlendMode(BLEND_ADDITIVE);
        g.vgrad_down(Rectangle{0, kbB, W, 190 * sc}, withA(amb, 0.10f));
        for (int p = 21; p <= 108; ++p)
            if (own[p] >= 0 && !is_black(p)) g.vgrad_down(Rectangle{kx(p), kbB, kw(p), 150 * sc}, withA(col[p], 0.30f));
        EndBlendMode();

        draw_panel(t);
        BeginBlendMode(BLEND_ADDITIVE);
        draw_flares(own, since, col, 0.9f);
        draw_motes(1.0f, 1.0f);
        EndBlendMode();

        // titre ; pendant la dernière chanson il devient l'appel au commentaire
        float te = songs.empty() ? 1e9f : songs.back().reveal + 1.0f, ty = 112 * sc;
        bool last = t >= te && ok_end;
        const Texture2D& tx = last ? endt : title;
        float e = last ? t - te : 9, z = 1 + 0.16f * std::exp(-e / 0.12f) + (last ? 0.012f * std::sin(e * 5) : 0), a = last ? clamp01(e / 0.12f) : clamp01((te - t) / 0.12f);
        if (ok_title) g.tex(tx, Rectangle{W / 2 - tx.width * sc * z / 2, ty + tx.height * sc * (1 - z) / 2, tx.width * sc * z, tx.height * sc * z}, withA(WHITE, a));
        float remain = duration - t;
        if (remain < 0.30f) DrawRectangleRec(Rectangle{0, 0, W, H}, withA(Color{7, 8, 18, 255}, 1 - remain / 0.30f));
    }

    void shutdown(AnimContext&) override {
        g.unload();
        for (auto& s : songs) { UnloadTexture(s.a); UnloadTexture(s.b); }
        if (has_font) UnloadFont(font);
    }
};

Scene* make_playlist_scene() { return new PlaylistScene(); }
