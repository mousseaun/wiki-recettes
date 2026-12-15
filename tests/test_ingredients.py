"""Tests du hook qui met les ingrédients en tableau (python -m pytest tests)."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "ingredients", Path(__file__).parent.parent / "hooks" / "ingredients.py"
)
ing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ing)


@pytest.mark.parametrize("texte, attendu", [
    ("375 ml (1 ½ tasse) de sirop d'érable", ("375", "ml (1 ½ tasse)", "sirop d'érable")),
    ("1 1/2 livres carottes râpées", ("1 1/2", "livres", "carottes râpées")),
    ("6-7 t pommes à cuisson", ("6-7", "t", "pommes à cuisson")),
    ("2 c. à soupe de beurre", ("2", "c. à soupe", "beurre")),
    ("1 grosse boîte haricots noirs", ("1", "grosse boîte", "haricots noirs")),
    ("2 gousses d’ail", ("2", "gousses", "ail")),
    ("2 œufs", ("2", "", "œufs")),
    ("Sel et poivre", ("", "", "Sel et poivre")),
    ("2,5 kg de patates", ("2,5", "kg", "patates")),
    ("1 g", ("1", "", "g")),
])
def test_decouper(texte, attendu):
    assert ing.decouper(texte) == attendu


def test_convertir_ingredients_mais_pas_preparation_ni_notes():
    md = "\n".join([
        "# Tarte", "", "## Ingrédients", "", "*Pâte*", "", "- 250 g farine", "- 1 pincée sel",
        "", "## Préparation", "", "- Mélanger.", "", "## Notes", "", "- Se congèle.",
    ])
    out = ing.convertir(md)
    assert '<div class="ingredients" markdown>' in out
    assert "| 250 | g | farine |" in out and "| 1 | pincée | sel |" in out
    assert "- Mélanger." in out and "- Se congèle." in out
    assert out.count("<table") == 0  # le HTML du tableau est produit par Markdown, pas ici


def test_listes_sans_titre_ingredients_et_sous_sections():
    md = "# Croustade\n\n### Pommes\n\n- 15 ml jus de citron\n\n## Préparation\n\n1. Cuire."
    out = ing.convertir(md)
    assert "| 15 | ml | jus de citron |" in out
    assert "1. Cuire." in out


def test_anciennes_enveloppes_retirees_et_barres_echappees():
    md = '## Ingrédients\n\n<div class="ingredients" markdown>\n\n- 1 c|2\n\n</div>\n'
    out = ing.convertir(md)
    assert out.count('<div class="ingredients" markdown>') == 1
    assert "c\\|2" in out
