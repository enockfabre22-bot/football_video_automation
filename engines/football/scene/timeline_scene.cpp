// ============================================================================
//  timeline_scene.cpp — « Course historique » : les vrais résultats défilent année après année, chaque
//  équipe avale les siens (victoires, titres...), les rubans se croisent à chaque changement de leader et
//  la courbe de l'avance se dessine en direct. Aucune simulation : tout vient de timeline.txt, écrit par
//  timeline_prepare.py (instants en secondes de vidéo, calés sur la musique).
//
//  timeline.txt :  B|t0|t1|libellé|v0,v1,...           bloc de départ (« 1902-1999 »), compté de t0 à t1
//                  E|t|équipe (-1 = nul)|année|texte de la carte|fort (0/1)|annonce|valeur (1)|image (-1 = écusson)
//                  I|chemin                           images des cartes (club de la saison, drapeau...), numérotées
// ============================================================================
#include "fb_common.h"

namespace {

struct TlEvent { float t; int lane; std::string year, score; bool big; std::string note; int value = 1, img = -1; };
struct TlSwap { float t; std::vector<int> rank; };   // rang de chaque équipe à partir de t

class TimelineScene : public FootballScene {
    std::vector<TlEvent> ev;
    std::vector<TlSwap> swaps;
    std::vector<std::vector<int>> totals;   // totaux après chaque événement
    std::vector<int> base;
    std::vector<Texture2D> imgs;
    bool lanes_mode = false;                // 3 équipes et plus : nom et total posés sur le ruban
    int max_value = 1;
    float b0 = 0.5f, b1 = 2.0f;
    std::string block_label;
    int n = 2;
    float speed = 430, head_x = 300, top_y = 752, gap_y = 340, tok_r = 98;
    float end_t = 10;
    size_t next_ev = 0;
    bool block_started = false, finale = false;
    std::vector<float> pulse;               // dernier instant où l'équipe a marqué
    float last_toast = -10, lead_t = -10;
    std::string note; Color note_col = WHITE; float note_t = -10;

    static constexpr float SWAP = 0.75f;    // durée d'un croisement de rubans

    static std::vector<int> ranks(const std::vector<int>& tot, const std::vector<int>& prev) {
        std::vector<int> o(tot.size());
        for (size_t i = 0; i < o.size(); ++i) o[i] = (int)i;
        // à égalité, l'équipe déjà devant le reste (pas de croisement inutile)
        std::stable_sort(o.begin(), o.end(), [&](int a, int b) {
            return tot[a] != tot[b] ? tot[a] > tot[b] : prev[a] < prev[b]; });
        std::vector<int> r(tot.size());
        for (size_t k = 0; k < o.size(); ++k) r[o[k]] = (int)k;
        return r;
    }
    float slot_y(float rank) const { return top_y + rank * gap_y; }
    // position verticale de l'équipe à l'instant t (fonction pure : sert aussi à dessiner le ruban et les cartes)
    float lane_y(int l, float t) const {
        float y = slot_y((float)swaps[0].rank[l]);
        for (size_t k = 1; k < swaps.size() && swaps[k].t <= t; ++k)
            y = lerpf(y, slot_y((float)swaps[k].rank[l]), smooth01((t - swaps[k].t) / SWAP));
        return y;
    }
    float event_y(const TlEvent& e) const {
        return e.lane >= 0 ? lane_y(e.lane, e.t) : slot_y((n - 1) * 0.5f);
    }
    // carte encore loin de l'écusson : droite sur sa ligne, même si un croisement est en cours à son arrivée
    float card_y(const TlEvent& e, float dist) const {
        if (e.lane < 0) return event_y(e);
        size_t k = 0;
        while (k + 1 < swaps.size() && swaps[k + 1].t < e.t - 0.01f) ++k;
        return lerpf(event_y(e), slot_y((float)swaps[k].rank[e.lane]), smooth01(dist / 150));
    }
    int count_at(int l, float t) const {
        if (t < b1) return (int)std::lround(base[l] * ease_in_out(clamp01((t - b0) / std::max(0.1f, b1 - b0))));
        int c = base[l];
        for (size_t k = 0; k < ev.size() && ev[k].t <= t; ++k) c = totals[k][l];
        return c;
    }
    // total affiché : les grosses valeurs (buts d'une saison) défilent au lieu de sauter
    int shown_at(int l, float t) const {
        if (t < b1 || max_value < 4) return count_at(l, t);
        int prev = base[l], cur = base[l]; float te = -10;
        for (size_t k = 0; k < ev.size() && ev[k].t <= t; ++k)
            if (ev[k].lane == l) { prev = cur; cur = totals[k][l]; te = ev[k].t; }
        return (int)std::lround(lerpf((float)prev, (float)cur, ease_out_cubic(clamp01((t - te) / 0.30f))));
    }
    static std::string num(int v) {
        std::string s = std::to_string(v);
        for (int i = (int)s.size() - 3; i > 0; i -= 3) s.insert(i, ",");
        return s;
    }
    int leader(const std::vector<int>& tot) const {   // -1 = égalité en tête
        int b = 0; bool tie = false;
        for (int i = 1; i < n; ++i) { if (tot[i] > tot[b]) { b = i; tie = false; } else if (tot[i] == tot[b]) tie = true; }
        return tie ? -1 : b;
    }

