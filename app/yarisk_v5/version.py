"""Version de YaRisk et contrôle des fichiers déployés.

MANIFEST.json contient l'empreinte (SHA-256) de chaque fichier de la livraison.
check() recalcule les empreintes sur place : un fichier différent ou absent
signifie qu'il n'a pas été mis à jour (ou qu'il a été modifié à la main).
"""
import hashlib, json, sys
from pathlib import Path

VERSION = "2026-12-11 · v5 exercice par exercice, signes, CRF groupe"
ROOT = Path(__file__).resolve().parent
EXCLUDE_SUFFIX = (".ipynb",)          # le notebook change dès qu'on l'exécute


TEXT_SUFFIX = (".py", ".js", ".html", ".md", ".json", ".toml", ".txt", ".sh", ".css")


def _bytes(p):
    """Contenu normalisé : les fins de ligne Windows (CRLF) et le BOM sont ignorés,
    car une copie via Windows / navigateur les modifie sans changer le code."""
    b = p.read_bytes()
    if p.suffix.lower() in TEXT_SUFFIX:
        b = b.lstrip(b"\xef\xbb\xbf").replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        # copier-coller : espaces en fin de ligne et dernière ligne vide ignorés
        b = b"\n".join(l.rstrip() for l in b.split(b"\n")).rstrip() + b"\n"
    return b


def _sha(p):
    return hashlib.sha256(_bytes(p)).hexdigest()[:16]


def files(root=ROOT):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and "__pycache__" not in rel and not rel.endswith(".pyc") \
                and rel != "MANIFEST.json" and not rel.startswith(".streamlit/") and not rel.endswith(EXCLUDE_SUFFIX):
            yield rel, p


def build(root=ROOT):
    m = {"version": VERSION, "fichiers": {rel: _sha(p) for rel, p in files(root)},
         "tailles": {rel: len(_bytes(p)) for rel, p in files(root)}}
    (root / "MANIFEST.json").write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
    return m


def check(root=ROOT):
    """→ dict(version, ok, a_jour, differents, manquants). Ne lève jamais d'erreur."""
    try:
        m = json.loads((root / "MANIFEST.json").read_text(encoding="utf-8"))
    except Exception:
        return {"version": VERSION, "ok": False, "a_jour": [], "differents": [], "manquants": ["MANIFEST.json"]}
    a_jour, diff, manq = [], [], []
    tailles = m.get("tailles", {})
    for rel, h in m.get("fichiers", {}).items():
        p = root / rel
        if not p.exists():
            manq.append(rel)
        elif _sha(p) != h:
            t = tailles.get(rel)
            diff.append(rel if t is None else f"{rel}  (taille {len(_bytes(p))} au lieu de {t})")
        else:
            a_jour.append(rel)
    if m.get("version") != VERSION and "version.py" not in diff:
        diff.append("version.py / MANIFEST.json (versions différentes)")
    return {"version": m.get("version", "?"), "ok": not diff and not manq, "a_jour": a_jour, "differents": diff, "manquants": manq}


if __name__ == "__main__":
    if sys.argv[1:] == ["--build"]:
        print("MANIFEST.json écrit :", len(build()["fichiers"]), "fichiers"); sys.exit(0)
    r = check()
    print(f"Dossier contrôlé : {ROOT}")
    print(f"YaRisk version attendue : {r['version']}")
    print(f"  ✓ à jour   : {len(r['a_jour'])} fichier(s)")
    for f in r["differents"]:
        print(f"  ✗ PAS À JOUR : {f}")
    for f in r["manquants"]:
        print(f"  ✗ MANQUANT   : {f}")
    print("TOUT EST À JOUR" if r["ok"] else "→ recopier les fichiers ci-dessus depuis le zip")
    sys.exit(0 if r["ok"] else 1)
