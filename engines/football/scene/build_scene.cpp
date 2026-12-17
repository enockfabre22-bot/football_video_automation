// ============================================================================
//  build_scene.cpp — « Build your team » : vidéo longue 16:9 (1920 x 1080).
//  À chaque poste, 5 pochettes fermées : le spectateur en choisit une, elles s'ouvrent l'une après l'autre
//  (zoom, secousses, bandeau arraché, la carte sort, se retourne), puis il additionne ses points.
//  Intermèdes : « garder ou échanger », question bonus. Fin : équipe parfaite, puis niveaux de score.
//  Tout le minutage est calculé par build_prepare.py (build.txt) : la scène le suit à la lettre.
// ============================================================================
#include "fb_common.h"

namespace {

const float CW = 560, CH = 784, PW = 560, PH = 800, STRIP_H = 126;
const float ZOOM = 0.40f, SHAKE = 0.55f, SHAKE_LAST = 1.65f, RISE = 0.42f, FLIP = 0.38f, BACK = 0.40f;   // comme build_prepare.py

struct CardTex { Texture2D tex{}; int pts = 0; Color glow = WHITE; std::string name, tier; };
struct Opening {
    int slot = 0, card = 0;
    float t0 = 0, t1 = 0;
    bool last = false;
    float tear() const { return t0 + ZOOM + (last ? SHAKE_LAST : SHAKE); }
    float flip() const { return tear() + RISE; }
    float shown() const { return flip() + FLIP * 0.5f; }
};
struct Block {
    enum Kind { PICK, SWAP, QUIZ } kind = PICK;
    int bg = 0, num = 0, total = 0, slot = -1, card = 0, answer = 0, pts = 0, avg = 0;
    float t0 = 0, t1 = 0, t_pack = 0, t_count = 0, t_open = 0, t_sum = 0;
    std::string title, code;
    std::vector<Opening> open;
    std::vector<std::string> names;
    Texture2D photo{}, mask{};
};

const Color INK = {18, 16, 34, 255};
const Color SUN = {255, 222, 50, 255};
const Color CRIMSON = {236, 34, 58, 255};

const char* FOIL_FS = R"(#version 330
in vec2 fragTexCoord;
in vec4 fragColor;
out vec4 finalColor;
uniform sampler2D texture0;
uniform float phase;
uniform float amount;
uniform float rainbow;
void main() {
    vec4 t = texture(texture0, fragTexCoord) * fragColor;
    float d = fragTexCoord.x * 0.62 + fragTexCoord.y * 0.46;
    float b = exp(-pow((d - phase) / 0.055, 2.0)) + 0.45 * exp(-pow((d - phase + 0.13) / 0.025, 2.0));
    vec3 hue = 0.5 + 0.5 * cos(6.2831 * (d * 1.6 + phase * 0.8 + vec3(0.0, 0.33, 0.67)));
    vec3 c = t.rgb + amount * b * mix(vec3(1.0), hue * 1.35, rainbow) * 0.75;
    c = mix(c, c * (0.82 + 0.5 * hue), rainbow * 0.20);
    finalColor = vec4(c, t.a);
}
)";

class BuildScene : public FootballScene {
    std::vector<CardTex> cards;
    std::vector<Block> blocks;
    std::vector<Vector2> slots;
    std::vector<int> stars;
    std::vector<std::pair<std::string, std::string>> tiers;
    Texture2D tops[6]{}, bodies[6]{}, bgs[6]{}, back{}, pitch{};
    Shader foil{};
    int u_phase = -1, u_amount = -1, u_rain = -1;
    float intro_t1 = 7, best_t0 = 0, best_t1 = 0, outro_t0 = 0, total = 0;
    int n_picks = 0, goal = 0, pct = 5, best_total = 0, bonus = 3;
    float prev_t = -1;

    static float f(const std::string& s) { return s.empty() ? 0.0f : std::stof(s); }
    static Vector2 slot_pos(int i, int n = 5) { return {DW / 2 + (i - (n - 1) * 0.5f) * 356.0f, 560}; }
    static constexpr float SLOT_S = 0.56f;     // échelle des cartes / pochettes rangées

public:
    void setup(AnimContext& ctx) override {
        start_time = 1e9f;                     // pas de simulation physique
        std::ifstream in(dir + "/build.txt");
        std::string line;
        while (std::getline(in, line)) {
            while (!line.empty() && (line.back() == '\r' || line.back() == '\n')) line.pop_back();
            auto v = split(line, '|');
            if (v.empty()) continue;
            if (v[0] == "T") {
                if (v[1] == "intro") intro_t1 = f(v[3]);
                if (v[1] == "best") { best_t0 = f(v[2]); best_t1 = f(v[3]); }
                if (v[1] == "outro") { outro_t0 = f(v[2]); total = f(v[3]); }
            } else if (v[0] == "D") {
                int i = std::stoi(v[1]);
                if ((int)cards.size() <= i) cards.resize(i + 1);
                cards[i] = {load_tex(dir + "/" + v[2]), std::stoi(v[3]), parse_color(v[4]), v[5], v[6]};
            } else if (v[0] == "S") {
                slots.push_back({f(v[1]), f(v[2])});
            } else if (v[0] == "H") {
                for (size_t k = 1; k < v.size(); ++k) stars.push_back(std::stoi(v[k]));
            } else if (v[0] == "L") {
                tiers.push_back({v[1], v[2]});
            } else if (v[0] == "X") {
                n_picks = std::stoi(v[1]); goal = std::stoi(v[2]); pct = std::stoi(v[3]);
                best_total = std::stoi(v[4]); bonus = std::stoi(v[5]);
            } else if (v[0] == "K" && !blocks.empty()) {
                Opening o;
                o.slot = std::stoi(v[1]); o.card = std::stoi(v[2]); o.t0 = f(v[3]); o.t1 = f(v[4]); o.last = v[5] == "1";
                auto& all = blocks.back().open;                  // dans l'ordre d'ouverture : la suivante passe devant
                all.insert(std::find_if(all.begin(), all.end(), [&](const Opening& q) { return q.t0 > o.t0; }), o);
            } else if (v[0] == "R") {
                Block b;
                b.bg = std::stoi(v[2]); b.t0 = f(v[3]); b.t1 = f(v[4]);
                if (v[1] == "PICK") {
                    b.num = std::stoi(v[5]); b.total = std::stoi(v[6]); b.title = v[7]; b.code = v[8]; b.slot = std::stoi(v[9]);
                    b.t_pack = f(v[10]); b.t_count = f(v[11]); b.t_open = f(v[12]); b.t_sum = f(v[13]); b.avg = std::stoi(v[14]);
                } else if (v[1] == "SWAP") {
                    b.kind = Block::SWAP;
                    b.t_count = f(v[5]); b.t_open = f(v[6]); b.t_sum = f(v[7]); b.card = std::stoi(v[8]);
                    Opening o;
                    o.card = b.card; o.t0 = b.t_open; o.t1 = b.t_sum; o.last = true;
                    b.open.push_back(o);
                } else {
                    b.kind = Block::QUIZ;
                    b.t_count = f(v[5]); b.t_open = f(v[6]);
                    b.photo = load_tex(dir + "/" + v[7]);
                    b.mask = load_tex(dir + "/" + v[7].substr(0, v[7].size() - 4) + "_mask.png");
                    b.answer = std::stoi(v[8]); b.pts = std::stoi(v[9]);
                    b.names.assign(v.begin() + 10, v.end());
                }
                blocks.push_back(b);
            }
        }
        for (int k = 0; k < 6; ++k) {
            tops[k] = load_tex(dir + "/packs/" + std::to_string(k) + "_top.png");
            bodies[k] = load_tex(dir + "/packs/" + std::to_string(k) + "_body.png");
            bgs[k] = load_tex(dir + "/bg/" + std::to_string(k) + ".png", false);
        }
        back = load_tex(dir + "/cards/back.png");
        pitch = load_tex(dir + "/pitch.png");
        foil = LoadShaderFromMemory(nullptr, FOIL_FS);
        u_phase = GetShaderLocation(foil, "phase");
        u_amount = GetShaderLocation(foil, "amount");
        u_rain = GetShaderLocation(foil, "rainbow");
        printf("[BUILD] %zu manches, %zu cartes, durée %.1f s\n", blocks.size(), cards.size(), total);
        ctx.metric("rounds", (double)blocks.size());
        ctx.metric("thumb_time", 5.2);
    }

