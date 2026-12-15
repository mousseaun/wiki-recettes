// Les recettes ne sont pas dans le menu de gauche : on y surligne leur catégorie.
// document$ est l'observable de Material, appelé aussi lors de la navigation instantanée
// (https://squidfunk.github.io/mkdocs-material/customization/#additional-javascript).
document$.subscribe(function () {
  var liens = document.querySelectorAll(".md-sidebar--primary .md-nav__link[href]");
  var ici = location.pathname;
  var meilleur = null, longueur = 0;
  liens.forEach(function (a) {
    a.classList.remove("categorie-courante");
    var chemin = new URL(a.href, location.href).pathname;
    if (chemin.length > 1 && ici.indexOf(chemin) === 0 && chemin.length > longueur
        && /\/recettes\//.test(chemin)) {
      meilleur = a; longueur = chemin.length;
    }
  });
  if (meilleur) meilleur.classList.add("categorie-courante");
});
