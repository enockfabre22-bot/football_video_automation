// ============================================================================
//  barrace_scene.cpp — « Course en barres » (style des grands comptes TikTok de stats) : 3 à 5 joueurs (ou clubs),
//  une barre chacun qui grandit étape après étape (saison, âge, année), drapeau à gauche, visage rond au bout de la
//  barre, chiffre dans la barre, gain de l'étape dans une bulle blanche, classement qui se réordonne en direct.
//  Aucune simulation : tout vient de race.txt, écrit par barrace_prepare.py (instants calés sur la musique).
//
//  race.txt :  S|t|libellé|totaux après l'étape (v0,v1...)|gains de l'étape
//              F|couloir|chemin du drapeau
// ============================================================================
#include "fb_common.h"

namespace {

struct RaceStep { float t; std::string label; std::vector<int> tot, gain; };

class BarRaceScene : public FootballScene {
    std::vector<RaceStep> st;
    std::vector<std::vector<int>> rank;     // rang de chaque concurrent après chaque étape
    std::vector<int> rank0;
    std::vector<Texture2D> flags;
    int n = 3;
    float grow = 1.0f, step = 2.0f, end_t = 10;
    bool has_flags = false;
    // mise en page (calculée dans setup selon le nombre de barres)
    float top = 520, pitch = 220, bar_h = 112, R = 70, x0 = 160, L = 600;
    size_t next_step = 0;
    int cur_leader = -1;
    bool rolled = false, won = false;
    std::vector<float> pulse;               // dernier instant où le concurrent a marqué
    std::string note; Color note_col = WHITE; float note_t = -10;

    static constexpr float SWAP = 0.55f;    // durée d'un changement de place
    // zone sûre TikTok / Shorts : en haut les onglets (~170 px), en bas le pseudo, la légende et les hashtags (~420 px),
    // à droite la colonne d'icônes (x > ~930 entre y 800 et 1500) -> rien d'important hors de ces limites
    static constexpr float HEAD_Y = 300, STEP_Y = 484, PROG_Y = 552, CHART_Y0 = 616, CHART_Y1 = 1330, NOTE_Y = 1404, RIGHT = 912;

