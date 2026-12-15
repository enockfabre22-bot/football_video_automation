// ============================================================================
//  hands3d_scene.cpp — Style "hands3d" : de vraies mains 3D jouent la chanson (hands3d_prepare.py).
//   - maillage articulé (hand.bin) déformé ici, image par image, par les 25 articulations calculées en Python (pose.bin) ;
//   - clavier en volume vu d'au-dessus par une caméra « à décentrement » : le plan des touches reste un rectangle parfait,
//     aligné au pixel près sur les notes qui tombent, seuls les volumes (mains, touches noires) prennent de la perspective ;
//   - lumière douce : ombre portée, occlusion sous les doigts, matière satinée d'une seule couleur.
//  Repère : unités = largeur d'une touche blanche, x à droite, y vers le haut, z vers le pianiste (0 = fond, 6 = bord avant).
// ============================================================================
#include "piano_common.h"
#include "raymath.h"
#include "rlgl.h"
#include <array>
#include <cstring>
#include <iterator>

namespace {

const char* LIT_VS = R"(#version 330
in vec3 vertexPosition;
in vec3 vertexNormal;
in vec2 vertexTexCoord;
in vec4 vertexColor;
uniform mat4 mvp;
uniform mat4 matModel;
uniform mat4 lightVP;
out vec3 wpos;
out vec3 wn;
out vec2 uv;
out float cavity;
out vec4 lpos;
void main() {
    vec4 w = matModel * vec4(vertexPosition, 1.0);
    wpos = w.xyz;
    wn = mat3(matModel) * vertexNormal;
    uv = vertexTexCoord;
    cavity = vertexColor.r;
    lpos = lightVP * w;
    gl_Position = mvp * vec4(vertexPosition, 1.0);
}
)";

const char* LIT_FS = R"(#version 330
in vec3 wpos;
in vec3 wn;
in vec2 uv;                 // peau : repère de l'ongle (angle autour du doigt, avancée)
in float cavity;            // creux du maillage (0 = plis)
in vec4 lpos;
out vec4 finalColor;
uniform vec4 colDiffuse;
uniform sampler2D shadowTex;
uniform vec3 lightDir;      // vers la lumière
uniform vec3 eye;
uniform int kind;           // 0 sol, 1 touche, 2 peau, 3 tissu
uniform float gloss;
uniform vec3 under;         // teinte des ombres de la peau
uniform vec4 blobs[10];     // bouts des doigts : occlusion douce sur les touches (xyz, force)
uniform vec4 palms[2];
uniform float shadowSize;
float shadow(vec3 n) {
    vec3 p = lpos.xyz / lpos.w * 0.5 + 0.5;
    if (p.x < 0.0 || p.y < 0.0 || p.x > 1.0 || p.y > 1.0) return 1.0;
    float bias = 0.0012 + 0.0035 * (1.0 - clamp(dot(n, lightDir), 0.0, 1.0));
    float sum = 0.0;
    float r = (kind == 2 ? 2.6 : kind == 0 ? 11.0 : 4.6) / shadowSize;
    float a0 = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) * 6.2832;      // disque tourné par pixel : pénombre sans bandes
    for (int i = 0; i < 20; i++) {
        float a = a0 + float(i) * 2.39996, q = sqrt((float(i) + 0.5) / 20.0);
        sum += step(p.z - bias, texture(shadowTex, p.xy + vec2(cos(a), sin(a)) * q * r).r);
    }
    vec2 b = smoothstep(vec2(0.0), vec2(0.12), min(p.xy, 1.0 - p.xy));      // l'ombre s'efface au bord de la carte
    return mix(1.0, sum / 20.0, b.x * b.y);
}
void main() {
    vec3 n = normalize(wn), v = normalize(eye - wpos);
    if (dot(n, v) < 0.0 && kind != 2) n = -n;
    float ndl = dot(n, lightDir), sh = shadow(n);
    vec3 base = pow(colDiffuse.rgb, vec3(2.2));
    vec3 sky = vec3(0.60, 0.64, 0.74), ground = vec3(0.40, 0.36, 0.36);
    vec3 amb = mix(ground, sky, n.y * 0.5 + 0.5);
    vec3 h = normalize(lightDir + v);
    float spec = pow(max(dot(n, h), 0.0), mix(12.0, 90.0, gloss)) * mix(0.08, 0.55, gloss);
    float fres = pow(1.0 - max(dot(n, v), 0.0), 4.0);
    vec3 col;
    if (kind == 2) {
        float cav = cavity;
        // ongle : ovale allongé, légèrement plus clair et brillant, bordé d'un pli fin
        vec2 q = vec2(uv.x / 0.92, (uv.y - 0.03) / 0.33);
        float nd = pow(pow(abs(q.x), 2.6) + pow(abs(q.y), 2.6), 1.0 / 2.6) - 1.0, fw = fwidth(nd) + 1e-4;
        float nail = 1.0 - smoothstep(-fw, fw, nd), edge = exp(-pow(nd / 0.10, 2.0)) * step(n.y, 2.0);
        float lun = 1.0 - smoothstep(0.0, 0.10, length(vec2(uv.x * 0.45, uv.y + 0.28)) - 0.16);
        float wrap = clamp((ndl + 0.28) / 1.28, 0.0, 1.0);
        float lit = wrap * mix(0.16, 1.0, sh);
        vec3 tone = mix(base * under, base, smoothstep(0.0, 0.85, lit));      // ombre colorée, jamais grise : matière vivante
        tone = mix(tone, mix(tone * vec3(1.03, 0.95, 0.95), tone, lun), nail);
        col = tone * (amb * 0.46 * cav + vec3(1.0, 0.96, 0.90) * lit * 0.88);
        col *= mix(0.66, 1.0, cav) * (1.0 - 0.30 * edge);
        float gl = pow(max(dot(n, h), 0.0), 120.0) * 0.45 * nail;
        col += (spec * 0.8 + gl) * sh * cav + fres * 0.20 * sky * cav;
    } else {
        float ao = 1.0;
        for (int i = 0; i < 10; i++) {
            vec3 d = blobs[i].xyz - wpos;
            ao *= 1.0 - blobs[i].w * 0.62 * exp(-dot(d, d) * 2.6);
        }
        for (int i = 0; i < 2; i++) {
            vec3 d = (palms[i].xyz - wpos) * vec3(0.42, 0.30, 0.36);
            ao *= 1.0 - palms[i].w * 0.55 * exp(-dot(d, d));
        }
        float lit = max(ndl, 0.0) * mix(0.06, 1.0, sh);
        col = base * (amb * 0.60 + vec3(1.0, 0.97, 0.92) * lit * 0.72) * ao;
        if (kind == 0) col *= 0.75 * exp(-max(wpos.z - 6.0, 0.0) * 0.10);      // le sol se perd dans le noir
        else col += (spec * sh * (base.r < 0.1 ? 0.22 : 1.0) + fres * 0.10 * gloss) * ao;
    }
    col = col / (1.0 + max(max(col.r, max(col.g, col.b)) - 0.9, 0.0));        // pas de blanc brûlé
    finalColor = vec4(pow(col, vec3(1.0 / 2.2)), 1.0);
}
)";

