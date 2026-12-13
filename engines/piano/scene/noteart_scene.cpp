// ============================================================================
//  noteart_scene.cpp — Style "noteart" : des images en pixels faites de notes défilent en perspective et
//  s'écrasent sur un piano 3D de 88 touches. La scène est générique : tout le contenu vient du « rouleau »
//  roll_<i>.png (1 colonne = 1 pixel-note, 1 ligne = 1 pas) et de scroll.txt (position du rouleau, 240 Hz),
//  écrits par noteart_prepare.py. Un nouveau concept ne demande donc aucune modification ici.
//
//  Repère : x = colonnes (0 au centre), y = hauteur, s = distance au-delà de la ligne de frappe (s > 0 au loin).
//  Projection à point de fuite décalé (aucun basculement de caméra : le piano reste bien droit).
// ============================================================================
#include "piano_common.h"
#include "rlgl.h"
#include <sstream>

// Rouleau : pixels nets et anticrénelés de près, mipmaps au loin, fines séparations entre les notes
static const char* ROLL_FS = R"(#version 330
in vec2 fragTexCoord;      // (colonne, ligne) du rouleau
in vec4 fragColor;         // r : intensité, g : séparations, b : fondu au loin, a : opacité
out vec4 finalColor;
uniform sampler2D texture0;
uniform vec2 rollSize;
uniform float pos;         // ligne du rouleau sur la ligne de frappe
uniform float farRows;
void main() {
    vec2 p = fragTexCoord;
    if (p.x < 0.0 || p.y < 0.0 || p.x > rollSize.x || p.y > rollSize.y) discard;
    vec2 dx = dFdx(p), dy = dFdy(p);
    vec2 fw = max(abs(dx) + abs(dy), vec2(1e-4));
    vec2 base = floor(p + 0.5);
    vec2 q = base + clamp((p - base) / min(fw, vec2(1.0)), -0.5, 0.5);
    vec4 c = textureGrad(texture0, q / rollSize, dx / rollSize, dy / rollSize);
    float near = 1.0 - smoothstep(0.10, 0.34, fw.x);
    float ex = abs(fract(p.x) - 0.5) * 2.0;
    float gap = 1.0 - 0.38 * fragColor.g * near * smoothstep(0.74, 0.98, ex);
    float shine = 1.0 + 0.10 * near * fragColor.g * (1.0 - smoothstep(0.0, 0.5, abs(fract(p.x) - 0.32)));
    float s = p.y - pos;
    float fade = mix(1.0, 1.0 - smoothstep(farRows * 0.35, farRows, s), fragColor.b);
    float a = fragColor.a * fade;
    finalColor = vec4(min(c.rgb * gap * shine * fragColor.r, vec3(c.a)) * a, c.a * a);
}
)";

struct ArtSpark { float x, y, vx, vy, life, max_life, size; Color col; };
struct ArtFlake { float x, y, r, speed, sway, phase, a; int tone; };

class NoteArtScene : public Scene {
    int SS = 2;                                  // suréchantillonnage du monde 3D (arêtes du piano bien lisses)
    Settings cfg;
    std::string dir;                             // dossier des données ; <dir>/thumb = mini-scène de la miniature
    float W = 1080, H = 1920, duration = 25;
    float cols = 132, half = 66;
    // ambiance (scene.txt : particles, sky0 -> sky1 du début à la fin, glow)
    enum Parts { NONE, SNOW, STARS, BUBBLES, EMBERS, FIREFLIES, CONFETTI, PETALS } parts = NONE;
    Color sky0{9, 14, 34, 255}, sky1{9, 14, 34, 255}, halo{60, 90, 190, 255};
    float finale_t = 1e9f, text_t = 1e9f;
    // caméra : D = recul, camH = hauteur, F = focale (px), yh = ligne d'horizon (px)
    float D = 150, camH = 118, F = 1190, yh = 330;
    float key_len = 30, farRows = 700;
    float stretch = 1.30f;                       // longueur d'une ligne du rouleau (compense l'écrasement de la perspective)

