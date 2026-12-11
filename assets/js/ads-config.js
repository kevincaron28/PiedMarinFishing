// Pied Marin Fishing — réglage d'AdSense, chargé dans <head> AVANT le script
// d'AdSense lui-même (tools/add-ad-head.py pose les deux lignes sur chaque page).
//
// Le code AdSense est dans le <head> de toutes les pages : le robot d'examen
// d'AdSense ne clique jamais sur une bannière, et un code qui n'arrivait
// qu'après un clic ressemblait à « pas de code » (décision de Kevin, 11 déc. 2026).
//
//   - Sans « Accepter » mémorisé : annonces NON personnalisées
//     (requestNonPersonalizedAds = 1). « Accepter » recharge la page en
//     annonces personnalisées (consent.js).
//   - Page noindex ou <meta name="pmf-ads" content="off"> : le code est
//     présent mais aucune annonce n'est demandée (pauseAdRequests = 1).
//
// Ce fichier doit rester petit et synchrone : il est lu avant le script async.
(function () {
  "use strict";
  var q = (window.adsbygoogle = window.adsbygoogle || []);
  var choice = null;
  try { choice = localStorage.getItem("pmf-consent"); } catch (e) {}
  if (choice !== "granted") q.requestNonPersonalizedAds = 1;
  var robots = document.querySelector('meta[name="robots"]');
  var off = document.querySelector('meta[name="pmf-ads"]');
  if ((robots && /noindex/i.test(robots.getAttribute("content") || "")) ||
      (off && /^\s*off\s*$/i.test(off.getAttribute("content") || ""))) {
    q.pauseAdRequests = 1;
  }
})();