const char* DEPTH_FS = R"(#version 330
out vec4 c;
void main() { c = vec4(1.0); }
)";

Vector3 vadd(Vector3 a, Vector3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }

struct Soup {                       // construction de petits maillages
    std::vector<float> v, n, t;
    std::vector<unsigned char> c;
    std::vector<unsigned short> idx;
    int add(Vector3 p, Vector3 q, float cav = 1) {
        v.insert(v.end(), {p.x, p.y, p.z}); n.insert(n.end(), {q.x, q.y, q.z}); t.insert(t.end(), {9, 9}); tone(cav);
        return (int)v.size() / 3 - 1;
    }
    void tone(float cav) { unsigned char q = (unsigned char)(255 * clamp01(cav)); c.insert(c.end(), {q, q, q, 255}); }
    void quad(int a, int b, int c, int d) { for (int i : {a, b, c, a, c, d}) idx.push_back((unsigned short)i); }
    Mesh upload(bool dynamic = false) const {
        Mesh m{};
        m.vertexCount = (int)v.size() / 3; m.triangleCount = (int)idx.size() / 3;
        auto dup = [](const void* p, size_t s) { void* q = MemAlloc((unsigned)s); memcpy(q, p, s); return q; };
        m.vertices = (float*)dup(v.data(), v.size() * 4); m.normals = (float*)dup(n.data(), n.size() * 4);
        m.texcoords = (float*)dup(t.data(), t.size() * 4); m.colors = (unsigned char*)dup(c.data(), c.size());
        m.indices = (unsigned short*)dup(idx.data(), idx.size() * 2);
        UploadMesh(&m, dynamic);
        return m;
    }
};