    // rouleau découpé en morceaux de PART lignes (taille maximale des textures)
    static constexpr int PART = 8000;
    std::vector<Image> rolls;
    std::vector<Texture2D> roll_texs;
    struct Fx { float t0, t1; bool storm; };     // sinon : turbo
    std::vector<Fx> fxs;
    bool portrait = true;
    Texture2D title{};
    bool has_title = false;
    Shader roll_fs{};
    int loc_size = -1, loc_pos = -1, loc_far = -1;
    RenderTexture2D world{};
    std::vector<float> scroll;
    struct Beat { float t, k; };
    std::vector<Beat> beats;
    size_t next_beat = 0;
    std::vector<ArtSpark> sparks;
    std::vector<ArtFlake> flakes;
    float press[128] = {0};                      // enfoncement lissé des touches (0..1)
    Color tint[128];
    Keyboard kb;
    Gfx g;

    float pos_at(float t) const {
        if (scroll.empty()) return 0;
        float f = std::max(0.0f, t * 240.0f);
        size_t i = std::min((size_t)f, scroll.size() - 1), j = std::min(i + 1, scroll.size() - 1);
        return scroll[i] + (scroll[j] - scroll[i]) * (f - (float)i);
    }
    float sx(float x, float s = 0) const { return W / 2 + F * x / (D + s); }
    float sy(float y, float s = 0) const { return yh + F * (camH - y) / (D + s); }
    float beat_pulse(float t, float tau) const {
        float v = 0;
        for (const auto& b : beats) {
            if (b.t > t) break;
            v = std::max(v * 0.0f, b.k * std::exp(-(t - b.t) / tau));
        }
        return v;
    }

