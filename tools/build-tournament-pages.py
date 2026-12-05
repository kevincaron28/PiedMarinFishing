# -*- coding: utf-8 -*-
"""Écrit une fiche par tournoi dans tournois/, à partir du répertoire.

Les 34 tournois du guide vivent tous sur UNE adresse. Quelqu'un qui cherche
« Tournoi Destroyer 2026 inscription » ne trouve donc rien : Google n'a qu'une
page à offrir, et elle parle de 34 tournois à la fois. Une fiche par tournoi
répond à ces recherches précises.

Le français est écrit en dur dans le HTML — c'est lui que lisent les robots —
et l'anglais voyage dans des attributs data-en qu'assets/js/tournament-page.js
échange au clic. Rien n'est rendu en JavaScript.

    python3 tools/build-tournament-pages.py

À relancer après toute modification de data/quebec-tournaments.json, puis
enchaîner avec build-structured-data.py et build-sitemap.py.

SEUIL — une fiche mince nuit plus qu'elle n'aide. Un tournoi n'a droit à sa
page que s'il atteint SCORE_MIN sur les dix champs qui intéressent un lecteur.
Les étapes de circuit sont couvertes sur la page de leur circuit plutôt que
d'avoir chacune la leur : « Deuxième des quatre étapes » ne fait pas une page.
Une étape orpheline (circuit absent ou sous le seuil) redevient éligible.
"""
import datetime
import io
import json
import os
import re
import importlib.util

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(REPO, "tournois")
SITE = "https://piedmarinfishing.com"
TODAY = datetime.date.today().isoformat()
SCORE_MIN = 6

FIELDS = ["location", "species", "organizer", "link", "notes"]
SPEC_FIELDS = ["fee", "teamSize", "hours", "format", "deadline"]
# Un salon n'a ni espèce ciblée, ni équipe, ni épreuve, ni date limite : le
# noter sur ces dix champs-là revenait à le condamner pour des cases qui ne le
# concernent pas. On le juge donc sur les six qui s'appliquent, avec le même
# seuil proportionnel (60 %).
SHOW_FIELDS = ["location", "organizer", "link", "notes"]
SHOW_SPEC_FIELDS = ["fee", "hours"]
SHOW_SCORE_MIN = 4

# Le JSON-LD Event est déjà écrit et testé ailleurs : on l'importe plutôt que
# d'en tenir une deuxième version qui finirait par diverger.
_spec = importlib.util.spec_from_file_location(
    "structured", os.path.join(REPO, "tools", "build-structured-data.py"))
structured = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(structured)

MONTHS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
             "août", "septembre", "octobre", "novembre", "décembre"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]


def load(name):
    with io.open(os.path.join(REPO, "data", name), encoding="utf-8") as fh:
        return json.load(fh)


def pick(value, lang):
    """Un champ bilingue est soit une chaîne simple, soit {fr, en}."""
    if isinstance(value, dict):
        return value.get(lang) or value.get("fr") or value.get("en") or ""
    return value or ""


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def long_date(value, lang):
    """Rend ce qu'on sait : 2026, mai 2026, ou 2 mai 2026."""
    if not value:
        return ""
    parts = value.split("-")
    year = parts[0]
    if len(parts) == 1:
        return year
    month = int(parts[1])
    if len(parts) == 2:
        return ("%s %s" % (MONTHS_EN[month - 1], year) if lang == "en"
                else "%s %s" % (MONTHS_FR[month - 1], year))
    day = int(parts[2])
    # « 1 mai » n'est pas du français : le premier du mois prend l'ordinal.
    # Même règle que longDate() dans assets/js/util.js, pour que les pages
    # générées et celles rendues en JavaScript écrivent la même date.
    jour = "1er" if day == 1 else str(day)
    return ("%s %d, %s" % (MONTHS_EN[month - 1], day, year) if lang == "en"
            else "%s %s %s" % (jour, MONTHS_FR[month - 1], year))


def date_phrase(ev, lang):
    start, end = ev.get("startDate") or "", ev.get("endDate") or ""
    if not start:
        return ""
    if end and end != start:
        return "%s – %s" % (long_date(start, lang), long_date(end, lang))
    return long_date(start, lang)


def sortable(ev):
    """Cle de calendrier. Une date partielle se complete, une absente passe
    apres tout le reste — jamais avant, sinon une fiche sans date ouvrirait
    la serie."""
    return (ev.get("startDate") or "9999").ljust(10, "9")


def rubric(ev):
    """Les champs qui comptent pour ce type d'entrée, et la note de passage."""
    if ev.get("kind") == "show":
        return SHOW_FIELDS, SHOW_SPEC_FIELDS, SHOW_SCORE_MIN
    return FIELDS, SPEC_FIELDS, SCORE_MIN


def score(ev):
    fields, spec_fields, _ = rubric(ev)
    specs = ev.get("specs") or {}
    return (sum(1 for f in fields if pick(ev.get(f), "fr").strip())
            + sum(1 for f in spec_fields if pick(specs.get(f), "fr").strip()))


def score_max(ev):
    fields, spec_fields, _ = rubric(ev)
    return len(fields) + len(spec_fields)


def stop_count(ev, events):
    return sum(1 for e in events if e.get("kind") == "stop"
               and e.get("circuit") == ev.get("id"))