    // ruban lisse : bandes verticales de quads avec bord adouci
    void ribbon(int l, float t, float half, bool glow) {
        const Team& tm = teams[l];
        Color cols[3] = {tm.c1, tm.c2, tm.glow};
        if (luma(tm.c2) < 0.12f) cols[1] = mixc(tm.c1, rgba(20, 22, 34), 0.75f);
        // points du ruban et normales : les bords sont décalés perpendiculairement à la courbe
        const float dx = 5;
        int np = (int)(head_x / dx) + 3;
        std::vector<Vector2> P(np), N(np);
        for (int i = 0; i < np; ++i) P[i] = {head_x - i * dx, lane_y(l, t - i * dx / speed)};
        for (int i = 0; i < np; ++i) {
            Vector2 a = P[std::max(0, i - 1)], b = P[std::min(np - 1, i + 1)];
            float tx = a.x - b.x, ty = a.y - b.y, L = std::max(1e-3f, len2(tx, ty));
            N[i] = {-ty / L, tx / L};
        }
        rlSetTexture(g.white.id);
        rlBegin(RL_QUADS);
        for (int i = 0; i + 1 < np; ++i) {
            float xa = P[i].x, h = half;
            float shine = 0.86f + 0.14f * std::sin(xa * 0.022f - t * 5.0f + l * 1.7f);
            float fade = clamp01(0.25f + 0.75f * xa / head_x);
            auto quad = [&](float o0, float o1, Color c, float a0, float a1) {
                Color c0 = withA(scalec(c, shine), a0 * fade), c1 = withA(scalec(c, shine), a1 * fade);
                rlColor4ub(c0.r, c0.g, c0.b, c0.a); rlTexCoord2f(0, 0); rlVertex2f(P[i + 1].x + N[i + 1].x * o0, P[i + 1].y + N[i + 1].y * o0);
                rlColor4ub(c1.r, c1.g, c1.b, c1.a); rlTexCoord2f(0, 1); rlVertex2f(P[i + 1].x + N[i + 1].x * o1, P[i + 1].y + N[i + 1].y * o1);
                rlColor4ub(c1.r, c1.g, c1.b, c1.a); rlTexCoord2f(1, 1); rlVertex2f(P[i].x + N[i].x * o1, P[i].y + N[i].y * o1);
                rlColor4ub(c0.r, c0.g, c0.b, c0.a); rlTexCoord2f(1, 0); rlVertex2f(P[i].x + N[i].x * o0, P[i].y + N[i].y * o0);
            };
            if (glow) { quad(-h, 0, tm.glow, 0.0f, 0.34f); quad(0, h, tm.glow, 0.34f, 0.0f); continue; }
            quad(-h - 1.6f, -h, cols[0], 0, 1);
            quad(-h, -h * 0.34f, cols[0], 1, 1);
            quad(-h * 0.34f, h * 0.34f, cols[1], 1, 1);
            quad(h * 0.34f, h, cols[2], 1, 1);
            quad(h, h + 1.6f, cols[2], 1, 0);
            quad(-h, -h * 0.66f, WHITE, 0.30f, 0.0f);   // reflet
        }
        rlEnd();
        rlSetTexture(0);
    }

