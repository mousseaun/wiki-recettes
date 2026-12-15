"""Tests du convertisseur PmWiki -> Markdown (python -m pytest tests)."""
import importlib.util
from pathlib import Path

from bs4 import BeautifulSoup

spec = importlib.util.spec_from_file_location(
    "migrer_pmwiki", Path(__file__).parent.parent / "scripts" / "migrer_pmwiki.py"
)
import sys
mig = importlib.util.module_from_spec(spec)
sys.modules["migrer_pmwiki"] = mig  # requis par dataclasses
spec.loader.exec_module(mig)

URL = "https://normandmousseau.com/wiki/pmwiki.php?n=Soupes.SoupeTest"
PAGE = """<div id="wikitext">
<table class="zebra" border="0" width="90%"><tbody>
<tr class="ind1"><td align="center">1</td><td align="center">grosse boîte</td><td>haricots noirs</td></tr>
<tr class="ind2"><td align="center">3</td><td>&nbsp;</td><td>tomates épépinées</td></tr>
<tr class="ind1"><td>&nbsp;</td><td>&nbsp;</td><td>Fromage râpé</td><td>&nbsp;</td></tr>
</tbody></table>
<div class="vspace"></div><h2>Préparation</h2>
<ol><li>Réduire en <strong>purée</strong>.
</li><li>Laisser mijoter.
</li></ol>
<p><img src="/wiki/uploads/Soupes/photo.jpg" alt="La soupe"></p>
<div class="vspace"></div><h2>Source</h2>
<p>La Presse (30 janvier 2015) <a class="urllink" href="https://lapresse.ca/x">article</a>
</p></div>"""


def conv(titre="Soupe test", etiquettes=None):
    e = mig.Entree("Soupes.SoupeTest", titre, "soupes", etiquettes or [])
    w = BeautifulSoup(PAGE, "html.parser").select_one("#wikitext")
    return mig.vers_markdown(e, w, URL)


def test_ingredients_en_liste_zebree():
    md, _ = conv()
    assert "## Ingrédients\n\n<div class=\"ingredients\" markdown>\n\n- 1 grosse boîte haricots noirs\n- 3 tomates épépinées\n- Fromage râpé\n\n</div>" in md


def test_preparation_source_et_liens():
    md, _ = conv()
    assert "1. Réduire en **purée**.\n2. Laisser mijoter." in md
    assert "## Source\n\nLa Presse (30 janvier 2015) [article](https://lapresse.ca/x)" in md


def test_images():
    md, images = conv()
    assert images == [("https://normandmousseau.com/wiki/uploads/Soupes/photo.jpg", "soupe-test-1.jpg")]
    assert "![La soupe](images/soupe-test-1.jpg){ loading=lazy }" in md
    assert 'image: "images/soupe-test-1.jpg"' in md


def test_front_matter():
    md, _ = conv(etiquettes=["thermomix"])
    assert md.startswith('---\ntitle: "Soupe test"\ntags:\n  - "thermomix"\n')
    assert 'pmwiki: "Soupes.SoupeTest"' in md
    assert "\n# Soupe test\n" in md


def test_nom_page():
    assert mig.nom_page("https://normandmousseau.com/wiki/pmwiki.php?n=Entr%c3%a9es.Hummus") == "Entrées.Hummus"
    assert mig.nom_page("https://x/pmwiki.php?n=Main.Accueil?action=edit") == "Main.Accueil"
    assert mig.nom_page("https://lapresse.ca") is None


def test_lien_brut_affiche_le_domaine():
    c = mig.Convertisseur(URL, [], "x")
    a = BeautifulSoup('<a href="https://www.ricardo.com/a?b=1">https://www.ricardo.com/a?b=1</a>', "html.parser").a
    assert c.en_ligne(a) == "[ricardo.com](https://www.ricardo.com/a?b=1)"


def test_ingredients_sans_titre_avec_sous_listes():
    page = """<div id="wikitext"><p><em>Gâteau</em></p><ul><li>2 tasses sucre</li></ul>
    <p><em>Crémage</em></p><ul><li>250 g fromage</li></ul><h3>Préparation</h3><ol><li>Cuire.</li></ol></div>"""
    e = mig.Entree("Main.G", "Gâteau test", "desserts")
    md, _ = mig.vers_markdown(e, BeautifulSoup(page, "html.parser").select_one("#wikitext"), URL)
    assert '## Ingrédients\n\n<div class="ingredients" markdown>\n\n*Gâteau*\n\n- 2 tasses sucre' in md
    assert "</div>\n\n## Préparation\n\n1. Cuire." in md
