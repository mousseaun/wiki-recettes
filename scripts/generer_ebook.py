#!/usr/bin/env python3
"""Génère un livre numérique (EPUB) de toutes les recettes, avec pandoc.

    python scripts/generer_ebook.py                  # -> mes-meilleures-recettes.epub
    python scripts/generer_ebook.py -o recettes.epub

Ordre : catégories du menu (docs/.nav.yml), puis sections (champ `sections:` de la page
de catégorie), puis recettes en ordre alphabétique. Les ingrédients sont mis en tableau
à 3 colonnes comme sur le site (hooks/ingredients.py). Requiert pandoc
(https://pandoc.org/MANUAL.html#epubs) ; `pip install pypandoc_binary` l'installe au besoin.
"""
from __future__ import annotations

import argparse
import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parent.parent
DOCS = RACINE / "docs"
FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)

_spec = importlib.util.spec_from_file_location("ingredients", RACINE / "hooks" / "ingredients.py")
ingredients = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ingredients)

CSS = """
body { font-family: Verdana, Tahoma, sans-serif; line-height: 1.45; }
h1 { color: #555; border-bottom: 3px solid #92847b; padding-bottom: .2em; }
h1, h2 { page-break-before: always; break-before: page; }
h2 { color: #555; margin-top: 0; }
h2.section-titre { color: #92847b; font-variant: small-caps; text-align: center; }
h3 { color: #666; font-size: 1.05em; }
p.fiche { font-size: .85em; color: #555; border-left: 3px solid #92847b; padding-left: .6em; }
table { width: 100%; table-layout: fixed; border-collapse: collapse; margin: .4em 0 1em; font-size: .92em; }
thead { display: none; }
col { width: auto !important; }
col:nth-child(1) { width: 14% !important; }
col:nth-child(2) { width: 24% !important; }
td { padding: .25em .5em; vertical-align: top; }
td:first-child { text-align: right; white-space: nowrap; width: 15%; }
td:nth-child(2) { color: #666; width: 25%; }
tbody tr:nth-child(odd) { background: #e6e6e6; }
img { max-width: 100%; }
"""


def lire(f: Path) -> tuple[dict, str]:
    texte = f.read_text(encoding="utf-8")
    m = FRONT.match(texte)
    if not m:
        return {}, texte
    return yaml.safe_load(m.group(1)) or {}, texte[m.end():]