    void sim_step() override {}

    const Block* current(float t) const {
        for (const auto& b : blocks) if (t >= b.t0 && t < b.t1) return &b;
        return nullptr;
    }
    bool crossed(float te, float t) const { return prev_t < te && t >= te; }

    // ------------------------------------------------------------------ sons / particules
    void reveal_sound(AnimContext& ctx, const CardTex& c, bool last) {
        if (c.pts >= 10) { ctx.sound("crowd_roar", 0.75f); ctx.sound("fanfare", 0.45f); ctx.sound("impact_bass", 0.8f); }
        else if (c.pts >= 8) { ctx.sound("crowd_cheer", last ? 0.6f : 0.4f); ctx.sound("correct_bell", 0.5f); ctx.sound("impact_bass", 0.5f); }
        else if (c.pts >= 6) { ctx.sound("crowd_cheer_small", 0.45f); ctx.sound("correct_bell", 0.4f); }
        else if (c.pts >= 4) sound(ctx, "coin", 2, 0.5f);
        else { ctx.sound("crowd_ooh", 0.6f); sound(ctx, "plop", 2, 0.5f); }
    }
    void open_events(AnimContext& ctx, const Opening& o, float t) {
        const CardTex& c = cards[o.card];
        if (crossed(o.t0, t)) sound(ctx, "whoosh", 2, 0.45f);
        if (o.last && crossed(o.t0 + ZOOM, t)) ctx.sound("drumroll", 0.5f);
        if (crossed(o.tear(), t)) {
            sound(ctx, "pack_tear", 3, 0.75f);
            kick_shake(o.last ? 9 : 4);
            fx.sparks(DW / 2, 250, o.last ? 60 : 26, c.glow, 1100, 1.5f);
        }
        if (crossed(o.shown(), t)) {
            reveal_sound(ctx, c, o.last);
            fx.shock(DW / 2, 540, 120, c.pts >= 8 ? 1100 : 640, 0.7f, c.glow, 1.0f);
            if (c.pts >= 8) fx.confetti(DW / 2, 520, c.pts >= 10 ? 130 : 50, {c.glow, WHITE, FB_GOLD}, 1500, PI_F);
            if (c.pts >= 10) kick_shake(14);
        }
        if (crossed(o.t1 - BACK, t)) ctx.sound("whoosh_low", 0.3f);
    }
    void count_events(AnimContext& ctx, float a, float b, float t) {
        if (crossed(a, t)) ctx.sound("clock_tick", 0.45f);
        for (int s = 1; s <= 3; ++s) if (crossed(b - s, t)) ctx.sound("tick_2", 0.65f);
        if (crossed(b, t)) ctx.sound("whistle_short", 0.35f);
    }
    void after_frame(AnimContext& ctx, float) override {
        float t = (float)ctx.time;
        if (prev_t < 0) { ctx.sound("whoosh_long", 0.6f); ctx.sound("crowd_cheer_small", 0.5f); }
        for (int k = 0; k < 3; ++k)
            if (crossed(1.5f + k * 1.35f, t)) { sound(ctx, "pop", 4, 0.55f); ctx.sound("kick_1", 0.35f); }
        if (crossed(0.5f, t)) { ctx.sound("impact_bass", 0.55f); kick_shake(7); }
        for (const auto& b : blocks) {
            if (crossed(b.t0, t)) ctx.sound("whoosh_heavy", 0.5f);
            if (t < b.t0 - 0.1f || t > b.t1 + 0.1f) continue;
            if (b.kind == Block::PICK) {
                if (crossed(b.t0 + 0.5f, t)) ctx.sound("kick_2", 0.5f);
                for (int i = 0; i < 5; ++i) if (crossed(b.t_pack + 0.10f + i * 0.13f, t)) sound(ctx, "pop", 4, 0.4f);
                if (crossed(b.t_sum, t)) ctx.sound("powerup", 0.4f);
            } else if (b.kind == Block::SWAP) {
                if (crossed(b.t0 + 0.5f, t)) ctx.sound("airhorn_hype", 0.35f);
            } else {
                for (int i = 0; i < 4; ++i) if (crossed(b.t0 + 0.7f + i * 0.15f, t)) sound(ctx, "pop", 4, 0.4f);
                if (crossed(b.t_open, t)) {
                    ctx.sound("correct", 0.75f);
                    ctx.sound("crowd_cheer_small", 0.45f);
                    fx.confetti(560, 480, 60, {SUN, WHITE, HP_GREEN}, 1100, PI_F);
                }
            }
            count_events(ctx, b.t_count, b.t_open, t);
            for (const auto& o : b.open) open_events(ctx, o, t);
        }
        if (crossed(best_t0, t)) { ctx.sound("whoosh_heavy", 0.6f); ctx.sound("crowd_cheer", 0.4f); }
        int n_best = (int)std::count_if(blocks.begin(), blocks.end(), [](const Block& b) { return b.kind == Block::PICK; });
        for (int k = 0; k < n_best; ++k)
            if (crossed(best_t0 + 1.0f + k * 0.55f, t)) { sound(ctx, "pop", 4, 0.5f); sound(ctx, "coin", 2, 0.35f); }
        if (crossed(best_t0 + 1.25f + n_best * 0.55f, t)) {
            ctx.sound("crowd_roar", 0.6f);
            fx.confetti(DW / 2, -20, 160, {FB_GOLD, WHITE, SUN}, 700, 0.7f, PI_F / 2);
            kick_shake(10);
        }
        if (crossed(outro_t0, t)) { ctx.sound("whoosh_heavy", 0.6f); ctx.sound("fanfare", 0.5f); }
        for (int k = 0; k < 5; ++k) if (crossed(outro_t0 + 0.25f + k * 0.45f, t)) sound(ctx, "pop", 4, 0.5f);
        prev_t = t;
        if (total > 0 && t >= total) ctx.finish();
    }