    // couleur du rouleau sous une touche (moyenne des pixels allumés) ; renvoie la part allumée
    float sample(int p, float row, Color& out) const {
        int x0 = (int)std::floor(kb.x[p]), x1 = std::max(x0 + 1, (int)std::floor(kb.x[p] + kb.w[p]));
        int n = 0, lit = 0, r = 0, gg = 0, b = 0;
        for (int y = (int)row; y < (int)row + 2; ++y)
            for (int x = x0; x < x1; ++x) {
                if (x < 0 || x >= (int)cols || y < 0 || y / PART >= (int)rolls.size()) continue;
                const Image& im = rolls[y / PART];
                if (y % PART >= im.height) continue;
                n++;
                Color c = ((const Color*)im.data)[(y % PART) * im.width + x];
                if (c.a < 128) continue;
                lit++; r += c.r; gg += c.g; b += c.b;
            }
        if (!lit) return 0;
        out = Color{(unsigned char)(r / lit), (unsigned char)(gg / lit), (unsigned char)(b / lit), 255};
        return (float)lit / n;
    }

public:
    explicit NoteArtScene(std::string d) : dir(std::move(d)) {}
    void init(AnimContext& ctx) override {
        W = (float)ctx.width; H = (float)ctx.height;
        cfg.load(dir + "/scene.txt");
        duration = cfg.num("duration", duration);
        cols = cfg.num("cols", cols);
        half = cols / 2;
        {
            static const char* names[] = {"none", "snow", "stars", "bubbles", "embers", "fireflies", "confetti", "petals"};
            std::string k = cfg.str("particles", "none");
            for (int i = 0; i < 8; ++i) if (k == names[i]) parts = (Parts)i;
            auto col = [&](const char* key, Color d) {
                std::istringstream in(cfg.str(key, ""));
                int r, gg, b;
                return (in >> r >> gg >> b) ? Color{(unsigned char)r, (unsigned char)gg, (unsigned char)b, 255} : d;
            };
            sky0 = col("sky0", sky0); sky1 = col("sky1", sky0); halo = col("glow", halo);
        }
        finale_t = cfg.num("finale_t", finale_t);
        text_t = cfg.num("text_t", text_t);
        kb.lo = cfg.integer("key_lo", 21);
        kb.hi = cfg.integer("key_hi", 108);
        portrait = cfg.str("layout", "portrait") != "landscape";
        D = cfg.num("cam_d", D);
        camH = cfg.num("cam_h", camH);
        F = cfg.num("cam_f", F);
        yh = cfg.num("horizon", yh);
        key_len = cfg.num("key_len", key_len);
        stretch = cfg.num("stretch", stretch);
        farRows = cfg.num("far_rows", farRows);
        kb.layout(cols, 0, key_len, 1);           // abscisses des touches en colonnes du rouleau

        for (int i = 0; i < cfg.integer("roll_parts", 1); ++i) {
            Image im = LoadImage((dir + "/roll_" + std::to_string(i) + ".png").c_str());
            ImageFormat(&im, PIXELFORMAT_UNCOMPRESSED_R8G8B8A8);
            Texture2D t = LoadTextureFromImage(im);
            GenTextureMipmaps(&t);
            SetTextureFilter(t, TEXTURE_FILTER_TRILINEAR);
            SetTextureFilter(t, TEXTURE_FILTER_ANISOTROPIC_8X);
            SetTextureWrap(t, TEXTURE_WRAP_CLAMP);
            rolls.push_back(im);
            roll_texs.push_back(t);
        }
        {
            std::ifstream in(dir + "/fx.txt");
            Fx f;
            std::string kind;
            while (in >> f.t0 >> f.t1 >> kind) { f.storm = kind == "storm"; fxs.push_back(f); }
        }
        title = load_tex_opt(dir + "/title.png", has_title);
        {
            std::ifstream in(dir + "/scroll.txt");
            float v;
            while (in >> v) scroll.push_back(v);
        }
        {
            std::ifstream in(dir + "/beats.txt");
            Beat b;
            while (in >> b.t >> b.k) beats.push_back(b);
        }
        roll_fs = LoadShaderFromMemory(nullptr, ROLL_FS);
        loc_size = GetShaderLocation(roll_fs, "rollSize");
        loc_pos = GetShaderLocation(roll_fs, "pos");
        loc_far = GetShaderLocation(roll_fs, "farRows");
        SetShaderValue(roll_fs, loc_far, &farRows, SHADER_UNIFORM_FLOAT);
        SS = std::max(1, cfg.integer("ss", SS));
        world = LoadRenderTexture((int)W * SS, (int)H * SS);
        SetTextureFilter(world.texture, TEXTURE_FILTER_BILINEAR);
        g.init(W, H);
        g.spreads = {1.0f, 2.4f, 5.0f};
        for (auto& c : tint) c = WHITE;
        for (int i = 0; i < 190; ++i) {
            float z = ctx.randf(0, 1);
            flakes.push_back({ctx.randf(0, W), ctx.randf(0, H), 1.2f + 4.2f * z * z, 45 + 150 * z, ctx.randf(8, 34),
                              ctx.randf(0, 6.28f), 0.20f + 0.55f * z, i % 5});
        }
        step_keys(0, 1);                          // la première image est dessinée avant le premier update
    }

    void step_keys(float t, float k) {
        float row = pos_at(t);
        for (int p = kb.lo; p <= kb.hi; ++p) {
            Color c;
            float lit = sample(p, row, c);
            if (lit > 0.2f) {
                tint[p] = c;
                press[p] += (1 - press[p]) * std::min(1.0f, k * 1.6f);
            } else press[p] += (0 - press[p]) * std::min(1.0f, k * 0.55f);
        }
    }