    static std::vector<int> ranks(const std::vector<int>& tot, const std::vector<int>& prev) {
        std::vector<int> o(tot.size());
        for (size_t i = 0; i < o.size(); ++i) o[i] = (int)i;
        std::stable_sort(o.begin(), o.end(), [&](int a, int b) { return tot[a] != tot[b] ? tot[a] > tot[b] : prev[a] < prev[b]; });
        std::vector<int> r(tot.size());
        for (size_t k = 0; k < o.size(); ++k) r[o[k]] = (int)k;
        return r;
    }
    static std::string num(int v) {
        std::string s = std::to_string(v);
        for (int i = (int)s.size() - 3; i > 0; i -= 3) s.insert(i, ",");
        return s;
    }
    int step_at(float t) const {
        int s = -1;
        for (size_t k = 0; k < st.size() && st[k].t <= t; ++k) s = (int)k;
        return s;
    }
    // valeur affichée (la barre grandit en douceur pendant `grow` secondes)
    float shown(int l, float t) const {
        int s = step_at(t);
        if (s < 0) return 0;
        float prev = s > 0 ? (float)st[s - 1].tot[l] : 0.0f;
        return lerpf(prev, (float)st[s].tot[l], ease_in_out((t - st[s].t) / grow));
    }
    float slot_y(float r) const { return top + pitch * (r + 0.5f); }
    float row_y(int l, float t) const {
        float y = slot_y((float)rank0[l]);
        for (size_t k = 0; k < st.size() && st[k].t + grow * 0.25f <= t; ++k)
            y = lerpf(y, slot_y((float)rank[k][l]), smooth01((t - st[k].t - grow * 0.25f) / SWAP));
        return y;
    }
    int leader_of(int s) const {
        if (s < 0) return -1;
        for (int l = 0; l < n; ++l) if (rank[s][l] == 0) return l;
        return -1;
    }
    float vmax(float t) const {
        float m = 0;
        for (int l = 0; l < n; ++l) m = std::max(m, shown(l, t));
        return m;
    }
    float bar_len(int l, float t) const {
        float m = vmax(t);
        return m > 0.01f ? L * shown(l, t) / m : 0.0f;
    }
    float outro_k(float t) const { return done_time >= 0 ? smooth01((t - done_time) / 0.45f) : 0.0f; }

public:
    void setup(AnimContext& ctx) override {
        n = (int)teams.size();
        flags.assign(n, Texture2D{});
        std::ifstream in(dir + "/race.txt");
        std::string line;
        auto ints = [](const std::string& s) { std::vector<int> v; for (auto& x : split(s, ',')) v.push_back(std::stoi(x)); return v; };
        while (std::getline(in, line)) {
            while (!line.empty() && line.back() == '\r') line.pop_back();
            auto f = split(line, '|');
            if (f.size() >= 5 && f[0] == "S") st.push_back({std::stof(f[1]), f[2], ints(f[3]), ints(f[4])});
            else if (f.size() >= 3 && f[0] == "F") {
                int l = std::stoi(f[1]);
                if (l >= 0 && l < n) { flags[l] = load_tex(dir + "/" + f[2]); has_flags = has_flags || flags[l].id; }
            }
        }
        grow = cfg.num("grow", 1.0f);
        step = cfg.num("step", 2.0f);
        // mise en page : les barres occupent la zone 520-1540, centrées
        pitch = std::min(206.0f, (CHART_Y1 - CHART_Y0) / n);
        bar_h = std::min(112.0f, pitch * 0.56f);
        top = (CHART_Y0 + CHART_Y1) * 0.5f - pitch * n * 0.5f;
        R = bar_h * 0.66f;
        x0 = has_flags ? 152 : 64;
        L = RIGHT - 104 - 2 * R - x0;                 // la bulle du leader s'arrête avant la colonne d'icônes
        rank0.resize(n);
        for (int i = 0; i < n; ++i) rank0[i] = i;
        std::vector<int> prev = rank0;
        for (const auto& s : st) { rank.push_back(ranks(s.tot, prev)); prev = rank.back(); }
        end_t = st.empty() ? 3 : st.back().t + grow;
        pulse.assign(n, -10);
        outro_len = cfg.num("outro", 5.0f);
        ctx.metric("thumb_time", end_t + 1.3);
        ctx.metric("steps", (double)st.size());
        printf("[FOOT] Course en barres : %d concurrents, %d étapes, fin à %.1f s\n", n, (int)st.size(), end_t);
    }
    void sim_step() override { if (sim_time >= end_t) sim_done = true; }

    void shutdown(AnimContext& ctx) override {
        for (auto& f : flags) if (f.id) UnloadTexture(f);
        FootballScene::shutdown(ctx);
    }