    // ------------------------------------------------------------------ dessin de base
    static std::string num(int v) { return std::to_string(v); }

    void fun(const std::string& s, float x, float y, float size, Color c, float alpha = 1, float max_w = 0, float align = 0.5f,
             float outline = -1) {
        if (size < 2 || alpha <= 0) return;
        TextStyle st;
        st.kind = F_FUN; st.size = size; st.color = c; st.outline = outline < 0 ? size * 0.075f : outline;
        st.outline_color = INK; st.shadow = 0;
        float w = text_width(fonts, s, st);
        if (max_w > 0 && w > max_w) { st.size *= max_w / w; st.outline *= max_w / w; }
        TextStyle sh = st;
        sh.color = INK;                                                      // épaisseur sous les lettres
        draw_text(fonts, s, x, y + st.size * 0.075f, sh, 0, align, alpha);
        draw_text(fonts, s, x, y, st, 0, align, alpha);
    }

    // rectangle texturé tourné en 3D autour de son centre (perspective), rotations en radians
    void quad3d(const Texture2D& tex, float cx, float cy, float w, float h, float rx, float ry, float rz, Color c) const {
        if (!tex.id) return;
        const int NX = 6, NY = 8;
        const float D = 2100;
        float sx = std::sin(rx), kx = std::cos(rx), sy = std::sin(ry), ky = std::cos(ry), sz = std::sin(rz), kz = std::cos(rz);
        auto P = [&](float u, float v) {
            float x = (u - 0.5f) * w, y = (v - 0.5f) * h;
            float X = x * kz - y * sz, Y = x * sz + y * kz;
            float Y2 = Y * kx, Z2 = Y * sx;
            float X3 = X * ky + Z2 * sy, Z3 = -X * sy + Z2 * ky;
            float k = D / (D + Z3);
            return Vector2{cx + X3 * k, cy + Y2 * k};
        };
        rlDisableBackfaceCulling();
        rlSetTexture(tex.id);
        rlBegin(RL_QUADS);
        rlColor4ub(c.r, c.g, c.b, c.a);
        rlNormal3f(0, 0, 1);
        for (int j = 0; j < NY; ++j)
            for (int i = 0; i < NX; ++i) {
                float u0 = (float)i / NX, u1 = (float)(i + 1) / NX, a0 = (float)j / NY, a1 = (float)(j + 1) / NY;
                auto put = [&](float u, float v) { Vector2 p = P(u, v); rlTexCoord2f(u, v); rlVertex2f(p.x, p.y); };
                put(u0, a0); put(u0, a1); put(u1, a1); put(u1, a0);
            }
        rlEnd();
        rlSetTexture(0);
    }

    void shadow(float cx, float cy, float w, float h, float a) {
        g.rrect(Rectangle{cx - w / 2 + w * 0.03f, cy - h / 2 + h * 0.035f, w, h}, w * 0.08f, withA(BLACK, 0.34f * a));
    }

    // carte ; ry = 0 face visible, PI = dos visible ; shine < 0 : pas de reflet
    void draw_card(int id, float cx, float cy, float s, float ry = 0, float rz = 0, float shine = -1, float alpha = 1) {
        ry = wrap_angle(ry);
        const CardTex& c = cards[id];
        if (std::fabs(ry) >= PI_F / 2) {
            quad3d(back, cx, cy, CW * s, CH * s, 0, ry > 0 ? ry - PI_F : ry + PI_F, rz, withA(WHITE, alpha));
            return;
        }
        float amt = shine >= 0 ? 1.0f : 0.0f, rain = c.pts >= 10 ? 1.0f : 0.0f;
        BeginShaderMode(foil);
        SetShaderValue(foil, u_phase, &shine, SHADER_UNIFORM_FLOAT);
        SetShaderValue(foil, u_amount, &amt, SHADER_UNIFORM_FLOAT);
        SetShaderValue(foil, u_rain, &rain, SHADER_UNIFORM_FLOAT);
        quad3d(c.tex, cx, cy, CW * s, CH * s, 0, ry, rz, withA(WHITE, alpha));
        EndShaderMode();
    }
    void draw_pack(int k, float cx, float cy, float s, float rz = 0, float alpha = 1, float ry = 0) {
        // corps (image à pleine hauteur) puis bandeau : même repère, donc jointifs
        quad3d(bodies[k], cx, cy, PW * s, PH * s, 0, ry, rz, withA(WHITE, alpha));
        float dy = -(PH - STRIP_H) / 2 * s;
        quad3d(tops[k], cx - std::sin(rz) * dy, cy + std::cos(rz) * dy, PW * s, STRIP_H * s, 0, ry, rz, withA(WHITE, alpha));
    }