    void burst(AnimContext& ctx, float x, float y, Color c, int n, float v, float life) {
        for (int i = 0; i < n && sparks.size() < 3500; ++i) {
            float a = ctx.randf(3.5f, 5.93f), sp = v * ctx.randf(0.35f, 1.0f);
            float l = life * ctx.randf(0.5f, 1.0f);
            sparks.push_back({x, y, std::cos(a) * sp * 0.75f, std::sin(a) * sp, l, l, ctx.randf(2.0f, 5.0f),
                              ctx.randf(0, 1) < 0.3f ? WHITE : mixc(c, WHITE, 0.2f)});
        }
    }

    void update(AnimContext& ctx, float dt) override {
        float t1 = (float)ctx.time + dt;
        step_keys(t1, dt * 30);
        while (next_beat < beats.size() && beats[next_beat].t < t1) {
            float k = beats[next_beat++].k;
            for (int p = kb.lo; p <= kb.hi; ++p)
                if (press[p] > 0.3f && ctx.randf(0, 1) < 0.45f)
                    burst(ctx, sx(kb.center(p) - half), sy(4), tint[p], 2 + (int)(4 * k), 420 + 420 * k, 0.55f + 0.35f * k);
        }
        if (t1 > finale_t)                        // final : pluie continue d'étincelles
            for (int p = kb.lo; p <= kb.hi; ++p)
                if (press[p] > 0.5f && ctx.randf(0, 1) < dt * 9)
                    burst(ctx, sx(kb.center(p) - half), sy(4), tint[p], 3, 950, 1.1f);
        float drag = std::exp(-dt * 1.5f);
        for (auto& s : sparks) {
            s.vx *= drag;
            s.vy = s.vy * drag + 900 * dt;
            s.x += s.vx * dt;
            s.y += s.vy * dt;
            s.life -= dt;
        }
        sparks.erase(std::remove_if(sparks.begin(), sparks.end(), [](const ArtSpark& s) { return s.life <= 0; }), sparks.end());
    }

    // ---------------------------------------------------------------- monde 3D
    void begin_world(const RenderTexture2D& rt) const {
        BeginTextureMode(rt);
        ClearBackground(BLANK);
        rlDrawRenderBatchActive();
        rlMatrixMode(RL_PROJECTION);
        rlPushMatrix();
        rlLoadIdentity();
        double n = 20, f = 2600, k = n / F;
        rlFrustum(-W / 2 * k, W / 2 * k, -(H - yh) * k, yh * k, n, f);
        rlMatrixMode(RL_MODELVIEW);
        rlLoadIdentity();
        rlTranslatef(0, -camH, -D);
        rlDisableBackfaceCulling();
        rlEnableDepthTest();
        BeginBlendMode(BLEND_ALPHA_PREMULTIPLY);  // additif = alpha 0
    }
    void end_world() const {
        rlDrawRenderBatchActive();
        EndBlendMode();
        rlDisableDepthTest();
        rlEnableBackfaceCulling();
        rlMatrixMode(RL_PROJECTION);
        rlPopMatrix();
        rlMatrixMode(RL_MODELVIEW);
        rlLoadIdentity();
        EndTextureMode();
    }

    // tranche du rouleau posée à la hauteur y, de s0 à s1
    void draw_roll(float pos, float y, float s0, float s1, float gain, float alpha) const {
        for (size_t k = 0; k < rolls.size(); ++k) {
            float off = (float)(k * PART), hgt = (float)rolls[k].height;
            float a0 = std::max(s0, (off - pos) * stretch), a1 = std::min(s1, (off + hgt - pos) * stretch);
            if (a1 <= a0) continue;               // morceau hors de la vue
            float size[2] = {cols, hgt}, p = pos - off;
            SetShaderValue(roll_fs, loc_size, size, SHADER_UNIFORM_VEC2);
            SetShaderValue(roll_fs, loc_pos, &p, SHADER_UNIFORM_FLOAT);
            BeginShaderMode(roll_fs);
            rlSetTexture(roll_texs[k].id);
            rlBegin(RL_QUADS);
            const int N = 24;                     // découpée : précision de la perspective
            for (int i = 0; i < N; ++i) {
                float a = a0 + (a1 - a0) * i / N, b = a0 + (a1 - a0) * (i + 1) / N;
                rlColor4f(gain, 1, 1, alpha);
                rlTexCoord2f(0, p + a / stretch);
                rlVertex3f(-half, y, -a);
                rlTexCoord2f(cols, p + a / stretch);
                rlVertex3f(half, y, -a);
                rlTexCoord2f(cols, p + b / stretch);
                rlVertex3f(half, y, -b);
                rlTexCoord2f(0, p + b / stretch);
                rlVertex3f(-half, y, -b);
            }
            rlEnd();
            rlSetTexture(0);
            EndShaderMode();
        }
    }

