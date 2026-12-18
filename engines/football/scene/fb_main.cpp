// ============================================================================
//  fb_main.cpp — Point d'entrée du moteur foot : un seul binaire pour tous les formats,
//  create_scene() choisit la scène d'après scene.txt
//  (format=royale|rings|colorwar|marble|knockout|duel|bigmatch|timeline|barrace = Shorts 9:16, quiz|build = vidéos longues 16:9).
// ============================================================================
#include "fb_common.h"

Scene* make_quiz_scene();
Scene* make_bigmatch_scene();
Scene* make_timeline_scene();
Scene* make_build_scene();
Scene* make_barrace_scene();

Scene* create_scene() {
    Settings s;
    s.load(fb_dir() + "/scene.txt");
    std::string f = s.str("format", "royale");
    printf("[FOOT] Format : %s\n", f.c_str());
    if (f == "quiz" || f == "build") {   // vidéos longues : espace de conception paysage
        DW = 1920.0f;
        DH = 1080.0f;
        return f == "quiz" ? make_quiz_scene() : make_build_scene();
    }
    if (f == "rings") return make_rings_scene();
    if (f == "colorwar") return make_colorwar_scene();
    if (f == "marble") return make_marble_scene();
    if (f == "knockout") return make_knockout_scene();
    if (f == "duel") return make_duel_scene();
    if (f == "bigmatch") return make_bigmatch_scene();
    if (f == "timeline") return make_timeline_scene();
    if (f == "barrace") return make_barrace_scene();
    return make_royale_scene();
}