    void crest(const Team& tm, float x, float y, float box, float a = 1) {
        if (!tm.has_logo) return;
        float w = tm.logo_aspect >= 1 ? box : box * tm.logo_aspect, h = tm.logo_aspect >= 1 ? box / tm.logo_aspect : box;
        g.tex_center(tm.logo, x, y, w, h, withA(WHITE, a));
    }

public:
    void setup(AnimContext& ctx) override {
        n = (int)teams.size();
        std::ifstream in(dir + "/timeline.txt");
        std::string line;
        base.assign(n, 0);
        while (std::getline(in, line)) {
            while (!line.empty() && line.back() == '\r') line.pop_back();
            auto f = split(line, '|');
            if (f.size() >= 5 && f[0] == "B") {
                b0 = std::stof(f[1]); b1 = std::stof(f[2]); block_label = f[3];
                auto v = split(f[4], ',');
                for (int i = 0; i < n && i < (int)v.size(); ++i) base[i] = std::stoi(v[i]);
            } else if (f.size() >= 6 && f[0] == "E") {
                ev.push_back({std::stof(f[1]), std::stoi(f[2]), f[3], f[4], f[5] == "1", f.size() > 6 ? f[6] : "",
                              f.size() > 7 ? std::stoi(f[7]) : 1, f.size() > 8 ? std::stoi(f[8]) : -1});
                max_value = std::max(max_value, ev.back().value);
            } else if (f.size() >= 2 && f[0] == "I") {
                Texture2D tx = LoadTexture((dir + "/" + f[1]).c_str());
                if (tx.id) { GenTextureMipmaps(&tx); SetTextureFilter(tx, TEXTURE_FILTER_TRILINEAR); }
                imgs.push_back(tx);
            }
        }
        lanes_mode = n > 2;
        if (lanes_mode) {                                    // les rubans occupent toute la hauteur utile
            // zone sûre TikTok / Shorts : rien sous y ~1420 (légende, hashtags) -> rubans entre ~650 et ~1330
            gap_y = std::min(250.0f, 680.0f / (n - 1));
            top_y = 990 - gap_y * (n - 1) * 0.5f;
            tok_r = std::min(96.0f, gap_y * 0.43f);
            head_x = 452;
        }
        speed = cfg.num("speed", speed);
        std::vector<int> tot = base, prev(n);
        for (int i = 0; i < n; ++i) prev[i] = i;
        swaps.push_back({-100, ranks(base, prev)});
        for (const auto& e : ev) {
            if (e.lane >= 0) tot[e.lane] += e.value;
            totals.push_back(tot);
            auto r = ranks(tot, swaps.back().rank);
            if (r != swaps.back().rank) swaps.push_back({e.t, r});
        }
        end_t = ev.empty() ? 3 : ev.back().t;
        pulse.assign(n, -10);
        outro_len = cfg.num("outro", 4.2f);
        ctx.metric("thumb_time", end_t + 0.9);
        ctx.metric("events", (double)ev.size());
        printf("[FOOT] Course historique : %d événements, %d croisements, fin à %.1f s\n", (int)ev.size(), (int)swaps.size() - 1, end_t);
    }
    void sim_step() override { if (sim_time >= end_t) sim_done = true; }