    void after_frame(AnimContext& ctx, float) override {
        float t = (float)ctx.time;
        while (next_step < st.size() && st[next_step].t <= t) {
            const RaceStep& s = st[next_step];
            bool last = next_step + 1 == st.size();
            int best = -1;
            for (int l = 0; l < n; ++l) {
                if (s.gain[l] <= 0) continue;
                pulse[l] = t;
                if (best < 0 || s.gain[l] > s.gain[best]) best = l;
            }
            if (best >= 0) sound(ctx, "pop", 4, 0.30f);
            // petites étincelles sur la plus grosse saison de l'étape
            if (best >= 0 && s.gain[best] >= 3)
                for (int l = 0; l < n; ++l)
                    if (s.gain[l] == s.gain[best]) fx.sparks(x0 + bar_len(l, t) + R, row_y(l, t), 10, teams[l].glow, 600, 0.8f);
            int lead = leader_of((int)next_step);
            bool any = false;
            for (int v : s.tot) any = any || v > 0;
            if (any && cur_leader >= 0 && lead != cur_leader && !last) {
                note = upper(teams[lead].name) + " " + cfg.str("lead_verb", "TAKES THE LEAD");
                note_col = teams[lead].glow; note_t = t + grow * 0.5f;
                sound(ctx, "whoosh_heavy", 1, 0.55f);
                sound(ctx, "crowd_cheer_small", 1, 0.45f);
            }
            if (any) cur_leader = lead;
            next_step++;
        }
        if (!rolled && st.size() > 1 && t > st[st.size() - 2].t + grow) { rolled = true; sound(ctx, "drumroll", 1, 0.5f); }
        if (done_time >= 0 && !won) {
            won = true;
            int w = leader_of((int)st.size() - 1);
            fx_win(w, x0 + bar_len(w, t) + R, row_y(w, t));
            sound(ctx, "impact_bass", 1, 0.85f); sound(ctx, "crowd_roar", 1, 0.9f);
        }
    }
    void fx_win(int w, float x, float y) {
        Color c = teams[w].glow;
        fx.shock(x, y, R, 700, 0.9f, FB_GOLD);
        fx.confetti(DW / 2, 360, 170, {FB_GOLD, WHITE, c, teams[w].c1}, 1400);
        kick_shake(14);
    }

    void draw_world(AnimContext& ctx) override {
        float t = (float)ctx.time;
        float ok = outro_k(t);
        int win = leader_of((int)st.size() - 1);
        std::vector<int> order(n);
        for (int i = 0; i < n; ++i) order[i] = i;
        // celui qui monte est dessiné au-dessus pendant un changement de place
        std::sort(order.begin(), order.end(), [&](int a, int b) { return row_y(a, t) > row_y(b, t); });
        for (int l : order) {
            const Team& tm = teams[l];
            float y = row_y(l, t), len = bar_len(l, t), v = shown(l, t);
            float dim = l == win ? 1.0f : 1.0f - 0.5f * ok;
            float p = clamp01(1 - (t - pulse[l]) / 0.35f);
            // piste discrète : l'échelle reste lisible
            g.rrect(Rectangle{x0, y - bar_h / 2, L + R, bar_h}, bar_h / 2, withA(WHITE, 0.055f * dim));
            // drapeau
            if (has_flags && flags[l].id) {
                float fw = std::min(100.0f, bar_h * 1.15f), fh = fw * 2 / 3;
                g.tex_center(flags[l], 84, y, fw, fh, withA(WHITE, dim));
            }
            // nom au-dessus de la barre
            TextStyle nm; nm.kind = F_BOLD; nm.size = std::min(40.0f, pitch * 0.215f); nm.spacing = 1; nm.shadow = 0.7f;
            draw_text(fonts, upper(tm.name), x0 + 6, y - bar_h / 2 - nm.size * 0.60f, nm, RIGHT - x0 - 40, 0.0f, dim);
            // barre : dégradé vertical, reflet, liseré clair
            float w = len + R;
            Color c = tm.c1;
            g.rrect_grad(Rectangle{x0, y - bar_h / 2, w, bar_h}, bar_h / 2, mulA(scalec(c, 1.12f), dim), mulA(scalec(c, 0.70f), dim));
            g.rrect(Rectangle{x0 + 8, y - bar_h / 2 + 6, std::max(0.0f, w - 16), bar_h * 0.30f}, bar_h * 0.15f, withA(WHITE, 0.17f * dim));
            g.rrect_line(Rectangle{x0, y - bar_h / 2, w, bar_h}, bar_h / 2, 1.4f, withA(WHITE, 0.35f * dim));
            // chiffre : dans la barre dès qu'elle est assez longue, sinon à droite du visage
            TextStyle vs; vs.size = bar_h * 0.66f; vs.spacing = 1; vs.outline = 3; vs.shadow = 0.4f;
            vs.size *= 1 + 0.12f * p * p;
            std::string txt = num((int)std::lround(v));
            float tw = text_width(fonts, txt, vs);
            float in = len > tw + 44 ? 1.0f : 0.0f;          // passage net : un fondu superposait les deux chiffres
            float fx_ = x0 + len + R;
            TextStyle vi = vs;                               // barre claire (Juventus, Real...) : chiffre foncé
            if (luma(c) > 0.72f) { vi.color = rgba(16, 20, 36); vi.outline = 0; vi.shadow = 0; }
            draw_text(fonts, txt, x0 + len - 14, y + 2, vi, 0, 1.0f, in * dim);
            draw_text(fonts, txt, fx_ + R + 16, y + 2, vs, 0, 0.0f, (1 - in) * dim);
            // visage au bout de la barre
            TokenFx f; f.scale = 1 + 0.10f * p * p + (l == win ? 0.08f * ok : 0); f.flash = 0.12f * p * p; f.alpha = dim;
            draw_token(g, tm, fx_, y, R, f);
            if (l == win && ok > 0) {
                float k = ease_out_back(clamp01((t - done_time) / 0.45f), 1.6f);
                if (const Texture2D* cr = icon("crown"))
                    g.tex_center(*cr, fx_, y - R * 1.08f - 30 * k - 6 * std::sin(t * 4), 96 * k, 76 * k, WHITE, -8);
            }
            // bulle du gain de l'étape
            int s = step_at(t);
            if (s >= 0 && st[s].gain[l] > 0 && ok <= 0) {
                float age = t - st[s].t, life = std::min(step - 0.12f, 1.7f);
                if (age < life) {
                    float k = ease_out_back(clamp01(age / 0.24f), 2.0f), a = clamp01(age / 0.08f) * (1 - smooth01((age - life + 0.25f) / 0.25f));
                    TextStyle bs; bs.size = 40 * k; bs.color = rgba(14, 18, 34); bs.shadow = 0; bs.spacing = 0.5f;
                    std::string b = "+" + num(st[s].gain[l]);
                    float bw = std::max(72.0f, text_width(fonts, b, bs) + 30), bh = 58 * k;
                    float bx = fx_ + R + 14 + (1 - in) * (tw + 18);
                    g.rrect(Rectangle{bx, y - bh / 2, bw * k, bh}, bh / 2, withA(WHITE, 0.96f * a));
                    draw_text(fonts, b, bx + bw * k / 2, y + 1, bs, 0, 0.5f, a);
                }
            }
        }
    }