    void rays(float cx, float cy, float t, Color c, float a, int n = 16, float len = 1500) {
        for (int i = 0; i < n; ++i) {
            float ang = i * 2 * PI_F / n + t * 0.22f, h = PI_F / n * 0.5f;
            DrawTriangle(Vector2{cx, cy}, Vector2{cx + std::cos(ang + h) * len, cy + std::sin(ang + h) * len},
                         Vector2{cx + std::cos(ang - h) * len, cy + std::sin(ang - h) * len}, withA(c, a));
        }
    }
    void badge(const std::string& s, float x, float y, float r, Color c, float k = 1) {
        if (k <= 0.01f) return;
        g.disc(x, y + r * 0.10f * k, r * k, withA(BLACK, 0.35f));
        g.disc(x, y, r * k, WHITE);
        g.disc_grad(x, y, r * 0.88f * k, scalec(c, 1.15f), scalec(c, 0.82f));
        fun(s, x, y, r * 1.35f * k, WHITE, 1, r * 1.6f * k, 0.5f, r * 0.05f);
    }
    void ribbon(const std::string& s, float x, float y, float size, Color bgc, Color fg, float a = 1, float align = 0.5f) {
        if (size < 2) return;
        TextStyle st;
        st.kind = F_FUN; st.size = size; st.color = fg; st.shadow = 0;
        float w = text_width(fonts, s, st) + size * 1.3f, h = size * 1.55f;
        float x0 = x - w * align;
        g.rrect(Rectangle{x0, y - h / 2 + size * 0.12f, w, h}, h / 2, withA(INK, a));
        g.rrect(Rectangle{x0, y - h / 2, w, h}, h / 2, withA(bgc, a));
        draw_text(fonts, s, x0 + w / 2, y, st, 0, 0.5f, a);
    }

    // barre de temps : se vide de droite à gauche, un ballon roule au bout
    void timer(float t, float a, float b, float y = 985) {
        if (t < a - 0.3f || t > b + 0.2f) return;
        float in = ease_out_back(clamp01((t - a + 0.3f) / 0.3f)) * (1 - clamp01((t - b) / 0.2f));
        float left = clamp01((b - t) / (b - a)), W = 980, H = 46, x0 = DW / 2 - W / 2;
        float sec = std::max(0.0f, b - t);
        Color c = sec <= 3 ? mixc(CRIMSON, SUN, 0.35f + 0.35f * std::sin(t * 14)) : SUN;
        g.rrect(Rectangle{x0 - 8, y - H / 2 - 8, W + 16, H + 16}, (H + 16) / 2, withA(INK, 0.92f * in));
        g.rrect(Rectangle{x0, y - H / 2, W, H}, H / 2, withA(WHITE, 0.16f * in));
        if (left > 0.01f)
            g.rrect_grad(Rectangle{x0, y - H / 2, std::max(H, W * left), H}, H / 2, withA(mixc(c, WHITE, 0.35f), in), withA(c, in));
        float bx = x0 + std::max(H / 2, W * left), r = 41;
        g.disc(bx, y + 5, r * in, withA(BLACK, 0.4f));
        if (const Texture2D* ball = icon("ball"))
            g.tex_center(*ball, bx, y, 2 * r * in, 2 * r * in, WHITE, -(1 - left) * W / r * RAD2DEG);
        if (sec > 0 && sec <= 3.0f) {
            float fr = sec - std::floor(sec), pop = 1 + 0.35f * fr;
            fun(num((int)std::ceil(sec)), DW / 2 + W / 2 + 105, y - 4, 120 * pop, SUN, in);
        }
    }

    void head(const std::string& a, const std::string& b, float t, float t0, float y = 92) {
        float k = ease_out_back(clamp01((t - t0) / 0.4f), 2.0f);
        TextStyle st;
        st.kind = F_FUN; st.size = 118;
        float wa = text_width(fonts, a, st), wb = text_width(fonts, b, st), gap = 30, x = DW / 2 - (wa + gap + wb) / 2;
        fun(a, x, y - (1 - k) * 160, 118, WHITE, clamp01(k), 0, 0.0f);
        fun(b, x + wa + gap, y - (1 - k) * 160, 118, SUN, clamp01(k), 0, 0.0f);
    }

    // ------------------------------------------------------------------ terrain
    Vector2 at_pitch(int i, float px, float py, float s) const { return {px + slots[i].x * s, py + slots[i].y * s}; }
    void draw_pitch(float px, float py, float s, float a) { g.tex(pitch, Rectangle{px, py, pitch.width * s, pitch.height * s}, withA(WHITE, a)); }

    void draw_position(const Block& b, float t) {                    // carte « poste »
        float out = smooth01((t - (b.t_pack - 0.25f)) / 0.25f);
        if (out >= 1) return;
        float k = ease_out_cubic(clamp01((t - b.t0 - 0.05f) / 0.5f)), a = 1 - out;
        float px = 70 - (1 - k) * 900 - out * 500, py = 100, s = 0.98f;
        draw_pitch(px, py, s, a);
        for (int i = (int)slots.size() - 1; i >= 0; --i) {
            Vector2 p = at_pitch(i, px, py, s);
            bool done = false;
            for (const auto& q : blocks) if (q.kind == Block::PICK && q.slot == i && q.num < b.num) done = true;
            bool me = i == b.slot;
            float sc = (me ? 0.165f + 0.014f * std::sin(t * 9) : 0.118f) * (0.82f + 0.3f * slots[i].y / 900);
            float y = p.y - CH * sc * 0.45f, w = CW * sc, h = CH * sc;
            g.disc(p.x, p.y + 4, 30, withA(BLACK, 0.22f * a));
            if (me) g.glow_at(p.x, y, h * 1.5f, withA(SUN, 0.95f * a));
            quad3d(back, p.x, y, w, h, 0, me ? std::sin(t * 3) * 0.35f : 0, 0,
                   withA(done || me ? WHITE : rgba(150, 160, 180), (done || me ? 1.0f : 0.66f) * a));
            if (done) {
                float cx = p.x + w * 0.42f, cy = y - h * 0.42f;
                g.disc(cx, cy, 21, withA(WHITE, a));
                g.disc(cx, cy, 17, withA(rgba(20, 180, 80), a));
                DrawLineEx(Vector2{cx - 8, cy}, Vector2{cx - 2, cy + 7}, 5, withA(WHITE, a));
                DrawLineEx(Vector2{cx - 2, cy + 7}, Vector2{cx + 9, cy - 7}, 5, withA(WHITE, a));
            }
        }
        float x = 1480 + (1 - k) * 700 + out * 500;
        ribbon("PICK " + num(b.num) + " / " + num(b.total), x, 300, 54, WHITE, INK, a);
        float kp = ease_out_back(clamp01((t - b.t0 - 0.35f) / 0.4f), 2.2f);
        fun(upper(b.title), x, 470, 150 * kp, SUN, a, 800 * kp);
        float kl = a * clamp01((t - b.t0 - 0.7f) / 0.3f);
        if (b.avg > 0) ribbon("AVERAGE TEAM SO FAR: " + num(b.avg) + " PTS", x, 640, 40, INK, WHITE, kl);
        else fun("ADD UP YOUR POINTS!", x, 640, 62, WHITE, kl, 760);
    }