    void after_frame(AnimContext& ctx, float) override {
        float t = (float)ctx.time;
        if (!block_started && t >= b0) { block_started = true; sound(ctx, "whoosh_long", 1, 0.5f); }
        while (next_ev < ev.size() && ev[next_ev].t <= t) {
            const TlEvent& e = ev[next_ev];
            bool last = next_ev + 1 == ev.size();
            const std::vector<int>& prev = next_ev ? totals[next_ev - 1] : base;
            float y = event_y(e);
            if (e.lane >= 0) {
                pulse[e.lane] = t;
                Color c = teams[e.lane].glow;
                fx.sparks(head_x + tok_r * 0.8f, y, e.big ? 34 : 14, c, e.big ? 1100 : 700);
                if (e.big) { fx.shock(head_x, y, tok_r, tok_r * 3.2f, 0.6f, FB_GOLD); kick_shake(9); }
                int a = leader(prev), b = leader(totals[next_ev]);
                if (b >= 0 && a != b && !last) {
                    // vrai changement de leader : le précédent leader net était l'autre équipe
                    int old = -1;
                    for (int k = (int)next_ev - 1; k >= 0 && old < 0; --k) old = leader(totals[k]);
                    if (old < 0) old = leader(base);
                    if (old != b && (!lanes_mode || old >= 0)) {
                        note = upper(teams[b].name) + " " + cfg.str("lead_verb", "TAKE THE LEAD"); note_col = teams[b].glow; note_t = t;
                        sound(ctx, "crowd_cheer", 1, 0.8f); sound(ctx, "whoosh_heavy", 1, 0.7f);
                        fx.shock(head_x, y, tok_r, tok_r * 4, 0.8f, c); kick_shake(12);
                    }
                }
                if (!e.note.empty() && t - note_t > 1.1f && !last) {
                    note = e.note; note_col = FB_GOLD; note_t = t;
                    sound(ctx, "crowd_cheer_small", 1, 0.6f);
                }
                if (n == 2 && totals[next_ev][0] == totals[next_ev][1] && !last) {
                    note = "LEVEL! " + num(totals[next_ev][0]) + " - " + num(totals[next_ev][1]);
                    note_col = WHITE; note_t = t; sound(ctx, "crowd_ooh", 1, 0.7f);
                }
            }
            if (last) {                                      // dernier résultat : la fête aux couleurs du leader
                int w = leader(totals[next_ev]);
                Color c = w >= 0 ? teams[w].glow : FB_GOLD;
                fx.shock(head_x, w >= 0 ? lane_y(w, t) : y, tok_r, 900, 1.0f, c); kick_shake(26);
                std::vector<Color> cols = {FB_GOLD, WHITE, c};
                if (w >= 0) { cols.push_back(teams[w].c1); cols.push_back(teams[w].c2); }
                fx.confetti(DW / 2, 520, 190, cols, 1500);
                sound(ctx, "impact_bass", 1, 0.9f); sound(ctx, "crowd_roar", 1, 1.0f);
            }
            next_ev++;
        }
        if (!finale && ev.size() > 1 && t > ev[ev.size() - 2].t + 0.3f) { finale = true; sound(ctx, "drumroll", 1, 0.55f); }
    }