// touche : dessus plat, arêtes arrondies ; origine au fond (z = 0), dessus à y = 0
Mesh key_mesh(float w, float len, float h, float r, float taper, float front) {
    Soup s;
    const int C = 5, K = 4 * C;                                  // points par coin
    auto ring = [&](float inset, float y, float ny) {
        int first = -1;
        for (int c = 0; c < 4; ++c)
            for (int i = 0; i < C; ++i) {
                float a = (c + (float)i / (C - 1)) * PI / 2, ca = std::cos(a), sa = std::sin(a), cr = r * 1.6f;
                float hx = w / 2 + taper * -y - inset, z0 = inset, z1 = len + front * -y - inset;
                float x = (c == 0 || c == 3 ? hx - cr : -hx + cr) + ca * cr, z = (c < 2 ? z1 - cr : z0 + cr) + sa * cr;
                float k = std::sqrt(std::max(0.0f, 1 - ny * ny));
                int id = s.add({x, y, z}, {ca * k, ny, sa * k});
                if (first < 0) first = id;
            }
        return first;
    };
    int prev = -1;
    std::vector<std::array<float, 3>> prof;
    for (int i = 0; i <= 4; ++i) { float a = i / 4.0f * PI / 2; prof.push_back({r * (1 - std::sin(a)), -r * (1 - std::cos(a)), std::cos(a)}); }
    prof.push_back({0, -h, 0});
    int top = -1;
    for (auto& p : prof) {
        int cur = ring(p[0], p[1], p[2]);
        if (prev < 0) top = cur;
        else for (int i = 0; i < K; ++i) s.quad(prev + i, prev + (i + 1) % K, cur + (i + 1) % K, cur + i);
        prev = cur;
    }
    int mid = s.add({0, 0, len / 2}, {0, 1, 0});
    for (int i = 0; i < K; ++i) for (int q : {mid, top + (i + 1) % K, top + i}) s.idx.push_back((unsigned short)q);
    return s.upload();
}

struct HandMesh {
    int nv = 0, nf = 0;
    std::vector<float> rest, cav, nail, out, nor;                      // sommets au repos, creux, sommets et normales de l'image
    std::vector<unsigned short> idx;
    struct W4 { int j[4]; float w[4]; };
    std::vector<W4> w;
    Mesh mesh[2]{};
};

}  // namespace

class Hands3DScene : public Scene {
    Settings cfg;
    float W = 1080, H = 1920, sc = 1, duration = 10, look = 2.5f, hitY = 1152;
    int SS = 2, SH = 2048, fps = 60;
    bool flats = false, has_font = false, ok_names = false, ok_title = false;
    Color right{}, left{}, skin{}, skinL{}, under{}, cloth{}, bg0{}, bg1{};
    NoteTrack track;
    std::vector<float> bars, poses;                              // par image : largeur, gauche, puis 2 mains x (présence + 25 x 12)
    int frames = 0;
    static constexpr int PF = 2 + 2 * (1 + 25 * 12 + 4 * 3);
    Gfx g;
    Font font{};
    Texture2D names{}, title{};
    HandMesh hm;
    Mesh white{}, black{}, slab{}, sleeve[2]{};
    std::vector<float> slv[2], sln[2];
    Shader lit{}, depth{};
    int l_light = -1, l_eye = -1, l_kind = -1, l_gloss = -1, l_under = -1, l_blobs = -1, l_palms = -1, l_lvp = -1, l_ssize = -1;
    Material mat{}, dmat{};
    RenderTexture2D world{};
    unsigned int sh_fbo = 0;
    Texture2D sh_tex{};
    Vector3 L{}, eye{};
    Matrix lightVP{};
    float ww = 60, x0 = 0, camH = 34, camZ = 20, press[128] = {0};
    int owner[128] = {0};
    static constexpr int RINGS = 26, SEG = 40;