def circuit_exempt(ev, events):
    """Un circuit échappe au pointage pour l'une des deux raisons énoncées.

    L'exemption disait « un circuit a toujours sa fiche », mais elle ne la
    justifiait que de deux façons : la valeur vient de ce qu'il regroupe, et
    un circuit annulé répond à « est-ce que ça roule cette année? ». Cinq des
    huit circuits ne regroupent aucune étape; pour eux la première raison est
    fausse, et « Backlash FC » en profitait pour publier une page sans date,
    sans lieu, sans espèce, dont le texte entier dit d'aller voir ailleurs.
    On vérifie donc la raison plutôt que de la supposer.
    """
    if ev.get("kind") != "circuit":
        return False
    return stop_count(ev, events) > 0 or ev.get("status") == "cancelled"


# Une fiche doit pouvoir répondre à quelque chose que la carte du guide ne dit
# pas déjà. Le pointage vérifie les faits; celui-ci vérifie qu'il reste une
# phrase à lire. « 13e édition. » n'en est pas une, et c'était tout ce que la
# fiche de Lavaltrie avait en propre. Un tableau bien rempli s'en passe : trois
# lignes de détails valent le déplacement même sans texte.
NOTES_MIN = 40
SPECS_MIN = 3


def has_substance(ev):
    specs = ev.get("specs") or {}
    filled = sum(1 for f in SPEC_FIELDS if pick(specs.get(f), "fr").strip())
    return len(pick(ev.get("notes"), "fr").strip()) >= NOTES_MIN or filled >= SPECS_MIN


def qualifies(ev, by_id, events):
    if circuit_exempt(ev, events):
        return True
    if score(ev) < rubric(ev)[2]:
        return False
    if not has_substance(ev):
        return False
    return True


# SUPPRIMÉ : « une étape n'a pas sa page, elle est déjà détaillée sur celle de
# son circuit ». La page d'un circuit liste ses étapes en NOM, DATE et LIEU, et
# rien d'autre — ni frais, ni épreuve, ni horaire, ni texte. La prémisse était
# fausse, et huit étapes disparaissaient sur cette base, dont l'étape 1 de
# l'Excellence Bass avec ses 197 caractères de notes et trois lignes de détails.
#
# Le plancher de substance ajouté ensuite fait déjà le vrai tri : une étape qui
# n'a rien de plus que son nom, sa date et son lieu n'atteint pas NOTES_MIN et
# tombe toute seule. C'est le cas de l'étape 3 (28 caractères, deux specs), et
# c'est la seule qui reste sans page. Une règle de moins, le même résultat là
# où il était juste.


def clamp_title(name):
    """Google coupe un titre autour de 60 caractères."""
    full = "%s — Pied Marin Fishing" % name
    if len(full) <= 62:
        return full
    if len(name) <= 62:
        return name
    cut = name[:59].rsplit(" ", 1)[0]
    return cut + "…"


def build_description(ev, lang):
    """Assemble des phrases jusqu'à tenir entre 110 et 165 caractères."""
    name = pick(ev.get("name"), lang)
    bits = []
    when = date_phrase(ev, lang)
    where = pick(ev.get("location"), lang) or pick(ev.get("region"), lang)
    head = name
    if when:
        head += (" on " if lang == "en" else " le ") + when
    if where:
        head += (" at " if lang == "en" else " à ") + where
    bits.append(head.rstrip(".") + ".")

    specs = ev.get("specs") or {}
    sp = pick(ev.get("species"), lang)
    if sp:
        bits.append(sp + ".")
    for field in ("fee", "teamSize", "format"):
        value = pick(specs.get(field), lang)
        if value:
            bits.append(value + ".")
    org = pick(ev.get("organizer"), lang)
    if org:
        bits.append(("Organized by " if lang == "en" else "Organisé par ") + org + ".")
    notes = pick(ev.get("notes"), lang)
    if notes:
        bits.append(notes)

    out = ""
    for bit in bits:
        candidate = (out + " " + bit).strip()
        if len(out) >= 110:
            break
        out = candidate
    out = re.sub(r"\s+", " ", out).strip()
    if len(out) > 165:
        out = out[:164].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
    return out


def bilingual(tag, value, cls="", extra=""):
    """Un élément dont le français est visible et l'anglais en attribut."""
    fr, en = pick(value, "fr"), pick(value, "en")
    if not fr and not en:
        return ""
    attrs = ' class="%s"' % cls if cls else ""
    if extra:
        attrs += " " + extra
    if en and en != fr:
        attrs += ' data-en="%s"' % esc(en)
    return "<%s%s>%s</%s>" % (tag, attrs, esc(fr), tag)


# ---------------------------------------------------------------- fil d'Ariane
#
# 103 des 116 pages du site sont generees et vivent un dossier plus bas. Une
# fiche d'espece ne disait nulle part qu'elle appartenait a « Especes » : le
# seul chemin de retour etait le menu, ou le bouton precedent du navigateur.
#
# Les libelles des deux premiers echelons reutilisent les cles du menu — s'il
# change de nom, le fil suit. La feuille, elle, est une donnee bilingue, donc
# data-en comme le reste de la page.
#
# ATTENTION : ces pages declarent <base href="/">, donc les href nus visent
# bien la racine. C'est ce qu'on veut ici, et c'est aussi pour ca qu'il ne
# faut PAS ecrire "../especes.html".
CRUMB_FAMILIES = {
    "especes": ("especes.html", "nav.species", "Espèces", "Species"),
    "tournois": ("tournaments.html", "nav.guide", "Tournois", "Tournaments"),
    "prises": ("catches.html", "nav.catches", "Prises", "Catches"),
    "equipe": ("team.html", "nav.team", "Équipe", "Team"),
}