    void draw_world_glow(AnimContext& ctx) override {
        float t = (float)ctx.time, ok = outro_k(t);
        int win = leader_of((int)st.size() - 1);
        for (int l = 0; l < n; ++l) {
            float y = row_y(l, t), len = bar_len(l, t), p = clamp01(1 - (t - pulse[l]) / 0.45f);
            float dim = l == win ? 1.0f : 1.0f - 0.6f * ok;
            g.rrect(Rectangle{x0 - 6, y - bar_h / 2 - 6, len + R + 12, bar_h + 12}, bar_h / 2 + 6, withA(teams[l].glow, (0.20f + 0.25f * p) * dim));
            draw_token_glow(g, teams[l], x0 + len + R, y, R, (0.30f + 0.45f * p) * dim + (l == win ? 0.6f * ok : 0));
        }
    }

    void draw_hud(AnimContext& ctx) override {
        float t = (float)ctx.time, ok = outro_k(t);
        header(t, HEAD_Y);
        // annonce d'un nouveau leader
        float age = t - note_t;
        if (age >= 0 && age < 1.5f && ok <= 0) {
            float k = ease_out_back(clamp01(age / 0.22f)), a = 1 - smooth01((age - 1.25f) / 0.25f);
            TextStyle s; s.size = 58; s.color = note_col; s.outline = 5; s.spacing = 2;
            draw_text(fonts, note, DW / 2 - 40, NOTE_Y - (1 - k) * 22, s, 860, 0.5f, a * clamp01(k));
        }
        // étape en cours (grand libellé en bas à droite) + barre de progression
        int s = step_at(t);
        bool waiting = st.size() > 1 && s == (int)st.size() - 2 && t > st[s].t + grow;
        std::string label = s >= 0 ? st[s].label : (st.empty() ? "" : st[0].label);
        std::string cap, big = label;
        size_t sp = label.rfind(' ');
        if (sp != std::string::npos) { cap = label.substr(0, sp); big = label.substr(sp + 1); }
        float since = s >= 0 ? t - st[s].t : 10;
        float pop = 1 + 0.10f * (1 - ease_out_cubic(clamp01(since / 0.3f)));
        float la = (s >= 0 ? 1.0f : 0.6f) * (1 - ok);
        TextStyle bl; bl.size = 112 * pop; bl.spacing = 2; bl.shadow = 0.5f; bl.outline = 4; bl.color = WHITE;
        if (waiting) bl.color = mixc(WHITE, FB_GOLD, 0.5f + 0.5f * std::sin(t * 9));
        TextStyle cs; cs.kind = F_BOLD; cs.size = 44; cs.spacing = 3; cs.color = withA(WHITE, 0.8f); cs.shadow = 0.5f;
        float wb = text_width(fonts, big, bl), wc = cap.empty() ? 0 : text_width(fonts, upper(cap), cs) + 22;
        float lx = DW / 2 - (wb + wc) / 2;
        if (!cap.empty()) draw_text(fonts, upper(cap), lx, STEP_Y + 14, cs, 0, 0.0f, la);
        draw_text(fonts, big, lx + wc, STEP_Y, bl, 0, 0.0f, la);
        float prog = st.size() > 1 ? clamp01((s + ease_in_out(clamp01(since / grow))) / (float)(st.size() - 1)) : 1;
        if (s < 0) prog = 0;
        const float px0 = 250, pw = 580;
        g.rrect(Rectangle{px0, PROG_Y - 4, pw, 8}, 4, withA(WHITE, 0.18f * (1 - ok)));
        g.rrect(Rectangle{px0, PROG_Y - 4, std::max(8.0f, pw * prog), 8}, 4, withA(FB_GOLD, 0.9f * (1 - ok)));
        g.disc(px0 + pw * prog, PROG_Y, 11, withA(WHITE, 1 - ok));
        if (!st.empty()) {
            TextStyle ps; ps.kind = F_BOLD; ps.size = 26; ps.color = withA(WHITE, 0.65f); ps.shadow = 0; ps.spacing = 1;
            draw_text(fonts, upper(st.front().label), px0 - 22, PROG_Y + 1, ps, 200, 1.0f, 1 - ok);
            draw_text(fonts, upper(st.back().label), px0 + pw + 22, PROG_Y + 1, ps, 200, 0.0f, 1 - ok);
        }
        // fin : phrase du vainqueur + appel à commenter
        if (done_time >= 0) {
            float o = t - done_time, k = ease_out_back(clamp01((o - 0.5f) / 0.4f));
            TextStyle w; w.size = 78; w.color = FB_GOLD; w.outline = 5; w.spacing = 2;
            draw_text(fonts, upper(cfg.str("win_line")), DW / 2, STEP_Y + 30 - (1 - k) * 22, w, 960, 0.5f, clamp01(k));
            float kc = clamp01((o - 1.1f) / 0.3f);
            if (kc > 0) {
                TextStyle c; c.kind = F_BOLD; c.size = 44 * (1 + 0.03f * std::sin(o * 7)); c.shadow = 0; c.color = rgba(12, 14, 24);
                std::string cta = upper(cfg.str("cta"));
                float cw = std::min(800.0f, text_width(fonts, cta, c) + 90);
                g.rrect(Rectangle{DW / 2 - 40 - cw / 2, NOTE_Y - 46, cw, 92}, 46, withA(WHITE, 0.97f * kc));
                draw_text(fonts, cta, DW / 2 - 40, NOTE_Y + 2, c, cw - 60, 0.5f, kc);
            }
        }
    }
};

}  // namespace

Scene* make_barrace_scene() { return new BarRaceScene(); }
