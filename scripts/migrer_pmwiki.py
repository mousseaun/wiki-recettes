#!/usr/bin/env python3
"""Migre les recettes de l'ancien wiki PmWiki « Mes meilleures recettes » vers docs/recettes/.

Le script parcourt les pages de catégories du PmWiki, télécharge chaque recette
(HTML rendu, div #wikitext), la convertit en Markdown au format du nouveau wiki et
récupère les images. Il écrit aussi un rapport (migration-pmwiki.md) des pages
absentes ou en erreur.

Il est prévu pour tourner dans GitHub Actions (workflow « Migrer le PmWiki »),
mais fonctionne aussi en local :

    python scripts/migrer_pmwiki.py                # tout migrer
    python scripts/migrer_pmwiki.py --limite 5     # essai sur 5 recettes
    python scripts/migrer_pmwiki.py --remplacer    # écraser les fichiers existants
"""
from __future__ import annotations

import argparse
import re
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse, parse_qs

import requests
from bs4 import BeautifulSoup, NavigableString, Tag

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_RECETTES = RACINE / "docs" / "recettes"
BASE = "https://normandmousseau.com/wiki/pmwiki.php"
ENTETES = {"User-Agent": "wiki-recettes-migration/1.0 (+https://github.com/mousseaun/wiki-recettes)"}

# Page de catégorie PmWiki -> dossier du nouveau wiki (None = étiquette seulement).
CATEGORIES = {
    "Déjeuner.Déjeuner": "dejeuner",
    "Entrées.Entrées": "entrees",
    "Soupes.Soupes": "soupes",
    "Pains.Pains": "pains",
    "Accompagnements.Accompagnements": "accompagnements",
    "Plats.PlatsPrincipaux": "plats",
    "Main.Desserts": "desserts",
    "Boissons.Boissons": "boissons",
    "Thermomix.Thermomix": None,
}
# Sous-titres de la page Thermomix -> dossier, pour les recettes qui n'existent que là.
THERMOMIX_SECTIONS = {
    "apéritif": "entrees", "aperitif": "entrees", "entrées": "entrees", "soupes": "soupes",
    "plats principaux": "plats", "desserts": "desserts", "pains": "pains",
    "accompagnements": "accompagnements", "boissons": "boissons", "déjeuner": "dejeuner",
}
PAGES_IGNOREES = {"Main.Accueil", "Site.RecentChanges", "Site.SideBar", "Main.HomePage"}