    static void quad(Vector3 a, Vector3 b, Vector3 c, Vector3 d, Color ab, Color cd) {
        rlColor4ub(ab.r, ab.g, ab.b, ab.a); rlVertex3f(a.x, a.y, a.z); rlVertex3f(b.x, b.y, b.z);
        rlColor4ub(cd.r, cd.g, cd.b, cd.a); rlVertex3f(c.x, c.y, c.z); rlVertex3f(d.x, d.y, d.z);
    }

    // touche : boîte de s = 0 (fond) à s = -len, inclinée de `down` à l'avant
    static void key_box(float x0, float x1, float len, float y_top, float y_bot, float down, Color back, Color front,
                        Color face, Color side) {
        Vector3 a{x0, y_top, 0}, b{x1, y_top, 0}, c{x1, y_top - down, len}, d{x0, y_top - down, len};
        quad(a, b, c, d, back, front);
        quad(d, c, Vector3{x1, y_bot - down, len}, Vector3{x0, y_bot - down, len}, face, scalec(face, 0.62f));
        quad(a, d, Vector3{x0, y_bot - down, len}, Vector3{x0, y_bot, 0}, side, side);
        quad(b, c, Vector3{x1, y_bot - down, len}, Vector3{x1, y_bot, 0}, side, side);
    }

    void draw_keys() const {
        rlBegin(RL_QUADS);
        // lit du clavier (fentes sombres) et bande de feutre au fond
        quad({-half, -1.5f, 0}, {half, -1.5f, 0}, {half, -1.5f, key_len}, {-half, -1.5f, key_len}, Color{10, 10, 14, 255}, Color{16, 16, 22, 255});
        for (int p = kb.lo; p <= kb.hi; ++p) {
            if (is_black(p)) continue;
            float k = press[p], x0 = kb.x[p] - half + 0.07f, x1 = kb.x[p] + kb.w[p] - half - 0.07f;
            Color c = tint[p];
            Color back = mixc(Color{206, 208, 218, 255}, mixc(c, WHITE, 0.25f), k), front = mixc(Color{250, 250, 253, 255}, mixc(c, WHITE, 0.10f), k * 0.9f);
            Color face = mixc(Color{206, 208, 216, 255}, scalec(c, 0.85f), k * 0.9f);
            key_box(x0, x1, key_len, 2.0f, -5.5f, 1.5f * k, back, front, face, Color{70, 72, 84, 255});
        }
        for (int p = kb.lo; p <= kb.hi; ++p) {
            if (!is_black(p)) continue;
            float k = press[p], x0 = kb.x[p] - half, x1 = kb.x[p] + kb.w[p] - half;
            Color c = tint[p];
            Color back = mixc(Color{16, 16, 21, 255}, mixc(c, WHITE, 0.12f), k), front = mixc(Color{44, 45, 54, 255}, scalec(c, 0.85f), k);
            Color face = mixc(Color{26, 26, 33, 255}, scalec(c, 0.55f), k);
            key_box(x0, x1, key_len * 0.62f, 4.6f - 1.4f * k, 1.0f, 0.8f * k, back, front, face, Color{6, 6, 9, 255});
        }
        rlEnd();
    }