def cle(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def categories() -> list[tuple[str, Path]]:
    nav = yaml.safe_load((DOCS / ".nav.yml").read_text(encoding="utf-8"))["nav"]
    sortie = []
    for entree in nav:
        if isinstance(entree, dict):
            (titre, chemin), = entree.items()
            p = DOCS / chemin
            if p.name == "index.md" and p.parent.parent.name == "recettes":
                sortie.append((titre, p.parent))
    return sortie


PHOTOS_PRIVEES: Path | None = None   # --photos : photos réservées à l'ebook (pas au site)


def photo_privee(f: Path) -> Path | None:
    if PHOTOS_PRIVEES is None:
        return None
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        p = PHOTOS_PRIVEES / f"{f.stem}{ext}"
        if p.exists():
            return p
    return None


def recette_md(f: Path) -> str:
    meta, corps = lire(f)
    titre = str(meta.get("title") or f.stem)
    corps = re.sub(r"^# .*\n", "", corps, count=1, flags=re.M)        # titre déjà ajouté
    corps = corps.replace("{ .fiche-recette }", "")
    corps = ingredients.convertir(corps)
    # Tableaux : retirer l'enveloppe HTML et vider l'en-tête (tableau sans en-tête).
    corps = re.sub(r'^\s*<div class="ingredients" markdown>\s*$|^\s*</div>\s*$', "", corps, flags=re.M)
    corps = corps.replace("| Qté | Unité | Ingrédient |", "|   |   |   |")
    # Descendre les titres d'un niveau (## -> ###) : la recette est elle-même un ##.
    corps = re.sub(r"^(#{2,5}) ", lambda m: "#" + m.group(1) + " ", corps, flags=re.M)
    # Images relatives -> chemin absolu, pour pandoc.
    corps = re.sub(r"!\[([^\]]*)\]\((images/[^)\s]+)\)(\{[^}]*\})?",
                   lambda m: f"![{m.group(1)}]({(f.parent / m.group(2)).as_posix()})", corps)
    fiche = []
    for cle_, nom in (("portions", "Portions"), ("preparation", "Préparation"), ("cuisson", "Cuisson")):
        if meta.get(cle_) and f"**{nom}**" not in corps:
            fiche.append(f"**{nom}** : {meta[cle_]}")
    entete = f"## {titre}\n\n"
    privee = photo_privee(f)
    if privee and "![" not in corps:
        entete += f"![{titre}]({privee.as_posix()})\n\n"
    if fiche:
        entete += "::: fiche\n" + " · ".join(fiche) + "\n:::\n\n"
    return entete + re.sub(r"\n{3,}", "\n\n", corps).strip() + "\n"


def livre() -> str:
    parties = []
    for titre_cat, dossier in categories():
        meta, intro = lire(dossier / "index.md")
        intro = re.sub(r"^# .*\n", "", intro, count=1, flags=re.M)
        intro = re.sub(r"<!--.*?-->", "", intro, flags=re.S)
        intro = re.sub(r"^Les recettes de cette catégorie.*$", "", intro, flags=re.M).strip()
        parties.append(f"# {titre_cat}\n\n{intro}\n")
        groupes: dict[str, list[Path]] = {}
        for f in dossier.glob("*.md"):
            if f.name == "index.md":
                continue
            m, _ = lire(f)
            groupes.setdefault(str(m.get("section") or ""), []).append(f)
        ordre = [""] + [str(s) for s in (meta.get("sections") or [])]
        ordre += sorted(set(groupes) - set(ordre), key=cle)
        for section in ordre:
            fichiers = groupes.get(section)
            if not fichiers:
                continue
            if section:
                parties.append(f"## {section} {{.section-titre .unnumbered}}\n")
            for f in sorted(fichiers, key=lambda p: cle(str(lire(p)[0].get("title") or p.stem))):
                parties.append(recette_md(f))
    return "\n\n".join(parties)


def pandoc() -> str:
    exe = shutil.which("pandoc")
    if exe:
        return exe
    try:
        import pypandoc
        return pypandoc.get_pandoc_path()
    except Exception:
        sys.exit("pandoc introuvable : installez-le (https://pandoc.org/installing.html) "
                 "ou faites « pip install pypandoc_binary ».")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", "--sortie", type=Path, default=RACINE / "mes-meilleures-recettes.epub")
    ap.add_argument("--auteur", default="Normand Mousseau")
    ap.add_argument("--markdown", action="store_true", help="écrire aussi le Markdown intermédiaire")
    ap.add_argument("--photos", type=Path,
                    help="dossier de photos réservées à l'ebook, nommées comme la recette "
                         "(ex. brioche-king-arthur.jpg) ; elles ne vont pas sur le site")
    args = ap.parse_args(argv)
    global PHOTOS_PRIVEES
    PHOTOS_PRIVEES = args.photos

    md = livre()
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "livre.md").write_text(md, encoding="utf-8")
        (t / "style.css").write_text(CSS, encoding="utf-8")
        (t / "meta.yaml").write_text(yaml.safe_dump({
            "title": "Mes meilleures recettes",
            "author": args.auteur,
            "lang": "fr-CA",
            "date": date.today().isoformat(),
        }, allow_unicode=True), encoding="utf-8")
        if args.markdown:
            shutil.copy(t / "livre.md", args.sortie.with_suffix(".md"))
        subprocess.run([
            pandoc(), str(t / "livre.md"), "--metadata-file", str(t / "meta.yaml"),
            "-f", "markdown+pipe_tables+fenced_divs+bracketed_spans",
            "-o", str(args.sortie), "--toc", "--toc-depth=2", "--split-level=2",
            "--css", str(t / "style.css"),
        ], check=True)
    n = sum(1 for _, d in categories() for f in d.glob("*.md") if f.name != "index.md")
    print(f"{args.sortie} : {n} recettes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
