# -*- coding: utf-8 -*-
"""Régénère sitemap.xml à partir de l'historique git.

La date <lastmod> écrite à la main devient fausse dès le commit suivant, et un
sitemap qui ment sur ses dates est vite ignoré par les moteurs. Ici la date
vient de git : pour chaque page, le dernier commit qui a touché la page ou une
des données qu'elle affiche. Une page modifiée mais pas encore commitée est
datée d'aujourd'hui.

Chaque entrée déclare aussi ses deux langues (hreflang), comme les balises
<link rel="alternate"> des pages elles-mêmes.

    python3 tools/build-sitemap.py

Une fiche générée qui porte noindex, ou dont la canonique est une autre
adresse, est écartée aussi (voir indexable()).

merch.html et 404.html sont volontairement absentes : la première porte
noindex tant que la boutique est vide, la seconde n'a rien à indexer.
"""
import datetime
import io
import os
import re
import subprocess

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://piedmarinfishing.com"

# page -> (priorité, fréquence, données affichées par la page)
# data/i18n.json compte pour toutes : c'est là que vit le texte.
PAGES = [
    ("index.html",       "1.0", "weekly",  ["data/videos.json", "data/catches.json",
                                            "data/team-schedule.json",
                                            "data/tournament-history.json"]),
    ("tournaments.html", "0.9", "weekly",  ["data/quebec-tournaments.json"]),
    ("calendar.html",    "0.8", "weekly",  ["data/team-schedule.json"]),
    ("sponsors.html",    "0.8", "monthly", ["data/sponsors.json"]),
    # Du texte, pas des données : elle ne change que quand on la réécrit.
    ("histoire.html",    "0.7", "yearly",  []),
    ("team.html",        "0.7", "monthly", ["data/team-members.json", "data/boats.json",
                                            "data/catches.json", "data/tournament-history.json"]),
    ("catches.html",     "0.7", "monthly", ["data/catches.json", "data/team-members.json",
                                            "data/tournament-history.json"]),
    ("history.html",     "0.6", "monthly", ["data/tournament-history.json",
                                            "data/team-members.json"]),
    ("especes.html",     "0.7", "monthly", ["data/species.json", "data/species-pages.json"]),
    # « weekly » alors que rien n'y est écrit : c'est la seule page dont le
    # CONTENU change tout seul, tous les jours, parce qu'elle compte des jours.
    ("saison.html",      "0.8", "weekly",  ["data/regulations.json", "data/species.json",
                                            "data/species-pages.json"]),
    # « weekly » comme le guide : c'est une page qui grossit a chaque sortie.
    ("sorties.html",     "0.7", "weekly",  ["data/trips.json", "data/catches.json",
                                            "data/team-members.json", "data/boats.json"]),
    ("social.html",      "0.5", "monthly", ["data/socials.json", "data/videos.json"]),
    ("privacy.html",     "0.3", "yearly",  []),
    ("contact.html",     "0.3", "yearly",  []),
    # Les textes de conseils : du texte écrit à la main, rien de généré.
    ("conseils.html",            "0.6", "monthly", []),
    ("conseil-remise-a-leau.html", "0.6", "yearly", []),
    ("conseil-reglements.html",  "0.6", "yearly",  []),
    ("conseil-dore.html",        "0.6", "yearly",  []),
    ("conseil-securite.html",    "0.6", "yearly",  []),
    ("conseil-brochet.html", "0.6", "yearly", []),
    ("conseil-achigan.html", "0.6", "yearly", []),
    ("conseil-perchaude.html", "0.6", "yearly", []),
    ("conseil-equipement.html", "0.6", "yearly", []),
]
COMMON = ["data/i18n.json"]
# Les fiches de tournoi sont générées : elles suivent le répertoire et le
# script qui les écrit, pas une date saisie à la main.
PAGE_DEPS = ["data/quebec-tournaments.json", "tools/build-tournament-pages.py"]
TODAY = datetime.date.today().isoformat()


def git(*args):
    return subprocess.check_output(("git",) + args, cwd=REPO).decode("utf-8").strip()


