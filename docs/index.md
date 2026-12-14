---
hide:
  - navigation
---

# Mes meilleures recettes

Bienvenue dans mon carnet de recettes. Utilisez la **recherche** (en haut à droite),
parcourez les **catégories** dans le menu de gauche, ou passez par l'**[index des étiquettes](etiquettes.md)**.

## Catégories

[Déjeuner](recettes/dejeuner/index.md) · [Entrées](recettes/entrees/index.md) ·
[Soupes](recettes/soupes/index.md) · [Pains](recettes/pains/index.md) ·
[Accompagnements](recettes/accompagnements/index.md) · [Plats principaux](recettes/plats/index.md) ·
[Desserts](recettes/desserts/index.md) · [Boissons](recettes/boissons/index.md) ·
[Thermomix](thermomix.md)

## Ajouter une recette

1. **Par Claude** : donnez-lui la recette (texte, photo, dictée) ou un lien ; il crée le fichier, avec la photo.
2. **Par lien** : `python scripts/importer_recette.py URL --categorie plats`
3. **À la main** : copiez `modeles/recette.md` dans le bon dossier de `docs/recettes/`.

Le site se reconstruit tout seul à chaque modification de la branche `main`.