# --------------------------------------------------------------------------- utilitaires
def slugifier(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return t or "recette"


def espaces(texte: str) -> str:
    return re.sub(r"\s+", " ", texte.replace("\xa0", " ")).strip()


def yaml_chaine(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def nom_page(href: str) -> str | None:
    """Extrait « Groupe.Page » d'un lien pmwiki.php?n=Groupe.Page (sans ?action=...)."""
    if not href or "pmwiki.php" not in href:
        return None
    n = parse_qs(urlparse(href).query).get("n")
    if not n:
        return None
    return unquote(n[0]).split("?")[0]


class Client:
    """Requêtes séquentielles, avec pause et nouvelles tentatives (serveur lent)."""

    def __init__(self, pause: float = 0.5):
        self.session = requests.Session()
        self.session.headers.update(ENTETES)
        self.pause = pause

    def get(self, url: str, **kw) -> requests.Response:
        for essai in range(4):
            try:
                rep = self.session.get(url, timeout=90, **kw)
                time.sleep(self.pause)
                return rep
            except requests.RequestException:
                if essai == 3:
                    raise
                time.sleep(5 * (essai + 1))
        raise RuntimeError("inaccessible")

    def page(self, nom: str) -> tuple[int, str]:
        rep = self.get(BASE, params={"n": nom})
        rep.encoding = rep.encoding or "utf-8"
        return rep.status_code, rep.text


# --------------------------------------------------------------------------- inventaire
@dataclass
class Entree:
    nom: str                       # Groupe.Page
    titre: str                     # texte du lien
    dossier: str | None = None
    etiquettes: list[str] = field(default_factory=list)
    existe: bool = True
    dossier_provisoire: bool = False   # dossier déduit de la page Thermomix seulement


def inventaire(client: Client) -> dict[str, Entree]:
    entrees: dict[str, Entree] = {}
    for page_cat, dossier in CATEGORIES.items():
        _, html = client.page(page_cat)
        wiki = BeautifulSoup(html, "html.parser").select_one("#wikitext")
        if wiki is None:
            print(f"! catégorie introuvable : {page_cat}", file=sys.stderr)
            continue
        section = None
        for el in wiki.descendants:
            if isinstance(el, Tag) and el.name in ("h1", "h2", "h3", "h4"):
                section = espaces(el.get_text())
            if not (isinstance(el, Tag) and el.name == "a"):
                continue
            nom = nom_page(el.get("href", ""))
            if not nom or nom in PAGES_IGNOREES or nom in CATEGORIES:
                continue
            titre = espaces(el.get_text())
            e = entrees.setdefault(nom, Entree(nom, titre))
            if "createlink" in (el.get("class") or []):
                e.existe = False
            if dossier is None:  # page Thermomix
                if "thermomix" not in e.etiquettes:
                    e.etiquettes.append("thermomix")
                if e.dossier is None and section:
                    e.dossier = THERMOMIX_SECTIONS.get(section.lower())
                    e.dossier_provisoire = e.dossier is not None
            else:
                if e.dossier is None or e.dossier_provisoire:
                    e.dossier, e.dossier_provisoire = dossier, False
                if section and dossier == "plats":
                    t = section.lower()
                    if t not in e.etiquettes:
                        e.etiquettes.append(t)
    for e in entrees.values():
        e.dossier = e.dossier or "plats"
    return entrees


# --------------------------------------------------------------------------- conversion
class Convertisseur:
    """Convertit le HTML rendu d'une page PmWiki (#wikitext) en Markdown."""

    def __init__(self, page_url: str, images: list[tuple[str, str]], slug: str):
        self.page_url = page_url
        self.images = images      # [(url absolue, nom de fichier local)]
        self.slug = slug

    # -- en ligne ---------------------------------------------------------
    def en_ligne(self, noeud) -> str:
        if isinstance(noeud, NavigableString):
            return re.sub(r"\s+", " ", str(noeud).replace("\xa0", " "))
        if not isinstance(noeud, Tag):
            return ""
        nom = noeud.name
        interieur = "".join(self.en_ligne(c) for c in noeud.children)
        if nom in ("strong", "b"):
            return f"**{interieur.strip()}**" if interieur.strip() else ""
        if nom in ("em", "i"):
            return f"*{interieur.strip()}*" if interieur.strip() else ""
        if nom == "br":
            return "  \n"
        if nom == "img":
            return self.image(noeud)
        if nom == "a":
            href = noeud.get("href", "")
            texte = interieur.strip()
            if not href or "createlink" in (noeud.get("class") or []):
                return texte
            if noeud.find("img"):
                return texte  # image cliquable : garder l'image seulement
            url = urljoin(self.page_url, href)
            if not texte or texte == href or texte == url:  # lien brut : afficher le domaine
                texte = urlparse(url).netloc.removeprefix("www.") or url
            return f"[{texte}]({url})"
        if nom in ("sup", "sub", "span", "font", "small", "big", "u", "code", "tt"):
            return interieur
        return interieur

    def image(self, img: Tag) -> str:
        src = img.get("src")
        if not src:
            return ""
        url = urljoin(self.page_url, src)
        ext = Path(urlparse(url).path).suffix.lower() or ".jpg"
        if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
            ext = ".jpg"
        nom = f"{self.slug}-{len(self.images) + 1}{ext}"
        self.images.append((url, nom))
        alt = espaces(img.get("alt") or "") or "photo"
        return f"![{alt}](images/{nom}){{ loading=lazy }}"

    # -- blocs ------------------------------------------------------------
    def table(self, t: Tag) -> list[str]:
        lignes = []
        for tr in t.find_all("tr"):
            cellules = [espaces("".join(self.en_ligne(c) for c in td.children))
                        for td in tr.find_all(["td", "th"], recursive=False)]
            cellules = [c for c in cellules if c]
            if cellules:
                lignes.append(cellules)
        if not lignes:
            return []
        # Tables d'ingrédients (qté | unité | ingrédient) : une liste se lit mieux.
        return [f"- {' '.join(c)}" for c in lignes]

    def liste(self, l: Tag, niveau: int = 0) -> list[str]:
        sortie = []
        for i, li in enumerate(l.find_all("li", recursive=False), 1):
            puce = f"{i}." if l.name == "ol" else "-"
            texte, sous = [], []
            for c in li.children:
                if isinstance(c, Tag) and c.name in ("ul", "ol"):
                    sous += self.liste(c, niveau + 1)
                elif isinstance(c, Tag) and c.name == "div" and "vspace" in (c.get("class") or []):
                    continue
                else:
                    texte.append(self.en_ligne(c))
            ligne = espaces("".join(texte).replace("  \n", "\x00")).replace("\x00", "  \n")
            sortie.append("    " * niveau + f"{puce} {ligne}")
            sortie += sous
        return sortie

    def blocs(self, conteneur: Tag) -> list[list[str]]:
        sortie: list[list[str]] = []
        en_ligne: list[str] = []

        def vider():
            texte = "".join(en_ligne).strip()
            if texte:
                sortie.append([texte])
            en_ligne.clear()

        for c in conteneur.children:
            if isinstance(c, NavigableString):
                en_ligne.append(self.en_ligne(c))
                continue
            if not isinstance(c, Tag):
                continue
            n = c.name
            if n in ("h1", "h2", "h3", "h4", "h5", "h6"):
                vider()
                niveau = {"h1": 2, "h2": 2, "h3": 3}.get(n, 4)
                titre = espaces(c.get_text())
                if titre:
                    sortie.append([f"{'#' * niveau} {titre}"])
            elif n == "table":
                vider()
                sortie.append(self.table(c) or [])
            elif n in ("ul", "ol"):
                vider()
                sortie.append(self.liste(c))
            elif n == "p":
                vider()
                texte = "".join(self.en_ligne(x) for x in c.children).strip()
                if texte:
                    sortie.append([texte])
            elif n == "hr":
                vider()
                sortie.append(["---"])
            elif n == "pre":
                vider()
                sortie.append(["```", c.get_text().rstrip(), "```"])
            elif n == "div" and "vspace" in (c.get("class") or []):
                vider()
            elif n in ("div", "blockquote", "center"):
                vider()
                sortie += self.blocs(c)
            elif n == "dl":
                vider()
                for x in c.find_all(["dt", "dd"]):
                    t = espaces("".join(self.en_ligne(y) for y in x.children))
                    if t:
                        sortie.append([f"**{t}**" if x.name == "dt" else t])
            else:
                en_ligne.append(self.en_ligne(c))
        vider()
        return [b for b in sortie if b]


def vers_markdown(entree: Entree, wikitext: Tag, page_url: str) -> tuple[str, list[tuple[str, str]]]:
    slug = slugifier(entree.titre)
    images: list[tuple[str, str]] = []
    conv = Convertisseur(page_url, images, slug)
    blocs = conv.blocs(wikitext)

    # Le titre de la recette est déjà en H1 : retirer un premier titre identique.
    if blocs and blocs[0][0].lstrip("# ").lower() == entree.titre.lower():
        blocs = blocs[1:]
    # Les pages commencent souvent par les ingrédients (table ou sous-listes « Gâteau »,
    # « Crémage »…), sans titre : ajouter « Ingrédients » devant.
    premier_titre = next((i for i, b in enumerate(blocs) if b[0].startswith("#")), len(blocs))
    a_un_titre_ingr = any(re.match(r"#+ ingr[ée]dients?", b[0], re.I) for b in blocs)
    if (not a_un_titre_ingr and premier_titre > 0
            and any(b[0].startswith("- ") for b in blocs[:premier_titre])):
        blocs.insert(0, ["## Ingrédients"])
        if premier_titre + 1 < len(blocs):  # « ### Préparation » -> « ## Préparation »
            blocs[premier_titre + 1][0] = "## " + blocs[premier_titre + 1][0].lstrip("# ")

    # Entourer les listes d'ingrédients (entre « Ingrédients » et le titre suivant).
    corps: list[str] = []
    dans_ingredients = False
    for b in blocs:
        if b[0].startswith("#"):
            if dans_ingredients:
                corps += ["</div>", ""]
                dans_ingredients = False
            corps += [b[0], ""]
            if re.match(r"#+ ingr[ée]dients?", b[0], re.I):
                corps += ['<div class="ingredients" markdown>', ""]
                dans_ingredients = True
            continue
        corps += b + [""]
    if dans_ingredients:
        corps += ["</div>", ""]

    photo = images[0][1] if images else None
    fm = ["---", f"title: {yaml_chaine(entree.titre)}"]
    if entree.etiquettes:
        fm.append("tags:")
        fm += [f"  - {yaml_chaine(t)}" for t in entree.etiquettes]
    if photo:
        fm.append(f"image: {yaml_chaine('images/' + photo)}")
    fm += [f"pmwiki: {yaml_chaine(entree.nom)}",
           f"date_ajout: {date.today().isoformat()}", "---", ""]
    md = "\n".join(fm + [f"# {entree.titre}", ""] + corps).rstrip() + "\n"
    return re.sub(r"\n{3,}", "\n\n", md), images


# --------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limite", type=int, help="ne migrer que N recettes (essai)")
    ap.add_argument("--remplacer", action="store_true", help="écraser les recettes déjà migrées")
    ap.add_argument("--pause", type=float, default=0.5, help="pause entre requêtes (s)")
    args = ap.parse_args(argv)

    client = Client(args.pause)
    entrees = inventaire(client)
    print(f"{len(entrees)} pages trouvées dans les catégories")

    rapport = {"migrees": [], "absentes": [], "erreurs": [], "images": [], "doublons": []}
    deja: dict[Path, str] = {}
    for i, e in enumerate(sorted(entrees.values(), key=lambda x: x.nom)):
        if args.limite and i >= args.limite:
            break
        if not e.existe:
            rapport["absentes"].append(e)
            continue
        dossier = DOSSIER_RECETTES / e.dossier
        cible = dossier / f"{slugifier(e.titre)}.md"
        if cible in deja:  # deux pages de même titre
            e.titre = f"{e.titre} ({e.nom.split('.')[0]})"
            cible = dossier / f"{slugifier(e.titre)}.md"
            rapport["doublons"].append(e)
        deja[cible] = e.nom
        if cible.exists() and not args.remplacer:
            continue
        url = f"{BASE}?n={e.nom}"
        try:
            statut, html = client.page(e.nom)
            wiki = BeautifulSoup(html, "html.parser").select_one("#wikitext")
            if statut != 200 or wiki is None or not wiki.get_text(strip=True):
                rapport["absentes"].append(e)
                continue
            md, images = vers_markdown(e, wiki, url)
            dossier.mkdir(parents=True, exist_ok=True)
            for src, nom in images:
                try:
                    rep = client.get(src)
                    rep.raise_for_status()
                    (dossier / "images").mkdir(exist_ok=True)
                    (dossier / "images" / nom).write_bytes(rep.content)
                except Exception as err:  # image perdue : on garde la recette
                    rapport["images"].append((e, src, str(err)))
                    md = md.replace(f"images/{nom}", src)
            cible.write_text(md, encoding="utf-8")
            rapport["migrees"].append((e, cible.relative_to(RACINE)))
            print(f"[{i + 1}/{len(entrees)}] {e.nom} -> {cible.relative_to(RACINE)} ({len(images)} image(s))")
        except Exception as err:
            rapport["erreurs"].append((e, str(err)))
            print(f"! {e.nom} : {err}", file=sys.stderr)

    lignes = [f"# Rapport de migration du PmWiki ({date.today().isoformat()})", "",
              f"- Recettes migrées : {len(rapport['migrees'])}",
              f"- Pages absentes ou vides : {len(rapport['absentes'])}",
              f"- Erreurs : {len(rapport['erreurs'])}",
              f"- Images non récupérées : {len(rapport['images'])}", ""]
    if rapport["absentes"]:
        lignes += ["## Pages absentes ou vides", ""] + [f"- {e.titre} (`{e.nom}`)" for e in rapport["absentes"]] + [""]
    if rapport["erreurs"]:
        lignes += ["## Erreurs", ""] + [f"- {e.titre} (`{e.nom}`) : {m}" for e, m in rapport["erreurs"]] + [""]
    if rapport["images"]:
        lignes += ["## Images non récupérées", ""] + [f"- {e.titre} : {s} ({m})" for e, s, m in rapport["images"]] + [""]
    if rapport["doublons"]:
        lignes += ["## Titres en double (renommés)", ""] + [f"- {e.titre} (`{e.nom}`)" for e in rapport["doublons"]] + [""]
    lignes += ["## Recettes migrées", ""] + [f"- [{e.titre}]({p}) ← `{e.nom}`" for e, p in rapport["migrees"]]
    (RACINE / "migration-pmwiki.md").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