    // cartes de résultats qui arrivent de la droite
    void draw_cards(float t) {
        std::string last_year;
        const float fit = lanes_mode ? std::min(1.0f, gap_y * 0.84f / 168) : 1.0f, ry = top_y - (lanes_mode ? tok_r + 62 : 248);
        float year_x = -1000;                                // dernier repère dessiné (pas de dates superposées)
        for (size_t k = 0; k < ev.size(); ++k) {
            const TlEvent& e = ev[k];
            bool new_year = e.year != last_year;
            last_year = e.year;
            float x = head_x + tok_r * 0.7f + (e.t - t) * speed;
            if (x > DW + 170) break;
            if (e.t < t - 0.02f) continue;
            float y = card_y(e, x - head_x - tok_r * 0.7f);
            float near = clamp01((x - head_x - tok_r * 0.7f) / 70);   // aspirée par l'écusson
            float s = 0.35f + 0.65f * near;
            s *= fit;
            if (k + 1 == ev.size() && ev.size() > 1) {       // le dernier résultat se fait attendre
                float bl = 1 + 0.05f * std::sin(t * 9);
                g.rect(Rectangle{x - 1.5f, ry + 34, 3, slot_y((float)n - 1) - ry + 60}, withA(FB_GOLD, 0.45f * near));
                TextStyle yr; yr.size = 54 * bl; yr.spacing = 1; yr.color = FB_GOLD; yr.outline = 3;
                draw_text(fonts, cfg.str("last_label", "THE LATEST"), x, ry, yr, 0, 0.5f, near);
            } else if (new_year && x - year_x > 130) {
                year_x = x;
                g.rect(Rectangle{x - 1, ry + 34, 2, slot_y((float)n - 1) - ry + 60}, withA(WHITE, 0.16f * near));
                TextStyle yr; yr.kind = F_DISPLAY; yr.size = e.year.size() > 4 ? 44 : 54; yr.spacing = 1; yr.color = rgba(232, 238, 255);
                draw_text(fonts, e.year, x, ry, yr, 0, 0.5f, near);
            }
            float w = 138 * s, h = 168 * s;
            if (e.lane < 0) {
                w = 104 * s; h = 78 * s;
                const float da = lanes_mode ? near : clamp01((x - 560) / 90);   // s'efface avant d'atteindre les textes
                if (da <= 0) continue;
                g.rrect(Rectangle{x - w / 2, y - h / 2, w, h}, 20 * s, withA(rgba(58, 64, 84), 0.92f * da));
                g.rrect_line(Rectangle{x - w / 2, y - h / 2, w, h}, 20 * s, 1.6f, withA(rgba(170, 178, 200), 0.7f * da));
                TextStyle st; st.size = 42 * s; st.color = rgba(214, 220, 236); st.shadow = 0;
                draw_text(fonts, e.score, x, y, st, 0, 0.5f, da);
                continue;
            }
            const Team& tm = teams[e.lane];
            Color edge = e.big ? FB_GOLD : tm.glow;
            g.glow_at(x, y, h * 0.95f, withA(edge, e.big ? 0.5f : 0.28f));
            g.rrect_grad(Rectangle{x - w / 2, y - h / 2, w, h}, 26 * s, rgba(250, 251, 255), rgba(206, 213, 230));
            g.rrect_line(Rectangle{x - w / 2, y - h / 2, w, h}, 26 * s, (e.big ? 5.5f : 4.0f) * s, edge);
            if (e.img >= 0 && e.img < (int)imgs.size() && imgs[e.img].id) {
                const Texture2D& im = imgs[e.img];
                float as = (float)im.width / std::max(1, im.height), b = 92 * s;
                g.tex_center(im, x, y - 24 * s, as >= 1 ? b : b * as, as >= 1 ? b / as : b, WHITE);
            } else crest(tm, x, y - 24 * s, 92 * s);
            TextStyle st; st.size = 56 * s; st.color = rgba(14, 17, 32); st.shadow = 0;
            draw_text(fonts, e.score, x, y + 54 * s, st, 126 * s);
        }
        // bloc de départ : tout ce qui précède, avalé d'un coup
        if (t < b1 && !block_label.empty()) {
            float k = clamp01((t - b0) / (b1 - b0));
            for (int l = 0; l < n; ++l) {
                float y = lane_y(l, 0);
                int rows = std::max(1, std::min(7, (int)(gap_y * 0.8f / 40))), total = std::min(base[l], rows * (lanes_mode ? 10 : 12));
                int left = base[l] > 0 ? (int)std::lround(total * (1 - count_at(l, t) / (float)base[l])) : 0;
                for (int i = 0; i < left; ++i) {
                    int q = total - left + i;                     // les balles avancent colonne par colonne
                    float bx = head_x + tok_r + 46 + (i / rows) * 44.0f + (1 - ease_out_cubic((t + 0.35f) / 0.5f)) * 60;
                    float by = y + ((q % rows) - (rows - 1) * 0.5f) * 40.0f;
                    if (const Texture2D* b = icon("ball")) g.tex_center(*b, bx, by, 35, 35, WHITE, q * 40.0f + t * 60);
                }
            }
            TextStyle st; st.size = 60; st.color = FB_GOLD; st.spacing = 2; st.outline = 4;
            draw_text(fonts, block_label, lanes_mode ? 780 : 690, ry, st, 0, 0.5f, 1 - smooth01((k - 0.85f) / 0.15f));
        }
    }