    // colonnes de lumière au-dessus des touches jouées (additif : alpha 0)
    void draw_beams(float strength, float pulse) const {
        rlBegin(RL_QUADS);
        for (int p = kb.lo; p <= kb.hi; ++p) {
            if (press[p] < 0.04f) continue;
            float k = press[p] * strength * (0.55f + 0.45f * std::min(1.2f, pulse));
            Color c = mixc(tint[p], WHITE, 0.15f), z{0, 0, 0, 0};
            Color b{(unsigned char)(c.r * clamp01(k)), (unsigned char)(c.g * clamp01(k)), (unsigned char)(c.b * clamp01(k)), 0};
            float x0 = kb.x[p] - half, x1 = x0 + kb.w[p], hgt = 15 + 15 * std::min(1.5f, pulse);
            quad({x0, 0, 0.3f}, {x1, 0, 0.3f}, {x1, hgt, 0.3f}, {x0, hgt, 0.3f}, b, z);
        }
        rlEnd();
    }

    void render_offscreen(AnimContext& ctx) override {
        float t = (float)ctx.time, pos = pos_at(t), pulse = beat_pulse(t, 0.16f);
        auto content = [&](bool glow) {
            draw_roll(pos, 0, 0, farRows * stretch, 1, glow ? 0.85f : 1.0f);
            if (!glow) draw_roll(pos, -6.0f, -62, -key_len, 0.9f, 0.20f);       // reflet sous le piano
            draw_keys_or_mask(glow);
            draw_roll(pos, 2.12f, -key_len, 0, 1, glow ? 0.28f : 0.78f);        // l'image traverse les touches blanches
            draw_beams(glow ? 0.8f : 0.5f, pulse);
        };
        begin_world(g.glowA);
        content(true);
        end_world();
        for (float sp : g.spreads) {
            g.blur_pass(g.glowA, g.glowB, sp / g.gw, 0);
            g.blur_pass(g.glowB, g.glowA, 0, sp / g.gh);
        }
        begin_world(world);
        content(false);
        end_world();
    }
    // passe de halo : le clavier éteint doit masquer sans éclairer
    void draw_keys_or_mask(bool glow) const {
        if (!glow) { draw_keys(); return; }
        rlBegin(RL_QUADS);
        Color k{0, 0, 0, 255};
        quad({-half, 2, 0}, {half, 2, 0}, {half, 2, key_len}, {-half, 2, key_len}, k, k);
        quad({-half, 2, key_len}, {half, 2, key_len}, {half, -6, key_len}, {-half, -6, key_len}, k, k);
        rlEnd();
    }

    // ---------------------------------------------------------------- effets : tempête, turbo
    float fx_level(float t, bool storm) const {   // 0..1 avec entrée et sortie douces
        float v = 0;
        for (const auto& f : fxs)
            if (f.storm == storm) v = std::max(v, smooth01((t - f.t0 + 0.15f) / 0.35f) * smooth01((f.t1 - t + 0.15f) / 0.5f));
        return v;
    }
    void draw_storm(float t, float k) const {     // flocons rapides poussés par le vent
        for (int i = 0; i < 420; ++i) {
            float a = std::fmod(i * 0.61803f, 1.0f), b = std::fmod(i * 0.75488f, 1.0f), z = std::fmod(i * 0.56984f, 1.0f);
            float v = 700 + 900 * z, r = 2.0f + 4.5f * z;
            float x = std::fmod(a * (W + 200) + v * 1.15f * t, W + 200) - 100;
            float y = std::fmod(b * (H + 100) + v * 0.45f * t, H + 100) - 50;
            DrawTexturePro(g.glow, Rectangle{0, 0, (float)g.glow.width, (float)g.glow.height}, Rectangle{x, y, r * 9, r * 3.6f},
                           Vector2{r * 4.5f, r * 1.8f}, 21, withA(Color{232, 244, 255, 255}, k * (0.35f + 0.5f * z)));
        }
    }
    void draw_turbo(float t, float k) const {     // lignes de vitesse qui jaillissent du point de fuite
        float cx = W / 2, cy = std::max(yh, -60.0f), R = std::max(W, H);
        BeginBlendMode(BLEND_ADDITIVE);
        for (int i = 0; i < 60; ++i) {
            float a = std::fmod(i * 0.61803f, 1.0f) * 3.4f - 0.13f;
            if (std::fabs(a - 1.5708f) < 0.60f) continue;                     // pas sur les images
            float u = std::fmod(std::fmod(i * 0.7548f, 1.0f) + t * (1.1f + std::fmod(i * 0.37f, 1.0f)), 1.0f);
            float r0 = R * (0.12f + 0.9f * u * u), r1 = r0 + R * 0.10f * (0.4f + u);
            DrawLineEx(Vector2{cx + std::cos(a) * r0, cy + std::sin(a) * r0}, Vector2{cx + std::cos(a) * r1, cy + std::sin(a) * r1},
                       2.0f + 3.0f * u, withA(Color{255, 205, 110, 255}, k * 0.45f * u));
        }
        EndBlendMode();
    }