def breadcrumb(family, leaf, url=""):
    """Le fil d'Ariane d'une page generee, plus son JSON-LD.

    `leaf` est le nom de la page, en dict {fr, en} ou en texte. `url` est son
    adresse absolue : sans elle, on rend le fil visible sans le JSON-LD,
    plutot que d'ecrire un balisage a moitie faux.
    """
    href, key, parent_fr, parent_en = CRUMB_FAMILIES[family]
    leaf_fr, leaf_en = pick(leaf, "fr"), pick(leaf, "en") or pick(leaf, "fr")
    leaf_attr = ' data-en="%s"' % esc(leaf_en) if leaf_en != leaf_fr else ""

    html = ("""<nav class="crumbs" data-i18n-aria-label="crumbs.label" aria-label="Fil d'Ariane">
  <ol>
    <li><a href="index.html" data-i18n="nav.home">Accueil</a></li>
    <li><a href="%s" data-i18n="%s" data-en="%s">%s</a></li>
    <li><span aria-current="page"%s>%s</span></li>
  </ol>
</nav>""" % (href, key, esc(parent_en), esc(parent_fr), leaf_attr, esc(leaf_fr)))

    if url:
        ld = {"@context": "https://schema.org", "@type": "BreadcrumbList",
              "itemListElement": [
                  {"@type": "ListItem", "position": 1, "name": "Pied Marin Fishing",
                   "item": SITE + "/"},
                  {"@type": "ListItem", "position": 2, "name": parent_fr,
                   "item": "%s/%s" % (SITE, href)},
                  {"@type": "ListItem", "position": 3, "name": leaf_fr, "item": url},
              ]}
        html += ('\n<script type="application/ld+json">%s</script>'
                 % json.dumps(ld, ensure_ascii=False))
    return html


def siblings(prev_item, next_item):
    """« La precedente / la suivante », au bas d'une fiche generee.

    Arriver sur une fiche depuis Google et vouloir en voir une autre obligeait
    a remonter a l'index. Chaque famille decide de son ordre : alphabetique
    pour les especes, chronologique pour les tournois et les prises.

    `prev_item` et `next_item` sont des couples (href, nom bilingue), ou None
    au bout de la liste — un seul lien vaut mieux qu'une fleche morte.
    """
    if not prev_item and not next_item:
        return ""

    def side(item, cls, key, arrow_before):
        if not item:
            return ""
        href, name = item
        fr, en = pick(name, "fr"), pick(name, "en") or pick(name, "fr")
        attr = ' data-en="%s"' % esc(en) if en != fr else ""
        label = ('<span class="sib-dir" data-i18n="%s">%s</span>'
                 '<span class="sib-name"%s>%s</span>'
                 % (key, "Précédente" if arrow_before else "Suivante", attr, esc(fr)))
        return '<a class="sib %s" href="%s">%s</a>' % (cls, esc(href), label)

    return ('<nav class="siblings" data-i18n-aria-label="sib.label" aria-label="Autres fiches">'
            '%s%s</nav>'
            % (side(prev_item, "sib-prev", "sib.prev", True),
               side(next_item, "sib-next", "sib.next", False)))


SPEC_ROWS = [("fee", "spec.fee", "💵", True), ("teamSize", "spec.teamSize", "👥", True),
             ("maxTeams", "spec.maxTeams", "🚩", False), ("hours", "spec.hours", "⏱", False),
             ("deadline", "spec.deadline", "📋", False), ("format", "spec.format", "🎯", False)]

NAV = """
<header class="site-header">
  <nav class="nav">
    <a class="brand" href="index.html">
      <img src="assets/img/logo.png" class="brand-logo" data-i18n-alt="brand.alt" alt="Écusson de l'équipe Pied Marin Fishing : un brochet au-dessus de l'eau">
      <span>Pied Marin Fishing<span class="brand-sub" data-i18n="brand.sub">Équipe Québec</span></span>
    </a>
    <ul class="nav-links" id="nav-menu">
      <li><a href="index.html" data-i18n="nav.home">Accueil</a></li>
      <li><a href="team.html" data-i18n="nav.team">Équipe</a></li>
      <li><a href="catches.html" data-i18n="nav.catches">Prises</a></li>
      <li><a href="history.html" data-i18n="nav.history">Nos résultats</a></li>
      <li><a href="calendar.html" data-i18n="nav.calendar">Notre saison</a></li>
      <li><a href="tournaments.html" aria-current="page" data-i18n="nav.guide">Tournois</a></li>
      <li><a href="especes.html" data-i18n="nav.species">Espèces</a></li>
      <li><a class="nav-live" href="saison.html" data-i18n="nav.season">Quoi pêcher</a></li>
      <li><a href="sponsors.html" data-i18n="nav.sponsors">Commanditaires</a></li>
      <li class="nav-extra nav-extra-first"><a href="sorties.html" data-i18n="nav.trips">Sorties</a></li>
        <li class="nav-extra"><a href="histoire.html" data-i18n="nav.story">Notre histoire</a></li>
      <li class="nav-extra"><a href="social.html" data-i18n="nav.social">Réseaux</a></li>
    </ul>
    <div class="nav-actions">
      <div class="lang-switch" role="group" data-i18n-aria-label="lang.label" aria-label="Langue">
        <button type="button" data-lang="fr" aria-pressed="true">FR</button>
        <button type="button" data-lang="en" aria-pressed="false">EN</button>
      </div>
      <button class="nav-toggle" aria-expanded="false" aria-controls="nav-menu" data-i18n="nav.menu">☰ Menu</button>
    </div>
  </nav>
</header>
"""

