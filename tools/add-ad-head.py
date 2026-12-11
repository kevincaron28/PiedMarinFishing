#!/usr/bin/env python3
"""Pose le code AdSense dans le <head> de chaque page HTML (idempotent).

À lancer APRÈS les générateurs (build-*.py), comme build-structured-data.py :
    python3 tools/add-ad-head.py            # écrit
    python3 tools/add-ad-head.py --check    # code 1 si une page n'a pas le code

Deux lignes juste avant </head>, donc après les <meta robots> et
<meta name="pmf-ads"> qu'ads-config.js lit :
  1. assets/js/ads-config.js (synchrone) : annonces non personnalisées sans
     consentement, aucune annonce demandée sur une page noindex ou pmf-ads off;
  2. le script AdSense lui-même, async.
"""
import glob, io, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT = "ca-pub-6948243189424271"
MARK = "adsbygoogle.js?client=" + CLIENT
SNIPPET = ('<script src="assets/js/ads-config.js"></script>\n'
           '<script async src="https://pagead2.googlesyndication.com/pagead/js/'
           'adsbygoogle.js?client=%s" crossorigin="anonymous"></script>\n' % CLIENT)

def pages():
    for pattern in ("*.html", "*/*.html"):
        for p in sorted(glob.glob(os.path.join(ROOT, pattern))):
            if os.sep + "tools" + os.sep in p or os.sep + "assets" + os.sep in p:
                continue
            yield p

def main():
    check = "--check" in sys.argv
    missing = changed = 0
    for p in pages():
        html = io.open(p, encoding="utf-8").read()
        if MARK in html or "</head>" not in html:
            continue
        if check:
            missing += 1
            print("sans code AdSense :", os.path.relpath(p, ROOT))
            continue
        io.open(p, "w", encoding="utf-8").write(html.replace("</head>", SNIPPET + "</head>", 1))
        changed += 1
    if check:
        sys.exit(1 if missing else 0)
    print("%d page(s) reçoivent le code AdSense" % changed)

if __name__ == "__main__":
    main()
