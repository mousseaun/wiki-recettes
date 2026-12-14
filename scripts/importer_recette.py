#!/usr/bin/env python3
"""Importe une recette depuis une page web et l'écrit en Markdown dans docs/recettes/.

La plupart des sites de recettes publient leurs données au format schema.org/Recipe
en JSON-LD (https://schema.org/Recipe ;
https://developers.google.com/search/docs/appearance/structured-data/recipe).
Ce script lit ce bloc, sans dépendre de la mise en page du site.

Exemples :
    python scripts/importer_recette.py https://exemple.com/ma-recette --categorie plats
    python scripts/importer_recette.py --html page.html --categorie desserts --stdout
    python scripts/importer_recette.py URL -c plats --image ma-photo.jpg

La photo annoncée par le site est téléchargée dans docs/recettes/<catégorie>/images/.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
import unicodedata
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_RECETTES = RACINE / "docs" / "recettes"
ENTETES = {
    "User-Agent": "Mozilla/5.0 (compatible; wiki-recettes-import/1.0)",
    "Accept-Language": "fr,en;q=0.8",
}


# --------------------------------------------------------------------------- utilitaires
def nettoyer(texte) -> str:
    """Décode les entités HTML, retire les balises résiduelles et normalise les espaces."""
    if texte is None:
        return ""
    if isinstance(texte, (int, float)):
        return str(texte)
    if isinstance(texte, dict):
        texte = texte.get("text") or texte.get("name") or ""
    texte = html.unescape(str(texte))
    texte = re.sub(r"<[^>]+>", " ", texte)
    return re.sub(r"\s+", " ", texte).strip()


def en_liste(valeur) -> list:
    if valeur is None:
        return []
    return valeur if isinstance(valeur, list) else [valeur]


def slugifier(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return t or "recette"


def duree_lisible(iso: str | None) -> str:
    """Convertit une durée ISO 8601 (ex. PT1H30M) en « 1 h 30 min »."""
    if not iso:
        return ""
    m = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:[\d.]+S)?)?", str(iso).strip(), re.I
    )
    if not m:
        return nettoyer(iso)
    j, h, mn = (int(x) if x else 0 for x in m.groups())
    h += 24 * j
    h, mn = h + mn // 60, mn % 60
    morceaux = ([f"{h} h"] if h else []) + ([f"{mn} min"] if mn else [])
    return " ".join(morceaux)


# --------------------------------------------------------------------------- extraction
def est_recette(noeud) -> bool:
    return isinstance(noeud, dict) and "Recipe" in en_liste(noeud.get("@type"))


def chercher_recette(donnee):
    """Parcourt récursivement le JSON-LD (listes, @graph, objets imbriqués)."""
    if est_recette(donnee):
        return donnee
    if isinstance(donnee, list):
        enfants = donnee
    elif isinstance(donnee, dict):
        enfants = donnee.values()
    else:
        return None
    for enfant in enfants:
        trouve = chercher_recette(enfant)
        if trouve:
            return trouve
    return None


def extraire_recette(page_html: str) -> dict:
    soupe = BeautifulSoup(page_html, "html.parser")
    for balise in soupe.find_all("script", type="application/ld+json"):
        brut = balise.string or balise.get_text()
        if not brut:
            continue
        try:
            donnee = json.loads(brut)
        except json.JSONDecodeError:
            # Certains sites laissent des caractères de contrôle dans le JSON.
            try:
                donnee = json.loads(re.sub(r"[\x00-\x1f]", " ", brut))
            except json.JSONDecodeError:
                continue
        recette = chercher_recette(donnee)
        if recette:
            return recette
    raise ValueError(
        "Aucune donnée schema.org/Recipe trouvée sur cette page. "
        "Donnez plutôt le lien ou le texte à Claude, qui le mettra en forme."
    )


def etapes(instructions) -> list[tuple[str | None, list[str]]]:
    """Renvoie [(titre de section ou None, [étapes...]), ...]."""
    sections: list[tuple[str | None, list[str]]] = []
    courantes: list[str] = []

    def ajouter(element):
        if isinstance(element, str):
            for ligne in re.split(r"\n+", html.unescape(element)):
                if nettoyer(ligne):
                    courantes.append(nettoyer(ligne))
        elif isinstance(element, dict):
            types = en_liste(element.get("@type"))
            if "HowToSection" in types:
                sous = []
                for e in en_liste(element.get("itemListElement")):
                    t = nettoyer(e.get("text") or e.get("name")) if isinstance(e, dict) else nettoyer(e)
                    if t:
                        sous.append(t)
                sections.append((nettoyer(element.get("name")) or None, sous))
            else:  # HowToStep ou objet inconnu
                t = nettoyer(element.get("text") or element.get("name"))
                if t:
                    courantes.append(t)
        elif isinstance(element, list):
            for e in element:
                ajouter(e)

    ajouter(instructions)
    if courantes:
        sections.insert(0, (None, courantes))
    return sections


def auteur(recette) -> str:
    noms = [nettoyer(a) for a in en_liste(recette.get("author"))]
    return ", ".join(n for n in noms if n)


def portions(recette) -> str:
    valeurs = [nettoyer(v) for v in en_liste(recette.get("recipeYield"))]
    valeurs = [v for v in valeurs if v]
    # Plusieurs sites donnent ["4", "4 portions"] : garder la plus descriptive.
    return max(valeurs, key=len) if valeurs else ""


def etiquettes(recette) -> list[str]:
    brut: list[str] = []
    for cle in ("recipeCategory", "recipeCuisine", "keywords"):
        for v in en_liste(recette.get(cle)):
            brut += [x for x in re.split(r"\s*,\s*", nettoyer(v)) if x]
    vues, sortie = set(), []
    for e in brut:
        if e.lower() not in vues and len(e) <= 40:
            vues.add(e.lower())
            sortie.append(e.lower())
    return sortie[:8]


# --------------------------------------------------------------------------- Markdown
def yaml_chaine(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # une chaîne JSON est une chaîne YAML valide


def premiere_image(recette) -> str | None:
    """URL de la plus grande image annoncée (str, liste ou ImageObject)."""
    urls = []
    for img in en_liste(recette.get("image")):
        if isinstance(img, dict):
            img = img.get("url") or img.get("contentUrl")
        if isinstance(img, str) and img.strip():
            urls.append(img.strip())
    # Les sites listent souvent 1x1, 4x3, 16x9 : la dernière est en général la plus large.
    return urls[-1] if urls else None


def vers_markdown(recette: dict, url: str | None, image: str | None = None) -> str:
    """image : chemin relatif (ex. images/tarte.jpg) déjà enregistré, ou None."""
    titre = nettoyer(recette.get("name")) or "Recette sans titre"
    prep = duree_lisible(recette.get("prepTime"))
    cuis = duree_lisible(recette.get("cookTime"))
    total = duree_lisible(recette.get("totalTime"))
    nb = portions(recette)
    tags = etiquettes(recette)
    qui = auteur(recette)
    hote = urlparse(url).netloc.removeprefix("www.") if url else ""

    fm = ["---", f"title: {yaml_chaine(titre)}"]
    if tags:
        fm.append("tags:")
        fm += [f"  - {yaml_chaine(t)}" for t in tags]
    for cle, val in (("portions", nb), ("preparation", prep), ("cuisson", cuis), ("total", total),
                     ("image", image)):
        if val:
            fm.append(f"{cle}: {yaml_chaine(val)}")
    if url:
        fm.append(f"source: {yaml_chaine(url)}")
    if qui:
        fm.append(f"auteur: {yaml_chaine(qui)}")
    fm.append(f"date_ajout: {date.today().isoformat()}")
    fm.append("---")

    fiche = []
    if nb:
        fiche.append(f"**Portions** : {nb}")
    if prep:
        fiche.append(f"**Préparation** : {prep}")
    if cuis:
        fiche.append(f"**Cuisson** : {cuis}")
    if total and not (prep or cuis):
        fiche.append(f"**Temps total** : {total}")

    corps = ["", f"# {titre}", ""]
    if image:
        alt = titre.replace("[", "(").replace("]", ")")
        corps += [f"![{alt}]({image}){{ .photo-recette loading=lazy }}", ""]
    if fiche:
        corps += [" · ".join(fiche), "{ .fiche-recette }", ""]
    desc = nettoyer(recette.get("description"))
    if desc:
        corps += [desc, ""]

    corps += ["## Ingrédients", "", '<div class="ingredients" markdown>', ""]
    ingr = [nettoyer(i) for i in en_liste(recette.get("recipeIngredient") or recette.get("ingredients"))]
    corps += [f"- {i}" for i in ingr if i] or ["- (à compléter)"]
    corps += ["", "</div>", ""]

    corps += ["## Préparation", ""]
    secs = etapes(recette.get("recipeInstructions"))
    # Certains sites (ex. Ricardo) nomment l'unique section comme la recette : titre inutile.
    secs = [(None if nom and nom.lower() == titre.lower() else nom, l) for nom, l in secs]
    if not secs:
        corps += ["1. (à compléter)", ""]
    for nom, liste in secs:
        if nom:
            corps += [f"### {nom}", ""]
        corps += [f"{n}. {e}" for n, e in enumerate(liste, 1)]
        corps.append("")

    corps += ["## Notes", "", "- Importée automatiquement ; à relire.", ""]
    if url or qui:
        src = f"[{hote}]({url})" if url else ""
        corps += ["## Source", "", " — ".join(x for x in (src, qui) if x), ""]
    return "\n".join(fm + corps)


EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


def telecharger_image(url_image: str, dossier: Path, nom: str) -> Path:
    """Télécharge l'image dans dossier/images/nom.ext et renvoie le chemin."""
    rep = requests.get(url_image, headers=ENTETES, timeout=30)
    rep.raise_for_status()
    type_ = rep.headers.get("Content-Type", "").split(";")[0].strip()
    ext = EXTENSIONS.get(type_) or Path(urlparse(url_image).path).suffix.lower() or ".jpg"
    if ext not in EXTENSIONS.values():
        raise ValueError(f"type d'image non pris en charge : {type_ or ext}")
    cible = dossier / "images" / f"{nom}{ext}"
    cible.parent.mkdir(exist_ok=True)
    cible.write_bytes(rep.content)
    return cible