FOOTER = """
<footer class="site-footer">
  <div class="container">
    <div class="footer-bottom">
      <span data-i18n="footer.copyright">© <span data-year></span> Pied Marin Fishing</span>
      <span class="footer-legal"><a href="histoire.html" data-i18n="footer.about">À propos</a> · <a href="conseils.html" data-i18n="footer.tips">Conseils de pêche</a> · <a href="contact.html" data-i18n="footer.contact">Contact</a> · <a href="privacy.html" data-i18n="footer.privacy">Confidentialité</a></span>
      <span><a href="index.html" data-i18n="footer.backHome">Retour à l'accueil</a></span>
    </div>
  </div>
</footer>

<script src="assets/js/analytics.js"></script>
<script src="assets/js/consent.js"></script>
<script src="assets/js/main.js"></script>
<script src="assets/js/util.js"></script>
<script src="assets/js/i18n.js"></script>
<script src="assets/js/search.js"></script>
<script src="assets/js/tournament-page.js"></script>
<!-- La visionneuse ne fait rien sans galerie : sur une fiche de tournoi, qui
     n'en a pas, initGalleryLightbox sort immediatement. -->
<script src="assets/js/lightbox.js"></script>
<script>initGalleryLightbox("[data-gallery]");</script>
<!-- Efface un bloc de reglementation trop vieux. Inerte sur une page qui n'en
     porte pas : il cherche [data-reg-updated] et ne trouve rien. -->
<script src="assets/js/reg-guard.js"></script>
</body>
</html>
"""


def specs_html(ev, ui):
    specs = ev.get("specs") or {}
    rows = []
    for field, key, icon, always in SPEC_ROWS:
        value = specs.get(field)
        # Même règle que dans le répertoire : « Format : Non publié » n'a aucun
        # sens sur un salon, où il n'y a pas d'équipe.
        if not pick(value, "fr") and not (always and ev.get("kind") != "show"):
            continue
        if not pick(value, "fr"):
            value = {"fr": ui["fr"]["spec.notPublished"], "en": ui["en"]["spec.notPublished"]}
            cls = "event-spec spec-empty"
        else:
            cls = "event-spec"
        label = {"fr": ui["fr"][key], "en": ui["en"][key]}
        rows.append(
            '<div class="%s">'
            '<span class="event-spec-label"><span aria-hidden="true">%s</span> %s</span>'
            "%s</div>"
            % (cls, icon, bilingual("span", label), bilingual("span", value, "event-spec-value")))
    for field, key in (("organizer", "tp.organizer"), ("species", "tp.species"),
                       ("location", "tp.location"), ("region", "tp.region")):
        if not pick(ev.get(field), "fr"):
            continue
        label = {"fr": ui["fr"][key], "en": ui["en"][key]}
        rows.append('<div class="event-spec"><span class="event-spec-label">%s</span>%s</div>'
                    % (bilingual("span", label), bilingual("span", ev[field], "event-spec-value")))
    return "".join(rows)


def stop_rows(stops):
    out = []
    for st in stops:
        when = {"fr": date_phrase(st, "fr"), "en": date_phrase(st, "en")}
        out.append(
            '<li class="tp-stop">%s%s%s</li>'
            % (bilingual("strong", st.get("name")),
               bilingual("span", when, "tp-stop-date") if pick(when, "fr") else "",
               bilingual("span", st.get("location"), "tp-stop-place")))
    return "".join(out)


def video_card(v, subtitle=None):
    """Une vignette qui mene a YouTube, sans iframe ni témoin.

    Les fiches générées ne rendent rien en JavaScript, donc pas de lecteur
    intégré comme sur l'accueil. La vignette vient d'i.ytimg et rien n'est
    demandé à YouTube avant que le visiteur clique — même politique que
    assets/js/video.js, écrite en dur.
    """
    vid = (v.get("videoId") or "").strip()
    if not vid:
        return ""
    body = bilingual("span", v.get("title"), "video-item-title")
    if subtitle:
        body += bilingual("span", subtitle, "video-item-date")
    return ('<a class="video-item" href="https://www.youtube.com/watch?v=%s" '
            'target="_blank" rel="noopener">'
            '<img class="video-item-thumb" loading="lazy" width="320" height="180" alt="" '
            'src="https://i.ytimg.com/vi/%s/mqdefault.jpg">'
            '<span class="video-item-body">%s</span></a>'
            % (esc(vid), esc(vid), body))


def section(title, body, alt=False, key=None):
    head = '<div class="section-head">%s</div>' % bilingual(
        "h2", title, extra=('data-i18n="%s"' % key) if key else "")
    return ('<section%s><div class="container">%s%s</div></section>'
            % (' class="alt"' if alt else "", head, body))


def related(ev, kept):
    """Quatre fiches voisines, pour que les pages se tiennent entre elles.

    Vingt-deux pages sans liens entre elles sont vingt-deux culs-de-sac : un
    lecteur qui atterrit sur une fiche depuis Google n'a nulle part où aller,
    et les moteurs ne voient pas de grappe. On propose donc d'abord la même
    région, puis la même espèce, puis n'importe quoi d'autre — jamais la page
    courante, jamais deux fois la même.
    """
    def same(field, other):
        return (pick(ev.get(field), "fr").strip()
                and pick(other.get(field), "fr") == pick(ev.get(field), "fr"))

    pool = [e for e in kept if e["id"] != ev["id"]]
    # Un salon proposait « d'autres tournois » et jamais d'autres salons, si
    # bien que les trois fiches de salons 2027 n'avaient aucun lien entrant :
    # le sélecteur de saison du guide s'ouvre sur 2026, et un robot ne clique
    # pas. Les types distinctifs se rangent donc entre eux d'abord.
    kind = ev.get("kind") or ""
    kin = ([e for e in pool if (e.get("kind") or "") == kind]
           if kind in ("show", "circuit") else [])
    ranked = (kin
              + [e for e in pool if same("region", e)]
              + [e for e in pool if same("species", e) and not same("region", e)]
              + pool)
    out, seen = [], set()
    for e in ranked:
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        out.append(e)
        if len(out) == 4:
            break
    return out