    static float white_idx(int p) {
        static const int deg[12] = {0, 0, 1, 1, 2, 3, 3, 4, 4, 5, 5, 6};
        int q = is_black(p) ? p - 1 : p;
        return (float)((q / 12 - 1) * 7 + deg[q % 12] - 5);
    }
    static float kcx(int p) {                                    // centre d'une touche, en touches (même calcul que hands.py)
        static const float sh[12] = {0, -0.10f, 0, 0.10f, 0, 0, -0.13f, 0, 0.0f, 0, 0.13f, 0};
        return white_idx(p) + (is_black(p) ? 1.0f + sh[p % 12] : 0.5f);
    }
    float kw(int p) const { return is_black(p) ? ww * 0.60f : ww; }
    float kc(int p) const { return (kcx(p) - x0) * ww; }
    float kx(int p) const { return kc(p) - kw(p) / 2; }
    Color color(const NoteEv& n) const { return n.hand ? left : right; }
    const float* frame(float t) const { return &poses[(size_t)std::min(frames - 1, std::max(0, (int)(t * fps + 0.5f))) * PF]; }

public:
    void init(AnimContext& ctx) override {
        std::string dir = piano_dir();
        W = (float)ctx.width; H = (float)ctx.height; sc = W / 1080;
        fps = ctx.fps;
        cfg.load(dir + "/scene.txt");
        duration = cfg.num("duration", 10); look = cfg.num("lookahead", 2.5f);
        hitY = H * cfg.num("hit", 0.58f);
        camH = cfg.num("cam_h", camH); camZ = cfg.num("cam_z", camZ);
        SS = cfg.integer("ss", SS); flats = cfg.integer("flats", 0);
        auto col = [&](const char* k, const char* d) { return parse_color(cfg.str(k, d)); };
        right = col("right", "255,122,28"); left = col("left", "0,190,255"); skin = col("skin", "238,232,226"); skinL = col("skin_left", cfg.str("skin", "238,232,226").c_str());
        under = col("under", "190,130,120"); cloth = col("cloth", "34,36,46"); bg0 = col("bg0", "0,0,0"); bg1 = col("bg1", "14,14,20");
        track.load(dir + "/notes.txt", 21, 108);
        { std::ifstream f(dir + "/bars.txt"); float b; while (f >> b) bars.push_back(b); }
        auto slurp = [](const std::string& p) { std::ifstream f(p, std::ios::binary); return std::vector<char>((std::istreambuf_iterator<char>(f)), {}); };
        std::vector<char> pb = slurp(dir + "/pose.bin");
        poses.resize(pb.size() / 4);
        memcpy(poses.data(), pb.data(), poses.size() * 4);
        frames = (int)(poses.size() / PF);
        load_hand(slurp(dir + "/hand.bin"));

        g.init(W, H);
        g.spreads = {1.0f, 2.2f, 4.5f};
        font = load_font_opt(dir + "/font.ttf", 64, has_font);
        names = load_tex_opt(dir + "/names.png", ok_names);
        if (ok_names) { GenTextureMipmaps(&names); SetTextureFilter(names, TEXTURE_FILTER_TRILINEAR); }
        title = load_tex_opt(dir + "/label_title.png", ok_title);

        white = key_mesh(0.955f, 5.97f, 0.9f, 0.045f, 0, 0);
        black = key_mesh(0.46f, 3.62f, 0.62f, 0.07f, 0.10f, 0.22f);
        slab = GenMeshPlane(90, 24, 1, 1);
        for (int k = 0; k < 2; ++k) init_sleeve(k);

        lit = LoadShaderFromMemory(LIT_VS, LIT_FS);
        depth = LoadShaderFromMemory(LIT_VS, DEPTH_FS);
        lit.locs[SHADER_LOC_MATRIX_MODEL] = GetShaderLocation(lit, "matModel");
        lit.locs[SHADER_LOC_MAP_METALNESS] = GetShaderLocation(lit, "shadowTex");
        l_light = GetShaderLocation(lit, "lightDir"); l_eye = GetShaderLocation(lit, "eye"); l_kind = GetShaderLocation(lit, "kind");
        l_gloss = GetShaderLocation(lit, "gloss"); l_under = GetShaderLocation(lit, "under"); l_blobs = GetShaderLocation(lit, "blobs");
        l_palms = GetShaderLocation(lit, "palms"); l_lvp = GetShaderLocation(lit, "lightVP"); l_ssize = GetShaderLocation(lit, "shadowSize");
        mat = LoadMaterialDefault(); mat.shader = lit;
        dmat = LoadMaterialDefault(); dmat.shader = depth;
        world = LoadRenderTexture((int)W * SS, (int)(H - top()) * SS);
        SetTextureFilter(world.texture, TEXTURE_FILTER_BILINEAR);
        sh_fbo = rlLoadFramebuffer();
        rlEnableFramebuffer(sh_fbo);
        sh_tex.id = rlLoadTextureDepth(SH, SH, false);
        sh_tex.width = sh_tex.height = SH; sh_tex.format = 19; sh_tex.mipmaps = 1;
        rlFramebufferAttach(sh_fbo, sh_tex.id, RL_ATTACHMENT_DEPTH, RL_ATTACHMENT_TEXTURE2D, 0);
        rlDisableFramebuffer();
        mat.maps[MATERIAL_MAP_METALNESS].texture = sh_tex;
        L = Vector3Normalize({cfg.num("light_x", -0.42f), 1.0f, cfg.num("light_z", -0.30f)});
        pose(0);
    }
    float top() const { return hitY - 150 * sc; }                // la 3D commence un peu au-dessus de la ligne de frappe

