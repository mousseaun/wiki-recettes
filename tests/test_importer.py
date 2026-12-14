"""Tests du script d'import (python -m pytest tests)."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "importer_recette", Path(__file__).parent.parent / "scripts" / "importer_recette.py"
)
imp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(imp)

PAGE = """<html><head><script type="application/ld+json">
{"@context":"https://schema.org","@graph":[
 {"@type":"WebPage","name":"x"},
 {"@type":["Recipe"],"name":"Tarte au sucre &amp; crème",
  "description":"<p>Un classique.</p>",
  "author":{"@type":"Person","name":"Jeanne"},
  "recipeYield":["8","8 portions"],
  "prepTime":"PT20M","cookTime":"PT1H5M","totalTime":"PT1H25M",
  "recipeCategory":"Dessert","keywords":"sucre, tarte, Dessert",
  "recipeIngredient":["1 abaisse","250 ml de cassonade"],
  "recipeInstructions":[
    {"@type":"HowToSection","name":"Garniture","itemListElement":[
      {"@type":"HowToStep","text":"Mélanger."},{"@type":"HowToStep","text":"Verser."}]},
    {"@type":"HowToSection","name":"Cuisson","itemListElement":[
      {"@type":"HowToStep","text":"Cuire 35 min."}]}]}
]}</script></head><body></body></html>"""


def test_duree():
    assert imp.duree_lisible("PT1H30M") == "1 h 30 min"
    assert imp.duree_lisible("PT90M") == "1 h 30 min"
    assert imp.duree_lisible("PT45M") == "45 min"
    assert imp.duree_lisible("P1DT2H") == "26 h"


def test_slug():
    assert imp.slugifier("Pâté chinois à l'érable!") == "pate-chinois-a-l-erable"


def test_extraction_graph_et_sections():
    r = imp.extraire_recette(PAGE)
    md = imp.vers_markdown(r, "https://www.exemple.com/tarte")
    assert 'title: "Tarte au sucre & crème"' in md
    assert "**Portions** : 8 portions" in md
    assert "**Cuisson** : 1 h 5 min" in md
    assert "### Garniture" in md and "### Cuisson" in md
    assert "- 250 ml de cassonade" in md
    assert '  - "dessert"' in md and md.count('"dessert"') == 1
    assert "[exemple.com](https://www.exemple.com/tarte) — Jeanne" in md


def test_instructions_texte_simple():
    secs = imp.etapes("Étape un.\nÉtape deux.")
    assert secs == [(None, ["Étape un.", "Étape deux."])]


def test_sans_recette():
    import pytest
    with pytest.raises(ValueError):
        imp.extraire_recette("<html></html>")


def test_section_unique_nommee_comme_la_recette():
    page = """<script type="application/ld+json">{"@type":"Recipe","name":"Pâté chinois",
    "recipeIngredient":["1 kg de pommes de terre \\u2028"],
    "recipeInstructions":[{"@type":"HowToSection","name":"Pâté chinois",
      "itemListElement":[{"@type":"HowToStep","text":"Cuire. "}]}],
    "@graph":[{"@type":"WebSite","name":"x"}]}</script>"""
    md = imp.vers_markdown(imp.extraire_recette(page), None)
    assert "### " not in md
    assert "- 1 kg de pommes de terre\n" in md
    assert "1. Cuire." in md


def test_image():
    assert imp.premiere_image({"image": ["a/1x1.jpg", "a/16x9.jpg"]}) == "a/16x9.jpg"
    assert imp.premiere_image({"image": {"@type": "ImageObject", "url": "b.png"}}) == "b.png"
    assert imp.premiere_image({}) is None
    md = imp.vers_markdown({"name": "Tarte"}, None, "images/tarte.jpg")
    assert 'image: "images/tarte.jpg"' in md
    assert "![Tarte](images/tarte.jpg){ .photo-recette loading=lazy }" in md


def test_telecharger_image(tmp_path, monkeypatch):
    class Rep:
        headers = {"Content-Type": "image/png"}
        content = b"\x89PNG"
        def raise_for_status(self): pass
    monkeypatch.setattr(imp.requests, "get", lambda *a, **k: Rep())
    chemin = imp.telecharger_image("https://x/y", tmp_path, "tarte")
    assert chemin == tmp_path / "images" / "tarte.png" and chemin.read_bytes() == b"\x89PNG"