    // ---------------------------------------------------------------- image finale
    void draw_flakes(float t, bool front) const {
        static const Color CONF[5] = {{255, 90, 120, 255}, {255, 210, 80, 255}, {90, 220, 255, 255}, {150, 255, 140, 255}, {210, 130, 255, 255}};
        if (parts == NONE) return;
        for (const auto& f : flakes) {
            if ((f.r > 3.0f) != front) continue;
            float a = f.a * (front ? 0.75f : 0.9f), r = f.r * 4.5f, sway = f.sway * std::sin(t * 0.9f + f.phase);
            float down = std::fmod(f.y + f.speed * t, H + 40) - 20, up = H + 20 - std::fmod(f.y + f.speed * t, H + 40);
            switch (parts) {
                case STARS: {                         // fixes, scintillantes, seulement dans le ciel
                    if (f.y > H * 0.62f) continue;
                    float k = 0.45f + 0.55f * std::sin(t * (1.0f + f.sway * 0.06f) + f.phase);
                    g.glow_at(f.x, f.y, r * 0.75f, r * 0.75f, withA(Color{215, 225, 255, 255}, a * k));
                    break;
                }
                case BUBBLES:
                    DrawRing(Vector2{f.x + sway, up}, f.r * 1.7f, f.r * 2.1f, 0, 360, 24, withA(Color{170, 230, 255, 255}, a * 0.55f));
                    g.glow_at(f.x + sway - f.r * 0.6f, up - f.r * 0.6f, f.r * 1.6f, f.r * 1.6f, withA(WHITE, a * 0.6f));
                    break;
                case EMBERS:
                    g.glow_at(f.x + sway, up, r * 0.9f, r * 0.9f, withA(f.tone % 2 ? Color{255, 120, 40, 255} : Color{255, 190, 80, 255},
                                                                       a * (0.6f + 0.4f * std::sin(t * 7 + f.phase))));
                    break;
                case FIREFLIES:
                    g.glow_at(f.x + sway * 1.8f, H - std::fmod(f.y + f.speed * 0.3f * t, H), r * 1.1f, r * 1.1f,
                              withA(Color{255, 226, 120, 255}, a * std::max(0.0f, std::sin(t * 1.7f + f.phase))));
                    break;
                case CONFETTI: case PETALS: {
                    Color c = parts == PETALS ? (f.tone % 2 ? Color{255, 120, 150, 255} : Color{255, 190, 205, 255}) : CONF[f.tone];
                    float w = f.r * 3.2f, h = f.r * (parts == PETALS ? 2.2f : 1.7f) * (0.35f + 0.65f * std::fabs(std::sin(t * 3 + f.phase)));
                    DrawRectanglePro(Rectangle{f.x + sway, down, w, h}, Vector2{w / 2, h / 2}, 57.3f * (f.phase + t * 1.3f), withA(c, a * 0.8f));
                    break;
                }
                default:
                    g.glow_at(f.x + sway, down, r, r, withA(Color{225, 238, 255, 255}, a));
            }
        }
    }