    // ------------------------------------------------------------------ pochettes
    const Opening* opening_of(const Block& b, int slot) const {
        for (const auto& o : b.open) if (o.slot == slot) return &o;
        return nullptr;
    }
    int best_slot(const Block& b) const {
        int bi = 0;
        for (int i = 1; i < (int)b.open.size(); ++i)
            if (cards[opening_of(b, i)->card].pts > cards[opening_of(b, bi)->card].pts) bi = i;
        return bi;
    }

    void draw_row(const Block& b, float t) {
        float sum = smooth01((t - b.t_sum) / 0.35f);
        int bi = best_slot(b);
        float leave = smooth01((t - (b.t1 - 0.3f)) / 0.3f);
        for (int i = 0; i < 5; ++i) {
            const Opening* o = opening_of(b, i);
            Vector2 p = slot_pos(i);
            float k = ease_out_back(clamp01((t - b.t_pack - i * 0.13f) / 0.42f), 1.5f);
            p.y += (1 - k) * 900 + leave * 1000 - sum * 14;
            bool busy = t >= o->t0 && t < o->t1;
            float wob = t > b.t_count && t < b.t_open ? std::sin(t * 5 + i * 1.3f) : 0;
            if (!busy) {
                if (t >= o->t1) {
                    float s = SLOT_S * (1 + (i == bi ? 0.07f : 0.0f) * sum);
                    shadow(p.x, p.y, CW * s, CH * s, 1);
                    float sh = std::fmod(t * 0.5f + i * 0.17f, 2.2f);
                    draw_card(o->card, p.x, p.y, s, std::sin(t * 1.4f + i) * 0.10f * sum, 0, sh);
                } else {
                    shadow(p.x, p.y, PW * SLOT_S, PH * SLOT_S, 0.9f);
                    draw_pack(i, p.x, p.y + wob * 7, SLOT_S, wob * 0.025f, 1, std::sin(t * 2 + i) * 0.16f);
                }
            }
            float kb = ease_out_back(clamp01((t - b.t_pack - 0.3f - i * 0.13f) / 0.35f), 2.2f);
            float by = p.y + 258 + wob * 4;
            if (sum <= 0) badge(num(i + 1), p.x, by, 44, CRIMSON, kb);
            else {
                float ks = ease_out_back(clamp01((t - b.t_sum - i * 0.08f) / 0.35f), 2.0f);
                ribbon("+" + num(cards[o->card].pts) + (cards[o->card].pts == 1 ? " PT" : " PTS"), p.x, by + 14, 54 * ks, i == bi ? SUN : WHITE, INK);
                if (i == bi) if (const Texture2D* cr = icon("crown"))
                    g.tex_center(*cr, p.x, p.y - CH * SLOT_S * 0.5f - 34 - 8 * std::sin(t * 5), 128 * ks, 104 * ks, WHITE);
            }
        }
    }

    // pochette (couleur k) ouverte au centre ; from = position de départ / d'arrivée
    void draw_opening(const Opening& o, int k, Vector2 from, float t, const std::string& left, float back_s = SLOT_S) {
        if (t < o.t0 || t >= o.t1) return;
        const CardTex& c = cards[o.card];
        float shake_len = o.last ? SHAKE_LAST : SHAKE;
        float z = ease_in_out(clamp01((t - o.t0) / ZOOM));
        float ret = ease_in_out(clamp01((t - (o.t1 - BACK)) / BACK));
        float dim = z * (1 - ret);
        Rectangle all{-60, -60, DW + 120, DH + 120};
        g.rect(all, withA(rgba(6, 5, 18), 0.80f * dim));
        Vector2 mid{DW / 2, 540};
        float tear = o.tear(), u = t - tear;
        float big = 1.14f;
        if (u < 0) {                                                     // zoom + secousses de plus en plus fortes
            float q = clamp01((t - o.t0 - ZOOM) / shake_len);
            if (q > 0) rays(mid.x, mid.y, t * 2, c.glow, 0.10f * q);
            float amp = q * (o.last ? 0.065f : 0.045f), rz = std::sin(t * 46) * amp;
            float s = lerpf(back_s, big, z) * (1 + 0.05f * q);
            Vector2 p{lerpf(from.x, mid.x, z) + std::sin(t * 61) * 10 * q, lerpf(from.y, mid.y, z)};
            if (q > 0) g.glow_at(p.x, p.y - PH * s * 0.40f, 420 * q, withA(c.glow, 0.85f * q));
            draw_pack(k, p.x, p.y, s, rz);
            return;
        }
        float fl = clamp01((t - o.flip()) / FLIP);
        float burst = std::exp(-u * 2.2f);
        rays(mid.x, mid.y, t * 1.6f, c.glow, (0.13f + 0.20f * burst) * (1 - ret));
        g.glow_at(mid.x, mid.y, 900, withA(c.glow, (0.35f + 0.5f * burst) * (1 - ret)));
        float rise = ease_out_cubic(clamp01(u / RISE));
        float s = lerpf(lerpf(0.86f, 1.10f, rise), back_s, ret) * (1 + 0.10f * std::sin(fl * PI_F));
        Vector2 p{lerpf(mid.x, from.x, ret), lerpf(lerpf(mid.y + 70, mid.y - 10, rise), from.y, ret)};
        float ry = fl < 1 ? PI_F * (1 - ease_in_out(fl)) : std::sin((t - o.flip() - FLIP) * 2.2f) * 0.16f * (1 - ret);
        float hold = t - o.shown();
        shadow(p.x, p.y, CW * s, CH * s, rise);
        draw_card(o.card, p.x, p.y, s, ry, 0, hold > 0 ? hold * 1.25f - 0.15f : -1);
        // corps de la pochette qui tombe devant la carte, bandeau arraché qui s'envole
        float v = std::max(0.0f, u - 0.05f);
        if (v < 0.75f) quad3d(bodies[k], mid.x - v * 60, mid.y + v * 300 + v * v * 2600, PW * big, PH * big, 0, 0, -v * 0.35f, WHITE);
        if (u < 0.9f)
            quad3d(tops[k], mid.x + u * 1300, mid.y - (PH - STRIP_H) / 2 * big - u * 900 + u * u * 1900, PW * big, STRIP_H * big, u * 6, u * 5, u * 3, WHITE);
        if (hold > 0) {
            float a = 1 - ret, kp = ease_out_back(clamp01(hold / 0.3f), 2.4f);
            fun("+" + num(c.pts), 1600, 470, 330 * kp, c.pts >= 8 ? SUN : WHITE, a, 470 * kp);
            fun(c.pts == 1 ? "POINT" : "POINTS", 1600, 660, 92 * kp, WHITE, a);
            if (!left.empty()) {
                fun("PACK", 320, 400, 92 * kp, WHITE, a);
                fun(left, 320, 570, 300 * kp, WHITE, a);
            }
            float w = clamp01(1 - hold / 0.16f);
            if (w > 0) g.rect(all, withA(WHITE, 0.75f * w));
        }
    }

