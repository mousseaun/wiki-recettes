"""Hook MkDocs : ajoute ?v=<empreinte> aux CSS et JS du site, pour que les navigateurs
chargent la nouvelle version après chaque modification (GitHub Pages met ces fichiers
en cache 10 minutes)."""
import hashlib
import os


def on_config(config):
    docs = config["docs_dir"]
    for cle in ("extra_css", "extra_javascript"):
        nouvelles = []
        for entree in config[cle]:
            chemin = str(entree)
            fichier = os.path.join(docs, chemin.split("?")[0])
            if os.path.exists(fichier):
                with open(fichier, "rb") as fh:
                    v = hashlib.sha1(fh.read()).hexdigest()[:8]
                chemin = f"{chemin.split('?')[0]}?v={v}"
            if hasattr(entree, "path"):
                entree.path = chemin
                nouvelles.append(entree)
            else:
                nouvelles.append(chemin)
        config[cle] = nouvelles
    return config
