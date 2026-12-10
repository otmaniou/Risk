"""Portefeuille des dossiers : un client = un identifiant national ; inventaire de ses exercices et de leur statut.

Statut d'un exercice (le meilleur, tous dossiers du client confondus) :
  Validé (par l'analyste Risques) > En revue (liasse lue, non validée) > Lecture en cours > Erreur de lecture
Source : « Liasse N » (exercice lu dans sa propre liasse : Actif, Passif et TCR complets) ou « Colonne N-1 »
(exercice connu seulement par la colonne N-1 de la liasse suivante : partiel, l'Actif n'a que le net).
"""
import json
from datetime import date
from pathlib import Path

import bilan_view as bv
import masse

RANK = {"Validé": 4, "En revue": 3, "Lecture en cours": 2, "Erreur de lecture": 1}
ICON = {"Validé": "✅", "En revue": "🟡", "Lecture en cours": "⏳", "Erreur de lecture": "❌", "Manquant": "⬜", "Partiel": "◐"}


def _read(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def signature(root):
    """Empreinte légère du répertoire des dossiers (sert de clé de cache)."""
    out = []
    for f in Path(root).glob("*/*/dossier.json"):
        if f.parent.parent.name == "_LOTS":
            continue
        try:
            out.append((str(f.parent), f.stat().st_mtime_ns,
                        max([p.stat().st_mtime_ns for p in (f.parent / "travail").glob("*.json")] or [0]),
                        (f.parent / "statut.json").stat().st_mtime_ns if (f.parent / "statut.json").exists() else 0))
        except OSError:
            pass
    return tuple(sorted(out))


def _dossier_years(ddir, d):
    """{annee: {source, nature, fichier}} pour un dossier."""
    years = {}
    tdir = ddir / ("travail" if (ddir / "travail").exists() else "extractions")
    for f in sorted(tdir.glob("*.json")) if tdir.exists() else []:
        doc = _read(f)
        if not isinstance(doc, dict) or not bv.is_v29d(doc):
            continue
        y = bv.doc_year(doc)
        if not y:
            continue
        nat = masse.nature_of(doc)
        lab = bv.doc_label(doc, f.stem)
        years[y] = {"source": "Liasse N", "nature": nat, "fichier": lab}
        has_n1 = any(isinstance(v, dict) and any(v.get(c) not in (None, 0) for c in ("net_n1", "n1", "n1_debit", "n1_credit"))
                     for p in doc.get("pages") or [] if isinstance(p, dict)
                     for t in (p.get("donnees") or {}).values() if isinstance(t, dict) for v in t.values())
        if has_n1 and (y - 1) not in years:
            years[y - 1] = {"source": "Colonne N-1", "nature": nat, "fichier": lab}
    return years


def inventory(root):
    clients = {}
    for f in Path(root).glob("*/*/dossier.json"):
        if f.parent.parent.name == "_LOTS":
            continue
        d = _read(f, {}) or {}
        if not d:
            continue
        ddir = f.parent
        cl = d.get("client") or {}
        nif = str(cl.get("identifiant_national") or ddir.parent.name).strip()
        st_ = _read(ddir / "statut.json", {}) or {}
        val = d.get("validation") or {}
        if val.get("statut") == "valide":
            status = "Validé"
        elif st_.get("etat") in ("EN_ATTENTE", "EN_COURS"):
            status = "Lecture en cours"
        elif st_.get("etat") == "ERREUR" and not (ddir / "extractions").exists():
            status = "Erreur de lecture"
        else:
            status = "En revue"
        years = _dossier_years(ddir, d)
        doss = {"dir": str(ddir), "created_at": d.get("created_at", ""), "statut": status, "validation": val,
                "years": years, "client": cl, "nb_pdf": len(d.get("documents") or [])}
        c = clients.setdefault(nif, {"nif": nif, "client": cl, "dossiers": [], "last": ""})
        c["dossiers"].append(doss)
        if doss["created_at"] >= c["last"]:
            c["last"], c["client"] = doss["created_at"], cl
    for c in clients.values():
        c["dossiers"].sort(key=lambda x: x["created_at"], reverse=True)
        ex = {}
        for dz in c["dossiers"]:
            for y, info in dz["years"].items():
                cand = {"annee": y, "statut": dz["statut"],
                        "source": info["source"], "nature": info["nature"], "fichier": info["fichier"], "dossier": dz["dir"],
                        "date_dossier": dz["created_at"][:10], "valide_par": dz["validation"].get("par") if dz["statut"] == "Validé" else None,
                        "valide_le": str(dz["validation"].get("date") or "")[:10] if dz["statut"] == "Validé" else None}
                cur = ex.get(y)
                key = (RANK.get(cand["statut"], 0), cand["source"] == "Liasse N", cand["date_dossier"])
                if not cur or key > (RANK.get(cur["statut"], 0), cur["source"] == "Liasse N", cur["date_dossier"]):
                    ex[y] = cand
        c["exercices"] = dict(sorted(ex.items(), reverse=True))
        c["manquants"] = missing_years(c["exercices"])
        c["lecture_en_cours"] = any(dz["statut"] == "Lecture en cours" for dz in c["dossiers"])
    return sorted(clients.values(), key=lambda c: c["last"], reverse=True)


def expected_years(today=None, n=3):
    """Les n derniers exercices clos attendus. La liasse N est en général disponible à partir de mai N+1."""
    today = today or date.today()
    last = today.year - 1 if today.month >= 5 else today.year - 2
    return [last - i for i in range(n)]


def missing_years(exercices, today=None):
    out = []
    for y in expected_years(today):
        e = exercices.get(y)
        if not e:
            out.append((y, "Manquant"))
        elif e["source"] == "Colonne N-1":
            out.append((y, "Partiel"))
    return out


def find(clients, nif):
    nif = str(nif or "").strip()
    return next((c for c in clients if c["nif"] == nif), None) if nif else None