def family(identifier):
    """peche-glace-lachine-2026 et -2027 sont la même série."""
    return re.sub(r"-\d{4}$", "", identifier or "")


# ------------------------------------------------------------- indexation
#
# AdSense a refusé le site le 21 novembre 2026 pour « contenu à faible
# valeur », et une cinquantaine de fiches bâties sur un même gabarit, la
# plupart d'une édition déjà passée, en sont la part la plus visible. Aucune
# fiche n'est retirée : l'adresse reste, le visiteur la lit, les liens y
# mènent. On dit seulement aux moteurs de ne pas l'indexer quand :
#
#   - l'édition est ENTIÈREMENT passée au moment du build (la date de fin, ou
#     la fin de la période pour une date partielle; un circuit sans date
#     propre est passé quand toutes ses étapes datées le sont). Une entrée
#     sans date n'est jamais passée, comme isPastEvent() dans util.js;
#   - ou la fiche compte moins de THIN_WORDS mots visibles (menu, fil
#     d'Ariane, pied de page et scripts exclus).
#
# Quand la même série a une édition plus récente qui, elle, reste indexée
# (même famille d'identifiant, même organisateur), la fiche passée pointe vers
# elle par <link rel="canonical"> au lieu de porter noindex : les deux
# signaux se contrediraient. build-sitemap.py écarte les deux cas.
#
# La règle dépend du jour du build : relancer le script après une fin de
# saison, sinon une fiche passée reste indexée jusqu'au prochain passage.
THIN_WORDS = 180
_SKIP_TAGS = ("script", "style", "svg", "noscript", "header", "nav", "footer")


