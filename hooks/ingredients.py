"""Hook MkDocs : affiche les listes d'ingrédients en tableau zébré à 3 colonnes.

Dans les fichiers, les ingrédients restent de simples listes à puces, faciles à écrire :

    - 375 ml (1 ½ tasse) de sirop d'érable
    - 2 œufs
    - Sel et poivre

À la construction du site, chaque liste à puces qui n'est pas dans une section de
préparation, de notes ou de source devient un tableau « quantité | unité | ingrédient »,
comme les tables « zebra » de l'ancien PmWiki. Le découpage est heuristique : une
ligne non reconnue va entièrement dans la colonne « ingrédient ».
Documentation des hooks : https://www.mkdocs.org/user-guide/configuration/#hooks
"""
from __future__ import annotations

import re

# Sections dont les listes à puces ne sont pas des ingrédients.
SECTIONS_EXCLUES = re.compile(
    r"^(pr[ée]paration|instructions?|[ée]tapes?|m[ée]thode|montage|cuisson|notes?|"
    r"commentaires?|remarques?|source|origine|variantes?|variations?|trucs?|"
    r"conservation|saumurage|astuces?)\b",
    re.I,
)

_NOMBRE = r"(?:\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?|[½¼¾⅓⅔⅛])"
QUANTITE = re.compile(
    rf"^(?P<q>{_NOMBRE}(?:\s+(?:\d+\s*/\s*\d+|[½¼¾⅓⅔⅛]))?"
    rf"(?:\s*(?:-|–|à|a)\s*{_NOMBRE}(?:\s+\d+/\d+)?)?)(?=\s|$|[a-zA-Zµ])\s*"
)
UNITES = sorted(
    """
    c. à soupe|c. à table|c. à thé|c. à café|c.à.soupe|c.à.thé|c.à soupe|c.à thé|c.à.s.|c.à.t.|
    c. a soupe|c. a thé|c à soupe|c à thé|c. thé|c. soupe|c thé|c soupe|c à table|c à tab.|c. à tab.|càs|càt|c.a.s.|c.a.t.|g.|c.s.|c.t.|cuillères à soupe|cuillère à soupe|cuillères à thé|cuillère à thé|
    cuil. à soupe|cuil. à thé|tasses|tasse|t.|t|ml|mL|l|L|cl|dl|kg|g|mg|lb|lbs|livres|livre|oz|
    onces|once|pincées|pincée|gousses|gousse|grosses boîtes|grosse boîte|petites boîtes|
    petite boîte|boîtes|boîte|conserves|conserve|feuilles|feuille|tranches|tranche|branches|
    branche|bottes|botte|bouquets|bouquet|sachets|sachet|paquets|paquet|enveloppes|enveloppe|
    cubes|cube|pintes|pinte|verres|verre|traits|trait|brins|brin|poignées|poignée|morceaux|
    morceau|pouces|pouce|gros|grosse|grosses|petit|petite|petits|petites|moyen|moyenne|moyens|
    moyennes|bâtons|bâton|tiges|tige|filets|filet|rondelles|rondelle|lanières|lanière|
    gallons|gallon|pots|pot|bocaux|bocal|cuillerées|cuillerée|cs|ct|tbsp|tsp|cup|cups
    """.replace("\n", "").replace(" |", "|").replace("| ", "|").strip().split("|"),
    key=len,
    reverse=True,
)
UNITE = re.compile(
    r"^(?P<u>(?:" + "|".join(re.escape(u) for u in UNITES if u) + r"))(?=\s|$|\)|,)\s*"
    r"(?P<p>\([^)]*\))?\s*"
)
ARTICLE = re.compile(r"^(?:de |d'|d’|du |des )", re.I)


def decouper(texte: str) -> tuple[str, str, str]:
    """« 375 ml (1 ½ tasse) de sirop » -> ("375", "ml (1 ½ tasse)", "sirop")."""
    t = texte.strip()
    m = QUANTITE.match(t)
    if not m:
        return "", "", t
    q, reste = m.group("q").strip(), t[m.end():]
    u = ""
    mu = UNITE.match(reste)
    # « 2 gros oignons » : « gros » est une unité seulement s'il reste un mot après.
    if mu and reste[mu.end():].strip():
        u = mu.group("u") + (" " + mu.group("p") if mu.group("p") else "")
        reste = reste[mu.end():]
        reste = ARTICLE.sub("", reste) if not re.match(r"^(?:des |du )", reste, re.I) else reste
    elif reste.startswith("("):  # « 2 (540 ml) boîtes… »
        pass
    return q, u.strip(), reste.strip()


def _cellule(s: str) -> str:
    return s.replace("|", "\\|")


def tableau(lignes: list[str]) -> list[str]:
    sortie = ['<div class="ingredients" markdown>', "", "| Qté | Unité | Ingrédient |",
              "|---:|:---|:---|"]
    for l in lignes:
        q, u, i = decouper(l)
        sortie.append(f"| {_cellule(q)} | {_cellule(u)} | {_cellule(i)} |")
    return sortie + ["", "</div>"]


PUCE = re.compile(r"^[-*+] (.*)$")
TITRE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*$")
DIV = re.compile(r'^\s*<div class="ingredients" markdown(?:="1")?>\s*$|^\s*</div>\s*$')


def convertir(markdown: str) -> str:
    """Remplace les listes d'ingrédients (puces de premier niveau) par des tableaux."""
    lignes = markdown.split("\n")
    # Retirer d'anciennes enveloppes <div class="ingredients"> écrites à la main.
    lignes = [l for l in lignes if not DIV.match(l)]
    sortie: list[str] = []
    titres: dict[int, str] = {}
    dans_code = False
    i = 0
    while i < len(lignes):
        l = lignes[i]
        if l.startswith("```"):
            dans_code = not dans_code
        mt = TITRE.match(l) if not dans_code else None
        if mt:
            niveau = len(mt.group(1))
            titres = {k: v for k, v in titres.items() if k < niveau}
            titres[niveau] = mt.group(2)
        mp = PUCE.match(l) if not dans_code else None
        if mp:
            bloc = []
            while i < len(lignes) and PUCE.match(lignes[i]):
                bloc.append(PUCE.match(lignes[i]).group(1))
                i += 1
            exclu = any(SECTIONS_EXCLUES.match(t) for n, t in titres.items() if n >= 2)
            if exclu:
                sortie += [f"- {b}" for b in bloc]
            else:
                if sortie and sortie[-1].strip():
                    sortie.append("")
                sortie += tableau(bloc)
                if i < len(lignes) and lignes[i].strip():
                    sortie.append("")
            continue
        sortie.append(l)
        i += 1
    return "\n".join(sortie)


def on_page_markdown(markdown, page, config, files):
    uri = page.file.src_uri
    if not uri.startswith("recettes/") or uri.endswith("index.md"):
        return markdown
    return convertir(markdown)
