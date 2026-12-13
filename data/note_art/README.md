# Bibliothèque « Note Art »

**Un concept = un fichier `concepts/<id>.json`.** Le VPS choisit tout seul le concept du jour (saison d'abord, jamais deux
fois le même, mécaniques variées), rend la vidéo, la miniature, les textes, et publie. Pour alimenter la chaîne : ajouter
des fichiers, `check`, `git push`, puis `git pull` sur le VPS (inutile de redémarrer le service).

```bash
python scripts/note_art.py stock youtube_piano      # combien de vidéos d'avance
python scripts/note_art.py plan youtube_piano 30    # simulation des 30 prochains jours
python scripts/note_art.py check [id...]            # valide les fichiers (OBLIGATOIRE avant git push ; pip install fonttools)
python scripts/note_art.py sheet id1 id2 -o x.png   # planche des images, en quelques secondes
python engines/piano/local_test.py --concept <id>   # la vraie vidéo avec le son (PC)
python scripts/publish_now.py youtube_piano --animation note_art_short --concept <id> --dry-run   # VPS
```

Rythme actuel : 2 Shorts par jour et 2 longs par semaine, soit **60 Shorts et 9 longs par mois**.

## Champs communs

| Champ | Rôle |
|---|---|
| `mechanic` | la mécanique (tableau suivant) |
| `format` | `short` (vertical, 9-30 s) ou `long` (16:9, 60 s et plus) |
| `title` `description` `question` | textes YouTube en anglais ; la question invite à commenter (titre : 90 caractères max) |
| `hashtags` (2) `tags` (6 à 8) | propres au sujet ; les génériques (#piano...) sont ajoutés tout seuls |
| `header` | 2 lignes affichées dans la vidéo ; `badge` = 3e ligne (longs) |
| `music` | un air de `engines/piano/noteart_music.py`, ou une liste (longs) |
| `theme` | `night snow ocean rise space fire forest candy gold love sunrise` |
| `finale` | `{"picture": "🤯", "text": ["LIGNE 1", "LIGNE 2"], "trail": "⭐🎁"}` : la chute de l'histoire |
| `season` | facultatif, `["12-01", "12-25"]` : publié seulement dans ces dates |
| `until` | facultatif, `"2027-01-15"` : jamais après (concept lié à une année) |
| `priority` | facultatif, 1 à 3 : chances d'être tiré |
| `enabled` / `published` | `false` = en pause ; `"2026-12-13"` = déjà publié à la main |
| `bpm` | facultatif, `[départ, arrivée]` : accélération |
| `thumb` | **longs** : `{"text": "YOUR COUNTRY?", "center": "🤔", "left": ["flag:jp", "🍣"], "right": [...]}` |

Dessins : un emoji, deux ou trois emojis séparés par des espaces, `flag:fr`, `santa:😱` (avec bonnet), `tree` (final).
Interdits : emojis composés (familles, métiers, couleurs de peau, drapeaux emoji) ; `check` les signale.

## Mécaniques

Les cartes s'écrivent sur une ligne, champs séparés par ` ; `.

| Mécanique | Ce qu'on voit | Contenu | Exemple à copier |
|---|---|---|---|
| `counter` | un compteur monte, l'objet se remplit | `icon`, `label` (`"percent"` ou `{from, to, prefix, suffix}`) ou `values`, `faces` | `anger_meter`, `rich_counter` |
| `mission` | un stock à finir avant la fin du chrono, un obstacle | `count`, `icon` (ce qu'il faut finir), `hero`, `obstacle` | `pizza_mission` |
| `timeline` | une suite de cartes (échelle, histoire, époques) | `cards` : `dessin ; NOM ; valeur[ ; visage]`, `grow` | `ocean_to_moon`, `love_story` |
| `versus` | duel manche par manche, score | `a`, `b` : `dessin ; NOM` ; `rounds` : `emoji ; CRITÈRE ; valeur A ; valeur B ; A\|B\|=` | `cat_vs_dog` |
| `choice` | gauche ou droite ? | `pairs` : `dessin ; NOM \| dessin ; NOM` | `rather_food` |
| `odd_one` | trouver l'intrus, puis la réponse | `puzzles` : `🍎 🍅` (le commun, puis l'intrus) | `odd_faces` |
| `quiz` | deviner avant le 1 | `questions` : `indices ; RÉPONSE[ ; dessin]`, indice `mosaic:🦊` = image floue | `guess_movie`, `guess_flag` |
| `chase` | une poursuite, l'écart bouge | `runner`, `hunter`, `events` : `n° ; emoji ; TEXTE ; + ou -`, `caught` | `cat_mouse` |
| `tour` | un pays par carte | `stops` : `iso NOM[ ; emoji ou texte]`, `inserts` | `hello_languages` |
| `countdown` | grands chiffres | `from` ou `values`, `pics` | `rocket_launch` |
| `endless` | un corps sans fin, on attend la tête | `body`, `label`, `stickers` | `longest_cat` |
| `tower` | un empilement de plus en plus haut | `bottom`, `layers`, `top` : `NOM ; #couleur ; forme` | `giant_burger` |

## Titres, description, tags (référencement)

Règles tirées de 450 vidéos populaires du genre et des suggestions de recherche YouTube (13/12/2026) :

1. **Le sujet recherché en premier**, avec les mots exacts que les gens tapent (taper le début dans la barre YouTube et
   reprendre la suggestion) : « Guess the Movie **by Emoji** », « **Would You Rather: Christmas Edition** »,
   « Merry Christmas **in Different Languages** », « Universe **Size Comparison** ».
2. **« on Piano » dans tous les titres** : presque toutes les vidéos du genre qui percent l'ont (`check` le vérifie).
3. Puis la curiosité (« Who Wins? », « 0% → 100% », « STUCK AT 99% ») et 1 ou 2 emojis. 40 à 70 caractères, l'essentiel
   dans les 40 premiers (le reste est coupé sur téléphone).
4. `tags` : 6 à 8, le mot-clé principal en premier, puis ses variantes. Rien qui ne soit pas dans la vidéo.
5. Le titre doit tenir sa promesse : un clic déçu baisse la rétention, et c'est elle qui décide de la diffusion.
6. `hashtags` : 2 larges et liés au sujet ; `#piano #midiart` sont ajoutés. Les 3 premiers s'affichent près du titre.

La 1re ligne de la description (titre sans emojis + « Piano Note Art ») et l'explication du format sont automatiques.

## Ce qui fait un bon concept

- **Compris en une seconde, sans le son** : le `header` pose la question ou l'enjeu.
- Une raison de rester jusqu'au bout : un mystère, un score, une chute drôle dans `finale`.
- Pour l'international : anglais très simple, peu de mots, des chiffres vérifiés.
- Une question facile à laquelle répondre en commentaire (mon pays, mon camp, mon score).

## Régler d'après les statistiques

`settings.json` → `mechanic_weights` : 1 = normal, 2 = deux fois plus souvent, 0.3 = rare, 0 = presque jamais.
L'historique des concepts publiés vit sur le VPS (`data/note_art_history.json`, ignoré par git). Un concept dont le rendu
échoue deux fois est mis de côté (clé `_failed` de ce fichier).