    void load_hand(const std::vector<char>& b) {
        const char* p = b.data();
        auto rd = [&](void* d, size_t n) { memcpy(d, p, n); p += n; };
        rd(&hm.nv, 4); rd(&hm.nf, 4);
        hm.rest.resize(hm.nv * 3); hm.cav.resize(hm.nv); hm.w.resize(hm.nv); hm.idx.resize(hm.nf * 3);
        rd(hm.rest.data(), hm.rest.size() * 4); rd(hm.cav.data(), hm.cav.size() * 4);
        hm.nail.resize(hm.nv * 2); rd(hm.nail.data(), hm.nail.size() * 4);
        for (auto& w : hm.w) { rd(w.j, 16); rd(w.w, 16); }
        rd(hm.idx.data(), hm.idx.size() * 2);
        hm.out = hm.nor = std::vector<float>(hm.nv * 3, 0.0f);
        for (int k = 0; k < 2; ++k) {
            Soup s;
            s.v = hm.rest; s.n.assign(hm.nv * 3, 0); s.idx = hm.idx;
            s.t = hm.nail;
            for (float c : hm.cav) s.tone(c);
            hm.mesh[k] = s.upload(true);
        }
    }

    void init_sleeve(int k) {
        Soup s;
        for (int r = 0; r < RINGS; ++r) for (int i = 0; i < SEG; ++i) s.add({0, 0, 0}, {0, 1, 0}, r < 4 ? 0.45f : 1);
        for (int r = 0; r + 1 < RINGS; ++r) for (int i = 0; i < SEG; ++i) s.quad(r * SEG + i, r * SEG + (i + 1) % SEG, (r + 1) * SEG + (i + 1) % SEG, (r + 1) * SEG + i);
        sleeve[k] = s.upload(true);
        slv[k] = s.v; sln[k] = s.n;
    }