def visible_words(html):
    """Les mots qu'un lecteur voit, en français — data-en n'est pas compté."""
    body = html.split("<body", 1)[-1]
    for tag in _SKIP_TAGS:
        body = re.sub(r"<%s\b.*?</%s>" % (tag, tag), " ", body, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", body)
    for ent, ch in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&nbsp;", " ")):
        text = text.replace(ent, ch)
    return len(re.findall(r"[\w’'-]+", text, re.U))


# ------------------------------------------- annonces et indexation (généré)
#
# Deuxième volet du même refus AdSense (« contenu à faible valeur »), pour
# TOUTES les pages générées, pas seulement les tournois :
#
#   - sous NOINDEX_WORDS mots visibles, la fiche porte noindex (l'adresse
#     reste, les liens y mènent, le sitemap l'écarte);
#   - sous AD_WORDS mots visibles, la fiche porte <meta name="pmf-ads"
#     content="off"> : consent.js n'y charge aucune annonce, même si elle
#     reste indexée. Une page noindex n'en reçoit jamais non plus.
#
# Les seuils sont du texte VISIBLE par un lecteur (menu, fil d'Ariane, pied de
# page et scripts exclus). Relancer le générateur après toute modification.
NOINDEX_WORDS = 250
AD_WORDS = 400
ROBOTS_NOINDEX = '<meta name="robots" content="noindex, follow">'
ADS_OFF = '<meta name="pmf-ads" content="off">'


def finish(html, noindex_below=NOINDEX_WORDS):
    """Ajoute noindex et/ou « pas d'annonces » à une page rendue, selon sa longueur."""
    n = visible_words(html)
    tags = []
    if noindex_below and n < noindex_below and ROBOTS_NOINDEX not in html:
        tags.append(ROBOTS_NOINDEX)
    if n < AD_WORDS and ADS_OFF not in html:
        tags.append(ADS_OFF)
    if not tags:
        return html
    marker = '<meta charset="UTF-8">'
    assert marker in html
    return html.replace(marker, marker + "\n" + "\n".join(tags), 1)


def end_of_period(value):
    """« 2026 » -> 31 décembre, « 2026-05 » -> 31 mai : endOfPeriod() d'util.js."""
    parts = (value or "").split("-")
    try:
        year = int(parts[0])
    except ValueError:
        return None
    if len(parts) == 1:
        return datetime.date(year, 12, 31)
    month = int(parts[1])
    if len(parts) == 2:
        nxt = datetime.date(year + (month == 12), month % 12 + 1, 1)
        return nxt - datetime.timedelta(days=1)
    return datetime.date(year, month, int(parts[2]))


def is_past(ev, stops_of):
    today = datetime.date.fromisoformat(TODAY)
    if ev.get("kind") == "circuit" and not ev.get("startDate"):
        ends = [end_of_period(s.get("endDate") or s.get("startDate"))
                for s in stops_of.get(ev["id"]) or []]
        ends = [e for e in ends if e]
        return bool(ends) and all(e < today for e in ends)
    end = end_of_period(ev.get("endDate") or ev.get("startDate"))
    return bool(end) and end < today


def index_policies(kept, words, stops_of):
    """Pour chaque fiche : None (indexée), "noindex", ou l'id de sa canonique."""
    past = {e["id"]: is_past(e, stops_of) for e in kept}
    out = {e["id"]: ("noindex" if past[e["id"]] or words[e["id"]] < THIN_WORDS else None)
           for e in kept}
    for ev in kept:
        if not past[ev["id"]]:
            continue
        year = (ev.get("startDate") or "")[:4]
        newer = [e for e in kept
                 if e["id"] != ev["id"] and family(e["id"]) == family(ev["id"])
                 and family(ev["id"]) != ev["id"]
                 and (e.get("startDate") or "")[:4] > year
                 and pick(e.get("organizer"), "fr") == pick(ev.get("organizer"), "fr")
                 and out[e["id"]] is None]
        if newer:
            out[ev["id"]] = min(newer, key=sortable)["id"]
    return out


def index_tags(url, policy):
    """Les balises d'indexation du <head>, selon la décision ci-dessus."""
    if policy and policy != "noindex":
        # Une page non canonique ne déclare pas ses propres versions de langue :
        # ce serait annoncer comme alternatives une adresse qu'on désindexe.
        return '<link rel="canonical" href="%s/tournois/%s.html">' % (SITE, policy)
    tags = ['<link rel="canonical" href="%s">' % url,
            '<link rel="alternate" hreflang="fr-ca" href="%s">' % url,
            '<link rel="alternate" hreflang="en-ca" href="%s?lang=en">' % url,
            '<link rel="alternate" hreflang="x-default" href="%s">' % url]
    if policy == "noindex":
        tags.insert(0, '<meta name="robots" content="noindex, follow">')
    return "\n".join(tags)


def render(ev, by_id, stops_of, history, ui, kept, attending,
           prev=None, nxt=None, policy=None):
    fr_name = pick(ev.get("name"), "fr")
    title = {"fr": clamp_title(fr_name), "en": clamp_title(pick(ev.get("name"), "en"))}
    desc = {"fr": build_description(ev, "fr"), "en": build_description(ev, "en")}
    url = "%s/tournois/%s.html" % (SITE, ev["id"])
    when = {"fr": date_phrase(ev, "fr") or ui["fr"]["tp.dateTBD"],
            "en": date_phrase(ev, "en") or ui["en"]["tp.dateTBD"]}

    body = []
    # « On y sera » ne vaut que pour une édition à venir : le répertoire tient
    # encore les éditions 2026, et l'équipe vise les 2027.
    upcoming = (ev.get("endDate") or ev.get("startDate") or "9999") >= TODAY
    if family(ev.get("id")) in attending and upcoming:
        # « Ce tournoi est à notre calendrier » sur la fiche d'un salon disait
        # le mauvais mot, et le quai n'y est pour rien non plus.
        body_key = ("tp.weAttendBodyShow" if ev.get("kind") == "show"
                    else "tp.weAttendBody")
        body.append(
            '<section><div class="container"><div class="notice notice-ours">'
            "<strong>%s</strong> %s</div></div></section>"
            % (bilingual("span", {"fr": ui["fr"]["tp.weAttend"], "en": ui["en"]["tp.weAttend"]}),
               bilingual("span", {"fr": ui["fr"][body_key],
                                  "en": ui["en"][body_key]})))
    if ev.get("status") == "cancelled":
        body.append('<section><div class="container"><div class="notice notice-cancelled">%s</div></div></section>'
                    % bilingual("span", {"fr": ui["fr"]["tp.cancelled"],
                                         "en": ui["en"]["tp.cancelled"]}))
    body += [section({"fr": ui["fr"]["tp.infoTitle"], "en": ui["en"]["tp.infoTitle"]},
                    '<div class="event-specs tp-specs">%s</div>' % specs_html(ev, ui))]

    if pick(ev.get("notes"), "fr"):
        body.append(section({"fr": ui["fr"]["tp.aboutTitle"], "en": ui["en"]["tp.aboutTitle"]},
                            bilingual("p", ev["notes"], "tp-notes"), alt=True))

    stops = stops_of.get(ev["id"]) or []
    if stops:
        stops = sorted(stops, key=lambda s: s.get("startDate") or "9999")
        body.append(section({"fr": ui["fr"]["tp.stopsTitle"], "en": ui["en"]["tp.stopsTitle"]},
                            '<ul class="tp-stops">%s</ul>' % stop_rows(stops)))

    # Classement de saison, s'il a été fourni. Rien n'est calculé ici : les
    # points viennent de l'organisateur, via le champ "standings" du tournoi.
    # Absent, la section n'existe pas — comme partout ailleurs sur le site.
    standings = ev.get("standings") or {}
    if standings.get("rows"):
        head = "".join(
            "<th>%s</th>" % bilingual("span", {"fr": ui["fr"][k], "en": ui["en"][k]})
            for k in ("tp.rank", "tp.team", "tp.points"))
        lines = "".join(
            "<tr><td>%s</td><td>%s</td><td>%s</td></tr>"
            % (esc(r.get("rank", "")), bilingual("span", r.get("team")),
               esc(r.get("points", "")))
            for r in standings["rows"])
        meta = ""
        if standings.get("updated"):
            meta = bilingual("span", {
                "fr": "%s %s" % (ui["fr"]["tp.standingsUpdated"],
                                 long_date(standings["updated"], "fr")),
                "en": "%s %s" % (ui["en"]["tp.standingsUpdated"],
                                 long_date(standings["updated"], "en"))})
        if (standings.get("source") or "").startswith("http"):
            meta += ' <a href="%s" target="_blank" rel="noopener">%s</a>' % (
                esc(standings["source"]),
                bilingual("span", {"fr": ui["fr"]["tp.standingsSource"],
                                   "en": ui["en"]["tp.standingsSource"]}))
        table = ('<div class="tp-standings-wrap"><table class="tp-standings">'
                 "<thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>" % (head, lines))
        if meta:
            table += '<p class="tp-standings-meta">%s</p>' % meta
        body.append(section({"fr": ui["fr"]["tp.standings"], "en": ui["en"]["tp.standings"]},
                            table, alt=True))

    parent = by_id.get(ev.get("circuit")) if ev.get("kind") == "stop" else None
    if parent:
        inner = bilingual("strong", parent.get("name"))
        # Le lien existe si et seulement si la page existe : on regarde la
        # liste retenue plutôt que de rejouer le seuil et risquer d'en diverger.
        if any(k["id"] == parent["id"] for k in kept):
            inner = '<a href="tournois/%s.html">%s</a>' % (esc(parent["id"]), inner)
        body.append(section({"fr": ui["fr"]["tp.partOfTitle"], "en": ui["en"]["tp.partOfTitle"]},
                            '<p class="tp-parent">%s</p>' % inner, alt=True))

    ours = [h for h in history if h.get("id", "").startswith(ev["id"])
            or pick(h.get("name"), "fr") == fr_name]
    if ours:
        rows = "".join(
            '<li>%s%s</li>' % (
                bilingual("strong", {"fr": "%s — %s%s" % (
                    pick(h.get("name"), "fr"), h.get("placement", "?"),
                    "e sur %s" % h["fieldSize"] if h.get("fieldSize") else "e"),
                    "en": "%s — %s%s" % (
                    pick(h.get("name"), "en"), h.get("placement", "?"),
                    " of %s" % h["fieldSize"] if h.get("fieldSize") else "")}),
                bilingual("span", h.get("notes"), "tp-history-note"))
            for h in ours)
        body.append(section({"fr": ui["fr"]["tp.ourResult"], "en": ui["en"]["tp.ourResult"]},
                            '<ul class="tp-history">%s</ul>' % rows))

    peers = related(ev, kept)
    if peers:
        rows = "".join(
            '<li><a href="tournois/%s.html">%s%s</a></li>'
            % (esc(p["id"]), bilingual("span", p.get("name")),
               bilingual("span", {"fr": date_phrase(p, "fr") or pick(p.get("region"), "fr"),
                                  "en": date_phrase(p, "en") or pick(p.get("region"), "en")},
                         "tp-related-meta"))
            for p in peers)
        rel_key = "tp.relatedShows" if ev.get("kind") == "show" else "tp.related"
        body.append(section({"fr": ui["fr"][rel_key], "en": ui["en"][rel_key]},
                            '<ul class="tp-related">%s</ul>' % rows, alt=True))

    cta = []
    if (ev.get("link") or "").startswith("http"):
        cta.append('<a class="btn btn-teal" href="%s" target="_blank" rel="noopener">%s</a>'
                   % (esc(ev["link"]),
                      bilingual("span", {"fr": ui["fr"]["tp.organizerBtn"],
                                         "en": ui["en"]["tp.organizerBtn"]})))
    cta.append('<a class="btn btn-ghost" href="tournaments.html">%s</a>'
               % bilingual("span", {"fr": ui["fr"]["tp.backToGuide"],
                                    "en": ui["en"]["tp.backToGuide"]}))
    body.append('<section><div class="container"><div class="callout">%s'
                '<div class="callout-actions">%s</div></div></div></section>'
                % (bilingual("p", {"fr": ui["fr"]["tp.confirm"], "en": ui["en"]["tp.confirm"]}),
                   "".join(cta)))

    # Le lien de l'organisateur vivait tout en bas, après le bloc « à lire
    # aussi » : entre 80 et 88 % de la hauteur, jusqu'à 3,6 écrans à faire
    # défiler sur téléphone. Quelqu'un qui arrive de Google en cherchant
    # « inscription » veut ce lien tout de suite. Il monte donc dans l'en-tête,
    # et reste en bas pour qui a tout lu.
    head_cta = ""
    if (ev.get("link") or "").startswith("http"):
        head_cta = ('<div class="tp-head-cta">'
                    '<a class="btn btn-primary" href="%s" target="_blank" rel="noopener">%s</a>'
                    "</div>"
                    % (esc(ev["link"]),
                       bilingual("span", {"fr": ui["fr"]["tp.organizerBtn"],
                                          "en": ui["en"]["tp.organizerBtn"]})))

    ld = structured.event_json(ev)
    ld_block = ""
    if ld:
        ld["url"] = url
        ld = dict(ld, **{"@context": "https://schema.org"})
        ld_block = ('<script type="application/ld+json">\n%s\n</script>'
                    % json.dumps(ld, ensure_ascii=False, indent=2).replace("</", "<\\/"))

    return """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<!-- Page générée par tools/build-tournament-pages.py — ne pas modifier à la
     main : la prochaine exécution écraserait tout. Corrige plutôt le tournoi
     dans data/quebec-tournaments.json, puis relance le script.
     <base> ramène à la racine les chemins relatifs du menu et le fetch de
     data/i18n.json, cette page vivant un dossier plus bas. -->
<base href="/">
<title data-en="%(title_en)s">%(title_fr)s</title>
<meta name="description" content="%(desc_fr)s" data-en-content="%(desc_en)s">
%(index_tags)s
<meta name="theme-color" content="#0b1e33">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Pied Marin Fishing">
<meta property="og:locale" content="fr_CA">
<meta property="og:locale:alternate" content="en_CA">
<meta property="og:title" content="%(title_fr)s">
<meta property="og:description" content="%(desc_fr)s">
<meta property="og:url" content="%(url)s">
<meta property="og:image" content="%(site)s/assets/img/og-card.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="%(title_fr)s">
<meta name="twitter:description" content="%(desc_fr)s">
<meta name="twitter:image" content="%(site)s/assets/img/og-card.png">
<link rel="icon" type="image/png" href="assets/img/favicon.png">
<link rel="apple-touch-icon" href="assets/img/favicon.png">
<link rel="stylesheet" href="assets/css/style.css">
%(ld)s
</head>
<body>
%(nav)s
<div class="page-header">
  <div class="container">
    %(crumbs)s
    <span class="kicker" data-i18n="tp.kicker">Répertoire des tournois</span>
    %(h1)s
    <p class="tp-when">%(when)s</p>
    %(headcta)s
  </div>
</div>

%(body)s
<section class="siblings-wrap"><div class="container">%(siblings)s</div></section>
%(footer)s""" % {
        "title_fr": esc(title["fr"]), "title_en": esc(title["en"]),
        "desc_fr": esc(desc["fr"]), "desc_en": esc(desc["en"]),
        "url": url, "site": SITE, "ld": ld_block, "nav": NAV, "footer": FOOTER,
        "index_tags": index_tags(url, policy),
        "crumbs": breadcrumb("tournois", ev.get("name"), url),
        "siblings": siblings(prev, nxt),
        "h1": bilingual("h1", ev.get("name")),
        "when": bilingual("span", when),
        "headcta": head_cta,
        "body": "\n\n".join(body),
    }


if __name__ == "__main__":
    events = load("quebec-tournaments.json")
    history = load("tournament-history.json")
    attending = {family(e.get("id")) for e in load("team-schedule.json")}
    i18n = load("i18n.json")
    ui = {"fr": i18n["fr"], "en": i18n["en"]}
    by_id = {e["id"]: e for e in events}
    stops_of = {}
    for e in events:
        if e.get("kind") == "stop" and e.get("circuit"):
            stops_of.setdefault(e["circuit"], []).append(e)

    kept = [e for e in events if qualifies(e, by_id, events)]
    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)

    # DEUX generateurs ecrivent dans tournois/. Celui-ci sort <id>.html, et
    # build-species-hubs.py sort espece-<mot>.html. Le menage ci-dessous
    # effacait tout ce qu'il n'avait pas ecrit LUI-MEME : lancer ce script seul
    # emportait les quatre carrefours d'espece, et tournaments.html pointait
    # alors sur quatre pages absentes. check-links.py l'attrapait, mais apres
    # coup, et seulement si on le lancait. Le menage ne touche donc plus qu'a
    # ce qui lui appartient.
    existing = {f for f in os.listdir(OUT_DIR)
                if f.endswith(".html") and not f.startswith("espece-")}
    written = set()
    # « La precedente / la suivante » suit le calendrier, pas l'ordre du
    # fichier : un tournoi sans date publiee passe en fin de liste, comme dans
    # le guide.
    ordered = sorted(kept, key=lambda e: (sortable(e), pick(e.get("name"), "fr")))
    def neighbours(i):
        def link(other):
            return ("tournois/%s.html" % other["id"], other.get("name")) if other else None
        return (link(ordered[i - 1]) if i else None,
                link(ordered[i + 1]) if i + 1 < len(ordered) else None)

    # Deux passes : la décision d'indexer dépend du nombre de mots de la page
    # rendue, et les balises qu'elle ajoute ne changent pas ce nombre.
    words = {ev["id"]: visible_words(render(ev, by_id, stops_of, history, ui, kept,
                                            attending, *neighbours(i)))
             for i, ev in enumerate(ordered)}
    policies = index_policies(kept, words, stops_of)
    for i, ev in enumerate(ordered):
        name = "%s.html" % ev["id"]
        with io.open(os.path.join(OUT_DIR, name), "w", encoding="utf-8") as fh:
            fh.write(finish(render(ev, by_id, stops_of, history, ui, kept, attending,
                                   *neighbours(i), policy=policies[ev["id"]]),
                            noindex_below=0))
        written.add(name)
    # Un tournoi retiré du répertoire ne doit pas laisser sa fiche en ligne.
    for stale in sorted(existing - written):
        os.remove(os.path.join(OUT_DIR, stale))
        print("  supprimée :", stale)

    index_path = os.path.join(REPO, "data", "tournament-pages.json")
    with io.open(index_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(sorted(e["id"] for e in kept), ensure_ascii=False, indent=2) + "\n")

    print("%d fiches écrites dans tournois/ (%d tournois au répertoire)"
          % (len(kept), len(events)))
    shut = sorted(i for i, p in policies.items() if p == "noindex")
    canon = sorted((i, p) for i, p in policies.items() if p and p != "noindex")
    print("Indexation : %d indexées, %d noindex, %d canoniques vers une édition plus récente"
          % (len(kept) - len(shut) - len(canon), len(shut), len(canon)))
    for i in shut:
        why = ["passée"] if is_past(by_id[i], stops_of) else []
        if words[i] < THIN_WORDS:
            why.append("%d mots" % words[i])
        print("  noindex   %-44s %s" % (i, ", ".join(why)))
    for i, p in canon:
        print("  canonique %-44s -> %s" % (i, p))
    for ev in sorted(events, key=lambda e: -score(e)):
        mark = "✓" if ev in kept else " "
        print("  %s %-46s %2d/%d  %s" % (mark, pick(ev.get("name"), "fr")[:46],
                                         score(ev), score_max(ev), ev.get("kind") or "—"))
