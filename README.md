# Mes meilleures recettes

Carnet de recettes personnel : une recette par fichier Markdown, site statique généré
avec [MkDocs](https://www.mkdocs.org) et [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/),
publié sur [GitHub Pages](https://docs.github.com/pages).

## Organisation

```
docs/
  index.md                 page d'accueil
  etiquettes.md            index automatique des étiquettes (plugin tags)
  .nav.yml                 ordre du menu latéral
  thermomix.md             recettes portant l'étiquette « thermomix »
  recettes/<catégorie>/    une recette = un fichier .md
  recettes/<catégorie>/images/  photos des recettes
modeles/recette.md         modèle à copier
scripts/importer_recette.py  import depuis une URL (schema.org/Recipe)
tests/                     tests du script d'import
.github/workflows/publier.yml  construction et publication automatiques
```

La navigation est générée à partir des dossiers : une nouvelle recette apparaît
automatiquement dans le menu, dans la recherche et dans l'index des étiquettes.

## Ajouter une recette

- **Via Claude** : donnez le texte, une photo ou un lien ; Claude crée le fichier et pousse la modification.
- **Depuis une URL** :
  ```bash
  python scripts/importer_recette.py https://exemple.com/recette --categorie plats
  ```
  Si le site bloque le téléchargement, enregistrez la page (Fichier › Enregistrer) puis :
  `python scripts/importer_recette.py --html page.html --categorie plats`
  La photo annoncée par le site est téléchargée dans `images/` ; `--image ma-photo.jpg`
  utilise plutôt votre propre photo, `--sans-image` n'en met aucune.
- **À la main** : copiez `modeles/recette.md` dans `docs/recettes/<catégorie>/`.

Le script lit le bloc JSON-LD [schema.org/Recipe](https://schema.org/Recipe) que la plupart
des sites de recettes publient (voir la
[documentation Google sur les données structurées de recette](https://developers.google.com/search/docs/appearance/structured-data/recipe)).

## Apparence

Le menu latéral, les couleurs (gris #666, taupe #92847b, liens #6799b1), la police Verdana
et les ingrédients en tableau zébré à 3 colonnes reprennent le wiki PmWiki d'origine
(normandmousseau.com/wiki, thème « abitmodern »). Tout est dans `docs/stylesheets/recettes.css`.
L'ordre des catégories est fixé dans `docs/.nav.yml`
([mkdocs-awesome-nav](https://lukasgeiter.github.io/mkdocs-awesome-nav/)).

Les ingrédients s'écrivent en simple liste à puces (`- 375 ml de sirop d'érable`) ;
`hooks/ingredients.py` les affiche en tableau quantité | unité | ingrédient. Les listes
des sections Préparation, Notes, Source, etc. ne sont pas touchées.

## Travailler localement

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt pytest
mkdocs serve          # aperçu sur http://127.0.0.1:8000
python -m pytest tests
```

## Publication

Chaque modification poussée sur `main` déclenche `.github/workflows/publier.yml`,
qui exécute `mkdocs gh-deploy` et met à jour la branche `gh-pages`
(méthode recommandée par [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/publishing-your-site/)).
Dans *Settings › Pages*, la source doit être la branche `gh-pages`.

## Note sur la pérennité

Material for MkDocs annonce sa fin de vie le 5 mai 2027 ; son successeur,
[Zensical](https://zensical.org/docs/compatibility/mkdocs/migration/), lit le même `mkdocs.yml`.
Les recettes étant du Markdown pur, la migration ne touchera que la configuration.