    std::string next_title(const Block& b) const {
        for (size_t i = 0; i < blocks.size(); ++i)
            if (&blocks[i] == &b) {
                if (i + 1 >= blocks.size()) return "THE PERFECT TEAM";
                const Block& n = blocks[i + 1];
                return n.kind == Block::PICK ? upper(n.title) : n.kind == Block::SWAP ? "KEEP OR SWAP?" : "BONUS QUESTION";
            }
        return "";
    }
    void draw_pick(const Block& b, float t) {
        if (t < b.t_pack) { draw_position(b, t); return; }
        if (t >= b.t_sum) head("ADD YOUR", "POINTS!", t, b.t_sum);
        else if (t < b.t_open) head("PICK A", "PACK!", t, b.t_pack);
        else head("REVEAL YOUR", "PLAYER!", t, b.t_open);
        draw_row(b, t);
        if (t < b.t_sum)
            ribbon((b.code == "COACH" ? std::string("MANAGER") : b.code) + "  " + num(b.num) + "/" + num(b.total), 60, 92, 44, WHITE, INK, 1, 0.0f);
        else {
            float k = ease_out_back(clamp01((t - b.t_sum - 0.9f) / 0.4f), 1.6f);
            ribbon("NEXT: " + next_title(b), DW / 2, 965 + (1 - k) * 200, 60, INK, WHITE);
        }
        for (const auto& o : b.open) draw_opening(o, o.slot, slot_pos(o.slot), t, num(o.slot + 1));
    }

    void draw_swap(const Block& b, float t) {
        float k1 = ease_out_back(clamp01((t - b.t0 - 0.15f) / 0.45f), 1.5f), k2 = ease_out_back(clamp01((t - b.t0 - 0.45f) / 0.45f), 1.5f);
        const Opening& o = b.open[0];
        float out = smooth01((t - (b.t1 - 0.3f)) / 0.3f), S = 0.66f;
        Vector2 L{560, 560 + (1 - k1) * 900 + out * 900}, R{1360, 560 + (1 - k2) * 900 + out * 900};
        if (t < b.t_sum) head("KEEP OR", "SWAP?", t, b.t0); else head("DID YOU", "SWAP?", t, b.t_sum);
        shadow(L.x, L.y, CW * S, CH * S, 1);
        quad3d(back, L.x, L.y, CW * S, CH * S, 0, std::sin(t * 1.8f) * 0.22f, 0, WHITE);
        ribbon("YOUR LAST PLAYER", L.x, L.y - 10, 46, WHITE, INK);
        float bob = t < b.t_open ? std::sin(t * 5) : 0;
        if (t < o.t0) { shadow(R.x, R.y, PW * S, PH * S, 1); draw_pack(5, R.x, R.y + bob * 10, S, bob * 0.03f, 1, std::sin(t * 2.1f) * 0.2f); }
        if (t >= o.t1) { shadow(R.x, R.y, CW * S, CH * S, 1); draw_card(b.card, R.x, R.y, S, std::sin(t * 1.6f) * 0.12f, 0, std::fmod(t * 0.6f, 2.0f)); }
        // double flèche
        float ka = ease_out_back(clamp01((t - b.t0 - 0.7f) / 0.35f), 2.0f), ax = DW / 2, ay = 560;
        for (int d = -1; d <= 1 && ka > 0.05f; d += 2) {
            float y = ay + d * 50, w = 92 * ka, off = d * 8 * std::sin(t * 6);
            for (int layer = 0; layer < 2; ++layer) {
                float e = layer ? 0.0f : 8.0f;
                Color c = layer ? (d > 0 ? SUN : WHITE) : INK;
                float x0 = ax - d * w + off, x1 = ax + d * w * 0.25f + off, x2 = ax + d * (w + e * 1.7f) + off;
                float xa = std::min(x0 - d * e, x1), xb = std::max(x0 - d * e, x1);
                g.rect(Rectangle{xa, y - 17 - e, xb - xa, 34 + 2 * e}, c);
                Vector2 A{x1 - d * e, y - 44 - e * 2}, B{x1 - d * e, y + 44 + e * 2}, C{x2, y};
                DrawTriangle(A, B, C, c);
                DrawTriangle(B, A, C, c);
            }
        }
        if (t < b.t_open || t >= b.t_sum) {
            ribbon("KEEP", L.x, L.y + 290, 62 * clamp01(k1), rgba(20, 170, 84), WHITE);
            ribbon("SWAP", R.x, R.y + 290, 62 * clamp01(k2), CRIMSON, WHITE);
        }
        if (t >= b.t_sum) {
            float ks = ease_out_back(clamp01((t - b.t_sum) / 0.35f), 2.0f);
            fun("REPLACE HIS POINTS WITH " + num(cards[b.card].pts), DW / 2, 990, 70 * ks, SUN, 1 - out);
        }
        draw_opening(o, 5, R, t, "", S);
    }