# --------------------------------------------------------------------------- main
def main(argv=None) -> int:
    categories = sorted(p.name for p in DOSSIER_RECETTES.iterdir() if p.is_dir())
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url", nargs="?", help="adresse de la page de recette")
    ap.add_argument("--html", type=Path, help="lire une page HTML enregistrée plutôt qu'une URL")
    ap.add_argument("--categorie", "-c", choices=categories, default="plats")
    ap.add_argument("--nom", help="nom de fichier (sans .md) ; par défaut, tiré du titre")
    ap.add_argument("--stdout", action="store_true", help="afficher au lieu d'écrire le fichier")
    ap.add_argument("--force", action="store_true", help="écraser un fichier existant")
    ap.add_argument("--image", type=Path, help="utiliser cette photo (fichier local) plutôt que celle du site")
    ap.add_argument("--sans-image", action="store_true", help="ne pas récupérer de photo")
    args = ap.parse_args(argv)

    if not args.url and not args.html:
        ap.error("donnez une URL ou --html FICHIER")

    if args.html:
        page = args.html.read_text(encoding="utf-8", errors="replace")
    else:
        try:
            rep = requests.get(args.url, headers=ENTETES, timeout=30)
            rep.raise_for_status()
        except requests.RequestException as err:
            print(f"Erreur de téléchargement : {err}\n"
                  "Astuce : enregistrez la page dans le navigateur et utilisez --html.",
                  file=sys.stderr)
            return 1
        page = rep.text

    try:
        recette = extraire_recette(page)
    except ValueError as err:
        print(f"Erreur : {err}", file=sys.stderr)
        return 1

    nom = args.nom or slugifier(nettoyer(recette.get("name")))
    dossier = DOSSIER_RECETTES / args.categorie
    cible = dossier / f"{nom}.md"
    if cible.exists() and not args.force and not args.stdout:
        print(f"Erreur : {cible.relative_to(RACINE)} existe déjà (utilisez --force).", file=sys.stderr)
        return 1

    image = None
    if args.image:
        dest = dossier / "images" / f"{nom}{args.image.suffix.lower()}"
        if not args.stdout:
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(args.image, dest)
        image = f"images/{dest.name}"
    elif not args.sans_image and not args.stdout and (url_image := premiere_image(recette)):
        try:
            image = f"images/{telecharger_image(url_image, dossier, nom).name}"
        except (requests.RequestException, ValueError) as err:
            print(f"Avertissement : photo non récupérée ({err}).", file=sys.stderr)

    md = vers_markdown(recette, args.url, image)
    if args.stdout:
        print(md)
        return 0
    cible.write_text(md, encoding="utf-8")
    print(f"Recette écrite dans {cible.relative_to(RACINE)}" + (f" (photo : {image})" if image else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