    void draw_world(AnimContext& ctx) override {
        float t = (float)ctx.time;
        draw_cards(t);
        // le leader est dessiné au-dessus
        std::vector<int> order(n);
        for (int i = 0; i < n; ++i) order[i] = i;
        std::sort(order.begin(), order.end(), [&](int a, int b) { return lane_y(a, t) > lane_y(b, t); });
        for (int l : order) ribbon(l, t, lanes_mode ? tok_r * 0.56f : 34, false);
        std::vector<int> cnt(n);
        for (int i = 0; i < n; ++i) cnt[i] = shown_at(i, t);
        int lead = leader(cnt), best = *std::max_element(cnt.begin(), cnt.end());
        for (int l : order) {
            float y = lane_y(l, t), p = clamp01(1 - (t - pulse[l]) / 0.32f);
            TokenFx f; f.scale = 1 + 0.13f * p * p; f.flash = 0.10f * p * p;
            draw_token(g, teams[l], head_x, y, tok_r, f);
        }
        for (int l : order) {
            float y = lane_y(l, t), p = clamp01(1 - (t - pulse[l]) / 0.32f);
            float ns = 1 + 0.22f * p * p;
            // pendant un croisement, l'équipe qui recule efface son texte (pas de chiffres superposés)
            float ta = 1;
            for (int o : order) if (o != l && cnt[o] > cnt[l]) ta = std::min(ta, clamp01((std::fabs(lane_y(o, t) - y) - gap_y * 0.4f) / (gap_y * 0.3f)));
            TextStyle c; c.size = (lanes_mode ? std::min(112.0f, gap_y * 0.50f) : 138) * ns; c.outline = 5; c.spacing = 1;
            c.color = lead == l ? FB_GOLD : WHITE;
            if (lanes_mode) {                                // nom et total sur le ruban, à gauche du jeton
                float rx = head_x - tok_r - 16, cw = text_width(fonts, num(cnt[l]), c);
                draw_text(fonts, num(cnt[l]), rx, y, c, 0, 1.0f, ta);
                TextStyle nm; nm.size = std::min(50.0f, gap_y * 0.34f); nm.outline = 4; nm.spacing = 1;
                draw_text(fonts, upper(teams[l].name), 26, y, nm, rx - cw - 26 - 18, 0.0f, ta);
                continue;
            }
            float ty = y - tok_r - 66;
            TextStyle nm; nm.size = 62; nm.outline = 4; nm.spacing = 1.5f;
            draw_text(fonts, upper(teams[l].name), 64, ty - 6, nm, 420, 0.0f, ta);
            float nw = std::min(420.0f, text_width(fonts, upper(teams[l].name), nm));
            draw_text(fonts, num(cnt[l]), 64 + nw + 34, ty - 14, c, 0, 0.0f, ta);
            if (t > b1 && cnt[l] < best) {
                TextStyle bh; bh.size = 38; bh.color = rgba(255, 96, 104); bh.outline = 3; bh.spacing = 1;
                std::string s = num(best - cnt[l]) + " BEHIND";
                draw_text(fonts, s, 64 + nw + 34 + text_width(fonts, num(cnt[l]), c) + 28, ty + 14, bh, 0, 0.0f, ta);
            }
        }
        if (n == 2) draw_lead_curve(t);
    }