    void draw_quiz(const Block& b, float t) {
        float k = ease_out_cubic(clamp01((t - b.t0 - 0.1f) / 0.45f)), out = smooth01((t - (b.t1 - 0.3f)) / 0.3f);
        bool rev = t >= b.t_open;
        head("BONUS", "QUESTION!", t, b.t0);
        Rectangle box{210 - (1 - k) * 900 - out * 900, 200, 700, 740};
        g.rrect(Rectangle{box.x + 8, box.y + 14, box.width, box.height}, 44, withA(BLACK, 0.35f));
        g.rrect(box, 44, WHITE);
        g.rrect_grad(Rectangle{box.x + 12, box.y + 12, box.width - 24, box.height - 24}, 34, rgba(86, 110, 255), rgba(28, 20, 110));
        float rk = rev ? clamp01((t - b.t_open) / 0.3f) : 0, w = box.width - 40, h = w * b.photo.height / std::max(1, b.photo.width);
        Rectangle pr{box.x + (box.width - w) / 2, box.y + box.height - 12 - h, w, h};
        g.glow_at(box.x + box.width / 2, box.y + 360, 330, withA(WHITE, 0.45f));
        if (rk < 1) g.tex(b.mask, pr, rgba(8, 8, 24));
        if (rk > 0) g.tex(b.photo, pr, withA(WHITE, rk));
        g.rrect_line(box, 44, 6, WHITE);
        if (!rev) fun("?", box.x + box.width / 2, box.y + 330, 300 * (1 + 0.05f * std::sin(t * 5)), WHITE, 0.95f);
        fun("WHO IS HE?", 1390 + (1 - k) * 900 + out * 900, 262, 92, WHITE);
        for (int i = 0; i < (int)b.names.size(); ++i) {
            float ka = ease_out_back(clamp01((t - b.t0 - 0.7f - i * 0.15f) / 0.35f), 1.6f);
            bool good = i == b.answer;
            float x = 1040 + (1 - ka) * 900 + out * 900, y = 350 + i * 140, s = rev && good ? 1.02f + 0.02f * std::sin((t - b.t_open) * 8) : 1;
            Rectangle r{x - 350 * (s - 1), y - 54 * (s - 1), 700 * s, 112 * s};
            g.rrect(Rectangle{r.x, r.y + 9, r.width, r.height}, 56, INK);
            g.rrect(r, 56, rev ? (good ? rgba(22, 190, 88) : rgba(70, 66, 96)) : WHITE);
            badge(std::string(1, (char)('A' + i)), x + 64, y + 56, 42, rev && good ? rgba(16, 130, 60) : CRIMSON);
            TextStyle st;
            st.kind = F_FUN; st.size = 64; st.shadow = 0; st.color = rev ? (good ? WHITE : rgba(170, 166, 190)) : INK;
            draw_text(fonts, upper(b.names[i]), x + 140, y + 56, st, 520, 0.0f);
        }
        if (rev) {
            float kp = ease_out_back(clamp01((t - b.t_open - 0.1f) / 0.4f), 2.0f);
            fun("CORRECT? +" + num(b.pts) + " POINTS!", 1390, 985, 78 * kp, SUN, 1 - out);
        } else ribbon("WORTH " + num(b.pts) + " POINTS", 60, 92, 44, WHITE, INK, 1, 0.0f);
    }

    // ------------------------------------------------------------------ intro / fin
    void draw_intro(float t) {
        float out = smooth01((t - (intro_t1 - 0.35f)) / 0.35f);
        float in = ease_out_back(clamp01((t + 0.25f) / 0.45f), 1.5f);       // lisible dès la 1re image
        int n = std::min(5, (int)stars.size());                              // éventail de stars à droite, pochette devant
        for (int i = 0; i < n; ++i) {
            int j = i < n / 2 ? i : n - 1 - (i - n / 2);                      // les bords d'abord, la star du milieu au-dessus
            float k = ease_out_back(clamp01((t + 0.35f - i * 0.10f) / 0.5f), 1.4f);
            float a = (j - (n - 1) * 0.5f) * 0.205f * k, R = 980, cx = 1450 + out * 900, cy = 1410;
            static const int rank[5] = {3, 1, 0, 2, 4};
            draw_card(stars[rank[j] % n], cx + std::sin(a) * R, cy - std::cos(a) * R + (1 - k) * 300, 0.60f, std::sin(t * 1.3f + j) * 0.10f, a,
                      std::fmod(t * 0.6f + j * 0.3f, 2.0f));
        }
        float kp = ease_out_back(clamp01((t + 0.1f) / 0.5f), 1.6f);
        draw_pack(2, 1450 + out * 900, 850 + (1 - kp) * 700 + std::sin(t * 3) * 10, 0.60f, std::sin(t * 2.4f) * 0.05f, 1, std::sin(t * 1.7f) * 0.25f);
        float x = 490 - out * 1200;
        fun(upper(cfg.str("title1", "Build your")), x, 175 - (1 - in) * 60, 160, WHITE, 1, 800);
        fun(upper(cfg.str("title2", "dream team")), x, 335 - (1 - in) * 60, 176, SUN, 1, 840);
        const std::string steps[3] = {"PICK A PACK", "ADD UP YOUR POINTS", "REACH " + num(goal) + " = TOP " + num(pct) + "%"};
        for (int i = 0; i < 3; ++i) {
            float k = ease_out_back(clamp01((t - 1.5f - i * 1.35f) / 0.4f), 1.7f);
            if (k <= 0) continue;
            float y = 560 + i * 150;
            Rectangle r{x - 420 - (1 - k) * 900, y - 58, 840, 116};
            g.rrect(Rectangle{r.x, r.y + 9, r.width, r.height}, 58, INK);
            g.rrect(r, 58, i == 2 ? SUN : WHITE);
            badge(num(i + 1), r.x + 64, y, 44, CRIMSON);
            TextStyle st;
            st.kind = F_FUN; st.size = 66; st.color = INK; st.shadow = 0;
            draw_text(fonts, steps[i], r.x + 135, y, st, 700, 0.0f);
        }
    }