def last_change(path):
    """Date du dernier commit touchant le fichier — ou aujourd'hui s'il est modifié."""
    if git("status", "--porcelain", "--", path):
        return TODAY
    return git("log", "-1", "--format=%cs", "--", path) or TODAY


def lastmod(page, deps):
    return max(last_change(p) for p in [page] + deps + COMMON)


def url(page, priority, freq, deps):
    loc = SITE + ("/" if page == "index.html" else "/" + page)
    alt = SITE + "/" + ("" if page == "index.html" else page)
    return "\n".join([
        "  <url>",
        "    <loc>%s</loc>" % loc,
        '    <xhtml:link rel="alternate" hreflang="fr-ca" href="%s"/>' % alt,
        '    <xhtml:link rel="alternate" hreflang="en-ca" href="%s?lang=en"/>' % alt,
        '    <xhtml:link rel="alternate" hreflang="x-default" href="%s"/>' % alt,
        "    <lastmod>%s</lastmod>" % lastmod(page, deps),
        "    <changefreq>%s</changefreq>" % freq,
        "    <priority>%s</priority>" % priority,
        "  </url>",
    ])


# Les dossiers de fiches générées, avec la priorité qui leur revient : une
# fiche de pêcheur est une adresse qu'on donne à une marque, elle vaut plus
# qu'une fiche de tournoi parmi trente-quatre.
# Chaque dossier porte aussi ses propres dépendances : dater une fiche
# d'espèce d'après le répertoire des tournois donnerait un <lastmod> faux, et
# un sitemap qui ment sur ses dates est vite ignoré.
SPECIES_DEPS = ["data/species.json", "data/sources.json", "data/regulations.json",
                "tools/build-species-pages.py"]
GENERATED_DIRS = [("tournois", "0.6", PAGE_DEPS), ("pecheurs", "0.7", PAGE_DEPS),
                  ("bateaux", "0.5", PAGE_DEPS), ("prises", "0.6", PAGE_DEPS),
                  ("especes", "0.6", SPECIES_DEPS)]


NOINDEX_RE = re.compile(r'<meta name="robots" content="[^"]*noindex', re.I)
CANONICAL_RE = re.compile(r'<link rel="canonical" href="([^"]+)"', re.I)
SKIPPED = []


def indexable(page):
    """Une fiche qui demande noindex, ou dont la canonique est une autre
    adresse, n'a rien à faire dans le sitemap : y lister une page qu'on
    désindexe envoie deux signaux contraires. La décision se prend dans le
    générateur (build-tournament-pages.py); on la lit ici dans la page
    elle-même pour ne pas la rejouer et risquer d'en diverger."""
    with io.open(os.path.join(REPO, page), encoding="utf-8") as fh:
        head = fh.read().split("</head>", 1)[0]
    if NOINDEX_RE.search(head):
        return False
    m = CANONICAL_RE.search(head)
    return not m or m.group(1) == "%s/%s" % (SITE, page)


def generated_pages():
    """Une entrée par fiche générée et indexable, avec ses dépendances."""
    out = []
    for dirname, priority, deps in GENERATED_DIRS:
        directory = os.path.join(REPO, dirname)
        if not os.path.isdir(directory):
            continue
        for name in sorted(f for f in os.listdir(directory) if f.endswith(".html")):
            page = "%s/%s" % (dirname, name)
            if indexable(page):
                out.append((page, priority, "monthly", deps))
            else:
                SKIPPED.append(page)
    return out


if __name__ == "__main__":
    PAGES += generated_pages()
    body = "\n".join(url(p, prio, freq, deps) for p, prio, freq, deps in PAGES)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
           '        xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
           + body + "\n</urlset>\n")
    with io.open(os.path.join(REPO, "sitemap.xml"), "w", encoding="utf-8") as fh:
        fh.write(xml)
    for page, _, _, deps in PAGES:
        print("%-34s %s" % (page, lastmod(page, deps)))
    print("%d adresses au sitemap; %d fiches écartées (noindex ou canonique ailleurs)"
          % (len(PAGES), len(SKIPPED)))