    // courbe de l'avance (2 équipes) : au-dessus de l'axe = équipe 0 devant, en dessous = équipe 1
    void draw_lead_curve(float t) {
        const float x0 = 84, x1 = 900, py0 = 1232, ph = 150;   // à gauche de la colonne d'icônes TikTok
        int up = std::max(0, base[0] - base[1]), dn = std::max(0, base[1] - base[0]);
        // saison par saison : un point seulement quand les deux équipes ont eu leur carte de l'année
        auto mid = [&](size_t k) { return max_value > 1 && k + 1 < ev.size() && ev[k + 1].year == ev[k].year; };
        for (size_t k = 0; k < totals.size(); ++k)
            if (!mid(k)) { up = std::max(up, totals[k][0] - totals[k][1]); dn = std::max(dn, totals[k][1] - totals[k][0]); }
        up = std::max(up, 2); dn = std::max(dn, 2);
        const float unit = ph / (up + dn), yc = py0 + unit * up;
        g.rrect(Rectangle{x0 - 34, py0 - 22, x1 - x0 + 68, ph + 44}, 30, withA(rgba(8, 11, 24), 0.62f));
        g.rect(Rectangle{x0, yc - 1, x1 - x0 - 60, 2}, withA(WHITE, 0.35f));
        TextStyle st; st.kind = F_BOLD; st.size = 25; st.shadow = 0; st.color = withA(WHITE, 0.72f); st.spacing = 2;
        draw_text(fonts, cfg.str("curve_label", "WHO IS AHEAD?"), x1 - 70, yc < py0 + 50 ? py0 + ph - 2 : py0 + 4, st, 0, 1.0f);
        const float ic = clampf(yc, py0 + 42, py0 + ph - 38);      // les deux images restent dans le cadre
        crest(teams[0], x1 - 8, ic - 32, 50);
        crest(teams[1], x1 - 8, ic + 28, 50);
        float span = std::max(1.0f, end_t - b1);
        auto px = [&](float tt) { return x0 + (x1 - x0 - 60) * clamp01((tt - b1) / span); };
        float d = (float)(base[0] - base[1]), xp = px(b1);
        if (t < b1) d *= clamp01((t - b0) / (b1 - b0));
        auto bar = [&](float xa, float xb, float v) {
            if (xb <= xa || v == 0) return;
            Color c = v > 0 ? teams[0].glow : teams[1].glow;
            float h = unit * std::fabs(v);
            g.rect(Rectangle{xa, v > 0 ? yc - h : yc, xb - xa, h}, withA(c, 0.42f));
        };
        float yp = yc - unit * d;
        for (size_t k = 0; k < ev.size() && ev[k].t <= t; ++k) {
            if (mid(k)) continue;
            float x = px(ev[k].t);
            float nd = (float)(totals[k][0] - totals[k][1]), y = yc - unit * nd;
            bar(xp, x, d);
            Color c = d > 0 ? teams[0].glow : d < 0 ? teams[1].glow : WHITE;
            DrawLineEx(Vector2{xp, yp}, Vector2{x, yp}, 5, c);
            DrawLineEx(Vector2{x, yp}, Vector2{x, y}, 5, nd > d ? teams[0].glow : teams[1].glow);
            d = nd; xp = x; yp = y;
        }
        float x = px(t);
        bar(xp, x, d);
        Color c = d > 0 ? teams[0].glow : d < 0 ? teams[1].glow : WHITE;
        DrawLineEx(Vector2{xp, yp}, Vector2{x, yp}, 5, c);
        g.disc(x, yp, 11, WHITE);
        g.disc(x, yp, 7, c);
    }

    void draw_world_glow(AnimContext& ctx) override {
        float t = (float)ctx.time;
        for (int l = 0; l < n; ++l) {
            ribbon(l, t, lanes_mode ? tok_r * 0.85f : 62, true);
            float p = clamp01(1 - (t - pulse[l]) / 0.45f);
            draw_token_glow(g, teams[l], head_x, lane_y(l, t), tok_r, 0.32f + 0.40f * p);
        }
    }

    void draw_hud(AnimContext& ctx) override {
        float t = (float)ctx.time;
        header(t, 280);
        float age = t - note_t;
        if (age >= 0 && age < 1.5f && t < end_t) {
            float k = ease_out_back(clamp01(age / 0.22f)), a = 1 - smooth01((age - 1.25f) / 0.25f);
            TextStyle st; st.size = 62; st.color = note_col; st.outline = 5; st.spacing = 2;
            draw_text(fonts, note, DW / 2, 442 - (1 - k) * 22, st, 980, 0.5f, a * clamp01(k));
        }
        if (done_time >= 0) {
            float o = t - done_time, k = ease_out_back(clamp01((o - 0.7f) / 0.4f));
            TextStyle st; st.size = 82; st.color = FB_GOLD; st.outline = 5; st.spacing = 2;
            draw_text(fonts, upper(cfg.str("win_line")), DW / 2, 442 - (1 - k) * 22, st, 980, 0.5f, clamp01(k));
            float kc = clamp01((o - 1.3f) / 0.3f);
            if (kc > 0) {
                TextStyle c; c.kind = F_BOLD; c.size = 42 * (1 + 0.03f * std::sin(o * 7)); c.shadow = 0; c.color = rgba(12, 14, 24);
                std::string cta = upper(cfg.str("cta"));
                float w = std::min(980.0f, text_width(fonts, cta, c) + 80);
                g.rrect(Rectangle{DW / 2 - w / 2, 1450 - 42, w, 84}, 42, withA(WHITE, 0.97f * kc));
                draw_text(fonts, cta, DW / 2, 1452, c, w - 60, 0.5f, kc);
            }
        }
    }
};

}  // namespace

Scene* make_timeline_scene() { return new TimelineScene(); }
