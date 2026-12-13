# Jeux musicaux (« playlists ») de tiktok_ItPiano

Une vidéo = 6 à 12 chansons très connues jouées au piano, 7 à 8 s chacune. À l'écran : un grand titre, un panneau qui se
remplit, le nom caché (« ? ? ? ») puis révélé. Durée 40 à 80 s. Le but : que les gens comparent leur score dans les commentaires.

- `hooks.json` : les passages (identifiant → fichier MIDI, **début exact** du refrain en secondes, nom affiché, artiste / thème, année).
- `concepts/<id>.json` : un jeu par fichier.
- `settings.json` (facultatif) : `{"kind_weights": {"duel": 2, "pick": 0.5}}`, à régler d'après les statistiques.

## Un concept

```json
{
 "kind": "duel",
 "title": ["WHICH SIDE", "WINS?"],
 "end": ["MOVIES OR GAMES?", "VOTE IN THE COMMENTS"],
 "accent": "#ffd23f",
 "columns": [{"name": "MOVIES", "color": "#ff4d6d"}, {"name": "GAMES", "color": "#38e08a"}],
 "caption": "Movies or games? 🎬🎮 Vote in the comments",
 "hashtags": ["#movies", "#gaming", "#videogames"],
 "songs": ["star_wars", {"hook": "mario", "name": "Super Mario"}, {"label": "1985", "hook": "take_on_me"}]
}
```

| Champ | Rôle |
|---|---|
| `kind` | `years` (une année par ligne), `test` (génération), `duel`, `quiz`, `levels`, `percent`, `pick` (choisis la tienne), `grid`, `sign` (mois, signe, lettre). Jamais deux fois de suite le même. |
| `title`, `end` | 2 lignes en majuscules, courtes (~18 caractères). `end` remplace le titre sur la dernière chanson : il pose LA question à commenter. |
| `columns` | duel : les chansons alternent gauche, droite, gauche... |
| `layout: "grid"` | 12 chansons en 2 colonnes, sans duel (mettre `sec` 4.6 à 6). |
| `show: "by"` | révèle l'artiste (ou le compositeur) au lieu du titre. |
| `sec`, `reveal` | durée d'un passage, instant où le nom apparaît (2,6 s par défaut ; ~1 s quand il n'y a rien à deviner : mois, signe). |
| `priority` | 1 à 3 : chances d'être tiré. |
| `season`, `until` | `["11-20", "12-25"]` (peut passer le Nouvel An) ; `"2027-01-10"` = plus jamais après. |
| `after` | id du concept à publier avant (2e partie). |
| `enabled: false` / `published: true` | jamais choisi / déjà publié à la main. |

## Ce qui marche (étude TikTok, décembre 2026)

- Le spectateur doit avoir quelque chose à PROUVER (son âge, sa génération, son score, son camp) : « How old are you? » 3,8 M de vues,
  « Are you unc? » 2,9 M, « You know the song but not the name » 2,4 M, « Try not to get nostalgic » 2 M.
- La 1re chanson est reconnue en moins de 2 s. Du plus facile au plus dur ; la dernière est une valeur sûre.
- Que des tubes : une chanson que seuls les fans connaissent fait partir les autres.
- Nos propres mots et nos propres listes : ne pas recopier la vidéo d'un autre compte.

## Ajouter un passage

1. Le fichier doit être dans `assets/library` (`python scripts/midi_library.py import ...`).
2. `python scripts/playlists.py melody "nom"` affiche les lettres de la mélodie toutes les 5 s : repérer le refrain et noter l'instant de sa 1re note.
3. Ajouter la ligne dans `hooks.json`, puis écouter avec un aperçu (`local_test.py`).

Avant chaque `git push` : `python scripts/playlists.py check`. Simulation : `python scripts/playlists.py plan tiktok_ItPiano 30`.
Vidéo complète sur le PC : `python engines/piano/local_test.py --style playlist --concept <id>`.