    void draw(AnimContext& ctx) override {
        float t = (float)ctx.time;
        float pulse = beat_pulse(t, 0.20f);
        ClearBackground(Color{3, 4, 9, 255});
        DrawRectangleGradientV(0, 0, (int)W, (int)(H * 0.62f), mixc(sky0, sky1, clamp01(t / std::max(1.0f, finale_t))), Color{3, 4, 9, 255});
        g.glow_at(W / 2, yh + 40, W * 1.5f, 900, withA(halo, 0.16f + 0.05f * pulse));
        draw_flakes(t, false);

        BeginBlendMode(BLEND_ALPHA_PREMULTIPLY);
        DrawTexturePro(world.texture, Rectangle{0, 0, W * SS, -H * SS}, Rectangle{0, 0, W, H}, Vector2{0, 0}, 0, WHITE);
        EndBlendMode();
        g.composite_glow(std::min(1.0f, 0.42f + 0.10f * pulse));

        BeginBlendMode(BLEND_ADDITIVE);
        for (const auto& s : sparks) {
            float a = std::min(1.0f, 1.8f * s.life / s.max_life);
            g.glow_at(s.x, s.y, s.size * 5, s.size * 5, withA(s.col, 0.30f * a));
            g.glow_at(s.x, s.y, s.size * 1.6f, s.size * 1.6f, withA(mixc(s.col, WHITE, 0.4f), a));
        }
        EndBlendMode();
        draw_flakes(t, true);
        float storm = fx_level(t, true), turbo = fx_level(t, false);
        if (turbo > 0.01f) draw_turbo(t, turbo);
        if (storm > 0.01f) {
            DrawRectangleRec(Rectangle{0, 0, W, H}, withA(Color{120, 175, 235, 255}, 0.13f * storm));
            draw_storm(t, storm);
        }

        if (has_title) {
            float k = 1.0f + 0.018f * std::min(1.5f, pulse), tw = title.width * k, th = title.height * k;
            g.tex(title, portrait ? Rectangle{W / 2 - tw / 2, 96 + title.height * (1 - k) / 2, tw, th}
                                  : Rectangle{44, 40, (float)title.width, (float)title.height}, WHITE);
        }
        float flash = std::exp(-std::fabs(t - text_t) / 0.10f) * (t >= text_t ? 0.30f : 0.0f);
        if (flash > 0.01f) DrawRectangleRec(Rectangle{0, 0, W, H}, withA(WHITE, flash));
        float remain = duration - t;
        if (remain < 0.25f) DrawRectangleRec(Rectangle{0, 0, W, H}, withA(BLACK, 1 - remain / 0.25f));
    }

    // Miniature des vidéos longues : une autre scène (dossier thumb/) figée à l'instant `shot`, rendue en 3D comme le reste
    static void render_thumb(const AnimContext& main_ctx, const std::string& base) {
        if (!FileExists((base + "/thumb/scene.txt").c_str())) return;
        Settings s;
        s.load(base + "/thumb/scene.txt");
        const int fps = 60, shot = (int)(s.num("shot", 1.5f) * fps);
        AnimContext ctx = main_ctx;
        ctx.fps = fps;
        NoteArtScene scene(base + "/thumb");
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
        ClearBackground(BLACK);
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
        render_thumb(ctx, dir);
        g.unload();
        UnloadRenderTexture(world);
        UnloadShader(roll_fs);
        for (auto& t : roll_texs) UnloadTexture(t);
        for (auto& i : rolls) UnloadImage(i);
        if (has_title) UnloadTexture(title);
    }
};

Scene* make_noteart_scene() { return new NoteArtScene(piano_dir()); }