    void draw_best(float t) {                                        // équipe parfaite : la meilleure carte de chaque poste
        float a = t - best_t0, out = smooth01((t - (best_t1 - 0.3f)) / 0.3f);
        float s = 1.04f, px = DW / 2 - 500 * s + out * 1500, py = 136 + (1 - ease_out_cubic(clamp01(a / 0.5f))) * 900;
        draw_pitch(px, py, s, 1);
        std::vector<std::pair<int, int>> xi;                          // poste, carte
        for (const auto& b : blocks)
            if (b.kind == Block::PICK && b.slot >= 0) xi.push_back({b.slot, opening_of(b, best_slot(b))->card});
        std::stable_sort(xi.begin(), xi.end(), [&](const std::pair<int, int>& u, const std::pair<int, int>& v) { return slots[u.first].y < slots[v.first].y; });
        std::vector<int> bench;                                       // remplaçants et entraîneur : comptent aussi dans le total
        for (const auto& b : blocks)
            if (b.kind == Block::PICK && b.slot < 0) bench.push_back(opening_of(b, best_slot(b))->card);
        int sum = 0;
        for (int n = 0; n < (int)bench.size(); ++n) {
            float k = clamp01((a - 1.0f - (xi.size() + n) * 0.55f) / 0.4f);
            if (k <= 0) continue;
            sum += cards[bench[n]].pts;
            float e = ease_out_back(k, 1.6f), x = 120 + (n % 2) * 200 - out * 700, y = 700 + (n / 2) * 236, sc = 0.235f * e;
            shadow(x, y, CW * sc, CH * sc, e);
            draw_card(bench[n], x, y, sc, (1 - std::min(1.0f, e)) * 2.6f, (n % 2 ? 0.05f : -0.05f), std::fmod(t * 0.5f + n * 0.3f, 2.0f));
        }
        if (!bench.empty()) ribbon("BENCH", 220 - out * 700, 540, 46, WHITE, INK, clamp01((a - 1.0f - xi.size() * 0.55f) / 0.3f));
        for (int n = 0; n < (int)xi.size(); ++n) {                    // dessinées du fond vers l'avant, posées du gardien aux attaquants
            int order = (int)xi.size() - 1 - n;
            float k = clamp01((a - 1.0f - order * 0.55f) / 0.4f);
            if (k <= 0) continue;
            sum += cards[xi[n].second].pts;
            Vector2 p = at_pitch(xi[n].first, px, py, s);
            float e = ease_out_cubic(k), sc = lerpf(0.75f, 0.250f * (0.88f + 0.22f * slots[xi[n].first].y / 900), e);
            g.disc(p.x, p.y + 6, 46 * e, withA(BLACK, 0.3f));
            draw_card(xi[n].second, p.x, p.y - CH * sc * 0.36f - (1 - e) * 260, sc, (1 - e) * 2.6f, 0, std::fmod(t * 0.5f + n * 0.2f, 2.0f));
        }
        float kh = ease_out_back(clamp01(a / 0.45f), 1.8f);
        fun("THE PERFECT", 222 - out * 700 - (1 - kh) * 500, 190, 120, WHITE, 1, 390);
        fun("TEAM", 222 - out * 700 - (1 - kh) * 500, 320, 170, SUN, 1, 390);
        fun(num(sum), 1690 + out * 700, 480, 230, SUN, clamp01(a / 0.5f), 400);
        fun("POINTS", 1690 + out * 700, 630, 84, WHITE, clamp01(a / 0.5f));
        fun("DID YOU PICK", 1690 + out * 700, 790, 62, WHITE, clamp01((a - 1) / 0.4f), 380);
        fun("ANY OF THEM?", 1690 + out * 700, 866, 62, SUN, clamp01((a - 1) / 0.4f), 380);
    }

    void draw_outro(float t) {
        float a = t - outro_t0;
        head("WHAT'S YOUR", "TOTAL?", t, outro_t0, 100);
        const Color cols[5] = {rgba(130, 134, 160), rgba(40, 150, 255), rgba(24, 190, 96), rgba(255, 160, 30), rgba(236, 34, 58)};
        for (int i = 0; i < (int)tiers.size(); ++i) {
            float k = ease_out_back(clamp01((a - 0.25f - i * 0.45f) / 0.4f), 1.5f);
            if (k <= 0) continue;
            bool top = i == (int)tiers.size() - 1;
            float y = 270 + i * 124, w = 1180 + (top ? 70 + 14 * std::sin(a * 5) : 0);
            Rectangle r{DW / 2 - w / 2 + (1 - k) * (i % 2 ? 1500 : -1500), y - 51, w, 102};
            g.rrect(Rectangle{r.x, r.y + 9, r.width, r.height}, 51, INK);
            g.rrect(r, 51, WHITE);
            g.rrect(Rectangle{r.x + 8, r.y + 8, 380, 86}, 43, cols[std::min(i, 4)]);
            fun(tiers[i].first, r.x + 198, y, 62, WHITE, 1, 340, 0.5f, 4);
            TextStyle st;
            st.kind = F_FUN; st.size = 70; st.color = INK; st.shadow = 0;
            draw_text(fonts, tiers[i].second, r.x + 440, y, st, 520, 0.0f);
            if (top) ribbon("TOP " + num(pct) + "%", r.x + r.width - 40, y, 44, SUN, INK, 1, 1.0f);
        }
        float kc = ease_out_back(clamp01((a - 3.4f) / 0.4f), 2.0f);
        fun("COMMENT YOUR TOTAL!", DW / 2, 965, 104 * kc * (1 + 0.025f * std::sin(a * 6)), SUN);
    }

    int bg_at(float t) const {
        if (t < intro_t1) return 1;
        if (const Block* b = current(t)) return b->bg;
        return t < outro_t0 ? 3 : 4;
    }

    void draw_world(AnimContext& ctx) override {
        float t = (float)ctx.time;
        g.tex(bgs[bg_at(t)], Rectangle{-30, -17, DW + 60, DH + 34}, WHITE);
        rays(DW / 2, DH * 0.52f, t, WHITE, 0.045f);
        if (t < intro_t1) draw_intro(t);
        else if (const Block* b = current(t)) {
            if (b->kind == Block::PICK) draw_pick(*b, t);
            else if (b->kind == Block::SWAP) draw_swap(*b, t);
            else draw_quiz(*b, t);
            timer(t, b->t_count, b->t_open);
        } else if (t < outro_t0) draw_best(t);
        else draw_outro(t);
    }

    void wipe(float t, float cut) {                                  // volet coloré entre deux manches
        float u = (t - cut) / 0.28f;
        if (u < -1 || u > 1) return;
        float x = u * (DW + 700);
        Color c = mixc(SUN, WHITE, 0.15f);
        Vector2 a{x - 350, 0}, b{x - 650, DH}, d{x + DW + 650, 0}, e{x + DW + 350, DH};
        DrawTriangle(a, b, d, c);
        DrawTriangle(d, b, e, c);
    }
    void draw_hud(AnimContext& ctx) override {
        float t = (float)ctx.time;
        wipe(t, intro_t1);
        for (const auto& b : blocks) wipe(t, b.t1);
        wipe(t, outro_t0);
    }

    void shutdown(AnimContext& ctx) override {
        for (auto& c : cards) if (c.tex.id) UnloadTexture(c.tex);
        for (auto& b : blocks) {
            if (b.photo.id) UnloadTexture(b.photo);
            if (b.mask.id) UnloadTexture(b.mask);
        }
        for (int k = 0; k < 6; ++k) { UnloadTexture(tops[k]); UnloadTexture(bodies[k]); UnloadTexture(bgs[k]); }
        UnloadTexture(back);
        UnloadTexture(pitch);
        UnloadShader(foil);
        FootballScene::shutdown(ctx);
    }
};

}  // namespace

Scene* make_build_scene() { return new BuildScene(); }