    // déforme les deux mains et les manches pour l'instant t
    void pose(float t) {
        const float* f = frame(t);
        ww = W / f[0]; x0 = f[1];
        for (int k = 0; k < 2; ++k) {
            const float* h = f + 2 + k * (1 + 300 + 12);
            if (h[0] < 0.5f) continue;
            const float *M = h + 1, *sl = h + 301, m = k ? -1.0f : 1.0f;
            for (int i = 0; i < hm.nv; ++i) {
                const float x = hm.rest[3 * i], y = hm.rest[3 * i + 1], z = hm.rest[3 * i + 2];
                float o[3] = {0, 0, 0};
                for (int a = 0; a < 4; ++a) {
                    float w = hm.w[i].w[a];
                    if (w <= 0) continue;
                    const float* T = M + hm.w[i].j[a] * 12;
                    for (int c = 0; c < 3; ++c) o[c] += w * (T[4 * c] * x + T[4 * c + 1] * y + T[4 * c + 2] * z + T[4 * c + 3]);
                }
                hm.out[3 * i] = o[0] * m; hm.out[3 * i + 1] = o[1]; hm.out[3 * i + 2] = o[2];
            }
            normals(hm.out, hm.idx, hm.nor, m);
            UpdateMeshBuffer(hm.mesh[k], 0, hm.out.data(), (int)hm.out.size() * 4, 0);
            UpdateMeshBuffer(hm.mesh[k], 2, hm.nor.data(), (int)hm.nor.size() * 4, 0);
            // manche : sl = centre du poignet, direction vers le coude, axe latéral, (rayon lat., rayon vert., longueur)
            Vector3 c{sl[0] * m, sl[1], sl[2]}, d{sl[3] * m, sl[4], sl[5]}, e{sl[6] * m, sl[7], sl[8]};
            Vector3 u = Vector3Normalize(Vector3CrossProduct(d, e));
            if (u.y < 0) u = Vector3Scale(u, -1);
            static const float prof[6][2] = {{0.30f, 0.80f}, {0.02f, 0.90f}, {-0.05f, 1.00f}, {-0.02f, 1.06f}, {0.06f, 1.10f}, {0.9f, 1.12f}};     // ourlet : intérieur, lèvre, extérieur
            for (int r = 0; r < RINGS; ++r) {
                float s, rad;
                if (r < 6) { s = prof[r][0]; rad = prof[r][1]; }
                else if (r < 8) { s = 0.94f + 0.05f * (r - 6); rad = r == 6 ? 1.07f : 1.06f; }       // couture de la manchette
                else { float q = (r - 8) / (float)(RINGS - 9); s = 1.02f + q * sl[11]; rad = 1.08f + 0.42f * q + 0.018f * std::sin(q * 23 + k); }
                for (int i = 0; i < SEG; ++i) {
                    float a = i * 2 * PI / SEG, ca = std::cos(a), sa = std::sin(a);
                    Vector3 q = vadd(vadd(c, Vector3Scale(d, s)), vadd(Vector3Scale(e, ca * sl[9] * rad), Vector3Scale(u, sa * sl[10] * rad)));
                    if (r == RINGS - 1) q = vadd(q, {d.x * 24, 0, d.z * 24});        // jusqu'au bas de l'image, même en plan très large
                    memcpy(&slv[k][3 * (r * SEG + i)], &q, 12);
                }
            }
            std::vector<unsigned short> ix(sleeve[k].indices, sleeve[k].indices + sleeve[k].triangleCount * 3);
            normals(slv[k], ix, sln[k], 1);
            Vector3 n0 = {sln[k][3 * (12 * SEG + SEG / 4)], sln[k][3 * (12 * SEG + SEG / 4) + 1], 0};
            if (n0.y < 0) for (float& q : sln[k]) q = -q;        // vers l'extérieur
            UpdateMeshBuffer(sleeve[k], 0, slv[k].data(), (int)slv[k].size() * 4, 0);
            UpdateMeshBuffer(sleeve[k], 2, sln[k].data(), (int)sln[k].size() * 4, 0);
        }
        for (float& p : press) p = 0;                            // la touche descend avec le doigt : 18 ms avant l'attaque
        for (size_t i = track.first_visible(t); i < track.notes.size() && track.notes[i].t0 < t + 0.02f; ++i) {
            const NoteEv& n = track.notes[i];
            float& q = press[n.pitch];
            q = std::max(q, clamp01((t - n.t0) / 0.018f + 1) * (1 - clamp01((t - n.t1) / 0.06f)));
            if (q > 0.01f) owner[n.pitch] = n.hand;
        }
    }
    static void normals(const std::vector<float>& v, const std::vector<unsigned short>& idx, std::vector<float>& n, float flip) {
        std::fill(n.begin(), n.end(), 0.0f);
        for (size_t i = 0; i + 2 < idx.size(); i += 3) {
            const float *a = &v[3 * idx[i]], *b = &v[3 * idx[i + 1]], *c = &v[3 * idx[i + 2]];
            float ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2], wx = c[0] - a[0], wy = c[1] - a[1], wz = c[2] - a[2];
            float nx = (uy * wz - uz * wy) * flip, ny = (uz * wx - ux * wz) * flip, nz = (ux * wy - uy * wx) * flip;
            for (int k = 0; k < 3; ++k) { float* q = &n[3 * idx[i + k]]; q[0] += nx; q[1] += ny; q[2] += nz; }
        }
        for (size_t i = 0; i < n.size(); i += 3) {
            float l = std::sqrt(n[i] * n[i] + n[i + 1] * n[i + 1] + n[i + 2] * n[i + 2]) + 1e-9f;
            n[i] /= l; n[i + 1] /= l; n[i + 2] /= l;
        }
    }

    void update(AnimContext& ctx, float dt) override { pose((float)ctx.time + dt); }

    // projection oblique : le plan y = 0 donne l'écran tel quel (ww pixels par touche, fond des touches sur hitY)
    Matrix view_proj() const {
        const float cx = x0 + W / ww / 2, cy = camH, cz = camZ, hh = H - top();
        // w = 1 - y / cy ; X = (cx.w + x - cx - x0.w) ww ; Y = (cz.w + z - cz) ww + hitY.w
        Matrix m{};
        float kx = 2 * ww / W, ky = -2 * ww / hh, ox = (cx - x0), oy = hitY - top();
        m.m0 = kx; m.m4 = -kx * ox / cy + 1 / cy; m.m8 = 0; m.m12 = kx * (ox - cx) - 1;
        m.m1 = 0; m.m5 = ky * (-cz / cy) - 2 * oy / hh * (-1 / cy) - 1 / cy; m.m9 = ky; m.m13 = -2 * oy / hh + 1;
        float A = 2, B = -1.2f;                                    // profondeur (w de 0.4 à 1.2)
        m.m2 = 0; m.m6 = -A / cy; m.m10 = 0; m.m14 = A + B;
        m.m3 = 0; m.m7 = -1 / cy; m.m11 = 0; m.m15 = 1;
        return m;
    }

    void objects(const Material& base, bool shading) {
        Material m = base;
        auto set = [&](int kind, float gloss, Color c, Color und) {
            if (!shading) return;
            m.maps[MATERIAL_MAP_DIFFUSE].color = c;
            float u[3] = {und.r / 255.0f, und.g / 255.0f, und.b / 255.0f};
            SetShaderValue(lit, l_kind, &kind, SHADER_UNIFORM_INT);
            SetShaderValue(lit, l_gloss, &gloss, SHADER_UNIFORM_FLOAT);
            SetShaderValue(lit, l_under, u, SHADER_UNIFORM_VEC3);
        };
        if (shading) { set(0, 0.0f, mixc(bg1, WHITE, 0.10f), WHITE); DrawMesh(slab, m, MatrixTranslate(26, -1.0f, 17.9f)); }
        for (int p = 21; p <= 108; ++p) {
            float x = kcx(p);
            if (x < x0 - 1.5f || x > x0 + W / ww + 1.5f) continue;
            bool b = is_black(p);
            float a = press[p] * (b ? 0.075f : 0.062f);
            Color c = b ? Color{26, 26, 32, 255} : Color{250, 249, 246, 255};
            if (press[p] > 0) c = mixc(c, owner[p] ? left : right, press[p] * (b ? 0.85f : 0.80f));
            set(1, b ? 0.85f : 0.65f, c, WHITE);
            Matrix T = MatrixMultiply(MatrixRotateX(a), MatrixTranslate(x, b ? 0.50f : 0.0f, b ? 0.02f : 0.0f));
            DrawMesh(b ? black : white, m, T);
        }
        const float* f = frame(now);
        rlDisableBackfaceCulling();
        for (int k = 0; k < 2; ++k) {
            if (f[2 + k * 313] < 0.5f) continue;
            set(2, 0.30f, k ? skinL : skin, under);
            DrawMesh(hm.mesh[k], m, MatrixIdentity());
            set(3, 0.05f, cloth, WHITE);
            DrawMesh(sleeve[k], m, MatrixIdentity());
        }
        rlEnableBackfaceCulling();
    }
    float now = 0;

    void render_offscreen(AnimContext& ctx) override {
        now = (float)ctx.time;
        float cx = x0 + W / ww / 2, span = W / ww / 2 + 5;
        eye = {cx, camH, camZ};
        // --- carte d'ombre
        Vector3 at{cx, 0, 6.5f}, from = vadd(at, Vector3Scale(L, 30));
        Matrix lv = MatrixLookAt(from, at, {0, 0, -1}), lp = MatrixOrtho(-span, span, -12, 12, 5, 55);
        lightVP = MatrixMultiply(lv, lp);
        rlDrawRenderBatchActive();
        rlEnableFramebuffer(sh_fbo);
        rlViewport(0, 0, SH, SH);
        rlClearScreenBuffers();
        rlEnableDepthTest();
        Matrix p0 = rlGetMatrixProjection(), v0 = rlGetMatrixModelview();
        rlSetMatrixProjection(lp);
        rlSetMatrixModelview(lv);
        objects(dmat, false);
        rlDisableFramebuffer();
        rlSetMatrixProjection(p0);
        rlSetMatrixModelview(v0);
        // --- vue
        BeginTextureMode(world);
        ClearBackground(BLANK);
        rlDrawRenderBatchActive();
        rlEnableDepthTest();
        Matrix p1 = rlGetMatrixProjection(), v1 = rlGetMatrixModelview();
        rlSetMatrixProjection(view_proj());
        rlSetMatrixModelview(MatrixIdentity());
        SetShaderValue(lit, l_light, &L, SHADER_UNIFORM_VEC3);
        SetShaderValue(lit, l_eye, &eye, SHADER_UNIFORM_VEC3);
        float ss = (float)SH;
        SetShaderValue(lit, l_ssize, &ss, SHADER_UNIFORM_FLOAT);
        SetShaderValueMatrix(lit, l_lvp, lightVP);
        float bl[40], pl[8];
        const float* f = frame(now);
        static const int tips[5] = {4, 9, 14, 19, 24};
        for (int k = 0; k < 2; ++k) {
            const float *h = f + 2 + k * 313, m = k ? -1.0f : 1.0f;
            for (int i = 0; i < 5; ++i) joint(h, tips[i], m, h[0], &bl[4 * (5 * k + i)]);
            joint(h, 11, m, h[0], &pl[4 * k]);
            pl[4 * k + 2] += 1.2f;
        }
        SetShaderValueV(lit, l_blobs, bl, SHADER_UNIFORM_VEC4, 10);
        SetShaderValueV(lit, l_palms, pl, SHADER_UNIFORM_VEC4, 2);
        objects(mat, true);
        rlSetMatrixProjection(p1);
        rlSetMatrixModelview(v1);
        rlDisableDepthTest();
        EndTextureMode();
    }
    void joint(const float* h, int j, float m, float on, float* out) const {
        const float* T = h + 1 + j * 12;
        const float* r = &rest_j[3 * j];
        for (int c = 0; c < 3; ++c) out[c] = T[4 * c] * r[0] + T[4 * c + 1] * r[1] + T[4 * c + 2] * r[2] + T[4 * c + 3];
        out[0] *= m; out[3] = on;
    }
    float rest_j[75] = {0};
    void set_rest(const float* p) { memcpy(rest_j, p, sizeof rest_j); }

    void draw(AnimContext& ctx) override {
        float t = (float)ctx.time, pps = hitY / look;
        DrawRectangleGradientV(0, 0, (int)W, (int)H, bg0, bg1);
        bool dark = bg0.r + bg0.g + bg0.b < 380;
        for (int p = 24; p <= 108; p += 12) { float x = kx(p); if (x > 0 && x < W) g.rect(Rectangle{x - sc, 0, 2 * sc, hitY}, withA(dark ? WHITE : BLACK, 0.09f)); }
        for (float b : bars) { float y = hitY - (b - t) * pps; if (y > 0 && y < hitY) g.rect(Rectangle{0, y - sc, W, 2 * sc}, withA(dark ? WHITE : BLACK, 0.06f)); }
        struct D { Rectangle r; int i; bool b; };
        std::vector<D> v;
        for (int pass = 0; pass < 2; ++pass) {
            g.begin_shape(14, std::min(12 * sc, ww * 0.20f));
            for (size_t i = track.first_visible(t); i < track.notes.size(); ++i) {
                const NoteEv& n = track.notes[i];
                if (n.t0 > t + look + 0.1f) break;
                bool blk = is_black(n.pitch);
                if (n.t1 < t || blk != (pass == 1)) continue;
                float gap = blk ? 0 : ww * 0.05f, w = kw(n.pitch) - 2 * gap, yb = hitY - (n.t0 - t) * pps;
                float yt = std::min(hitY - (n.t1 - t) * pps, yb - track.min_height(i, std::min(ww * 0.86f, 52 * sc), pps, 5 * sc)) + 4 * sc;
                if (yt >= hitY) continue;
                Color c = color(n);
                if (blk) c = scalec(c, 0.82f);
                v.push_back({{kx(n.pitch) + gap, yt, w, yb - yt}, (int)i, blk});
                g.rect(v.back().r, n.t0 <= t ? mixc(c, WHITE, 0.15f) : c);
            }
            g.end_shape();
        }
        static const int flat_of[12] = {0, 12, 2, 13, 4, 5, 14, 7, 15, 9, 16, 11};
        for (const auto& d : v) {
            if (!ok_names) break;
            int pc = track.notes[d.i].pitch % 12, q = flats ? flat_of[pc] : pc;
            float fs = std::min(50 * sc, std::max(23 * sc, ww * 0.74f)) * (d.b ? 0.84f : 1.0f);
            fs = std::max(18 * sc, std::min(fs, d.r.height * 1.05f));
            float k = fs / 84, cy = d.r.height < fs * 1.5f ? d.r.y + d.r.height / 2 : d.r.y + d.r.height - fs * 0.66f;
            DrawTexturePro(names, Rectangle{160.0f * q, 0, 160, 120}, Rectangle{d.r.x + d.r.width / 2 - 80 * k, cy - 60 * k, 160 * k, 120 * k}, Vector2{0, 0}, 0, WHITE);
        }
        g.rect(Rectangle{0, hitY, W, H - hitY}, bg1);
        float th = H - top();
        DrawTexturePro(world.texture, Rectangle{0, 0, (float)world.texture.width, -(float)world.texture.height}, Rectangle{0, top(), W, th}, Vector2{0, 0}, 0, WHITE);
        if (ok_title) g.tex(title, Rectangle{W / 2 - title.width * sc / 2, 236 * sc - title.height * sc / 2, title.width * sc, title.height * sc}, WHITE);
    }

    void shutdown(AnimContext&) override {
        g.unload();
        UnloadRenderTexture(world);
        if (has_font) UnloadFont(font);
    }
    friend Scene* make_hands3d_scene();
};

Scene* make_hands3d_scene() {
    auto* s = new Hands3DScene();
    std::ifstream f(piano_dir() + "/rest.bin", std::ios::binary);
    float p[75] = {0};
    f.read((char*)p, sizeof p);
    s->set_rest(p);
    return s;
}
