"""Hook MkDocs : liste automatiquement les recettes dans les pages de catégories.

Dans une page, le marqueur

    <!-- liste-recettes -->                 recettes du dossier de la page
    <!-- liste-recettes tag=thermomix -->   recettes de toutes les catégories ayant l'étiquette

est remplacé par la liste des recettes (titre tiré du front matter), groupées par
le champ `section:` des recettes s'il existe. L'ordre des sections peut être fixé par
une liste `sections:` dans le front matter de la page de catégorie.
Documentation des hooks : https://www.mkdocs.org/user-guide/configuration/#hooks
"""
from __future__ import annotations

import posixpath
import re
from collections import OrderedDict

import yaml

MARQUEUR = re.compile(r"<!--\s*liste-recettes(?:\s+tag=([^\s>]+))?\s*-->")
FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
_cache: dict[str, dict] = {}


def _meta(f) -> dict:
    if f.src_uri not in _cache:
        with open(f.abs_src_path, encoding="utf-8") as fh:
            m = FRONT.match(fh.read())
        _cache[f.src_uri] = (yaml.safe_load(m.group(1)) or {}) if m else {}
    return _cache[f.src_uri]


def _titre(f, meta) -> str:
    return str(meta.get("title") or posixpath.splitext(posixpath.basename(f.src_uri))[0])


def on_pre_build(config):
    _cache.clear()


def on_page_markdown(markdown, page, config, files):
    m = MARQUEUR.search(markdown)
    if not m:
        return markdown
    tag = m.group(1)
    ici = posixpath.dirname(page.file.src_uri)
    recettes = []
    for f in files.documentation_pages():
        uri = f.src_uri
        if not uri.startswith("recettes/") or posixpath.basename(uri) == "index.md":
            continue
        meta = _meta(f)
        if tag:
            if tag not in [str(t).lower() for t in (meta.get("tags") or [])]:
                continue
            groupe = (meta.get("categorie_titre")
                      or _titre_categorie(files, posixpath.dirname(uri)))
        else:
            if posixpath.dirname(uri) != ici:
                continue
            groupe = meta.get("section") or ""
        lien = posixpath.relpath(uri, ici)
        recettes.append((str(groupe), _titre(f, meta), lien))

    ordre = [str(s) for s in (page.meta.get("sections") or [])]
    groupes: "OrderedDict[str, list]" = OrderedDict((s, []) for s in [""] + ordre)
    for groupe, titre, lien in sorted(recettes, key=lambda r: (r[0].lower(), _cle(r[1]))):
        groupes.setdefault(groupe, []).append((titre, lien))

    lignes = []
    for groupe, items in groupes.items():
        if not items:
            continue
        if groupe:
            lignes += ["", f"## {groupe}", ""]
        items.sort(key=lambda x: _cle(x[0]))
        lignes += [f"- [{t}]({l})" for t, l in items]
    if not recettes:
        lignes = ["*Aucune recette pour l'instant.*"]
    bloc = '<div class="liste-recettes" markdown>\n\n' + "\n".join(lignes).strip() + "\n\n</div>"
    return markdown[: m.start()] + bloc + markdown[m.end():]


def _cle(texte: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()


def _titre_categorie(files, dossier: str) -> str:
    f = files.get_file_from_path(posixpath.join(dossier, "index.md"))
    if f is None:
        return dossier
    with open(f.abs_src_path, encoding="utf-8") as fh:
        texte = fh.read()
    h1 = re.search(r"^# (.+)$", texte, re.M)
    return h1.group(1).strip() if h1 else dossier
