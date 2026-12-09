"""Normalisation des signes lus sur les liasses.

Certaines liasses impriment les montants du DÉBIT avec un signe moins (« -1 234 » ou « (1 234) »), d'autres en valeur
absolue. YaRisk adopte une seule convention : dans le TCR, les colonnes DÉBIT et CRÉDIT portent des valeurs positives,
et c'est la colonne qui donne le sens (solde = crédit − débit).

Règles appliquées à chaque montant négatif (les montants positifs ne sont jamais touchés) :
TCR
  - ligne à sens unique (charges → DÉBIT, produits, CA et production → CRÉDIT, consommations → DÉBIT) : le « - » n'est
    qu'une convention d'écriture → valeur absolue dans la colonne de son sens (« -X » d'une charge = X au débit) ;
  - ligne à double sens (variation des stocks, impôts différés : sens naturel DÉBIT ; production stockée, VA, EBE,
    résultats : sens naturel CRÉDIT) : un montant négatif est un vrai solde négatif → valeur absolue dans la colonne
    opposée (résultat « -X » = perte X au débit ; variation des stocks « -X » = X au crédit) ;
  - si la colonne d'arrivée contient déjà un montant, rien n'est déplacé : le cas est signalé (à vérifier).
ACTIF
  - amortissements / provisions négatifs → valeur absolue ; brut négatif → valeur absolue (sauf écart d'acquisition,
    qui peut être négatif). Le net n'est pas modifié.
PASSIF
  - capital non appelé négatif → valeur absolue (il est déjà soustrait par la formule des capitaux propres).
  - tous les autres postes gardent leur signe (résultat, report à nouveau… peuvent être négatifs).
Chaque changement est journalisé dans doc["normalisation_signes"] : traçable, et l'opération est idempotente.
"""
import copy

import bilan_view as bv

# Sens « naturel » de chaque ligne du TCR.
#  - lignes à sens unique (charges, produits, CA, production, consommations) : un « - » imprimé n'est qu'une convention
#    d'écriture → valeur absolue dans la colonne de son sens ;
#  - lignes à double sens (variation des stocks, production stockée, impôts différés, VA, EBE, résultats) : un montant
#    négatif est un vrai solde négatif → valeur absolue dans la colonne opposée à son sens naturel.
ONE_WAY_TCR = dict(bv.TCR_SIDE_RULES, chiffre_affaires_net="CREDIT", production_exercice="CREDIT", consommations_exercice="DEBIT")
TWO_WAY_TCR = {"variation_stocks": "DEBIT", "impots_differes_resultats": "DEBIT", "production_stockee_destockee": "CREDIT"}
TWO_WAY_TCR.update({k: "CREDIT" for k in bv.TCR_FORMULAS if k not in ONE_WAY_TCR})
ACTIF_ABS_COLS = ("amortissements_provisions_pertes", "montant_brut")
PASSIF_ABS_ROWS = {"capital_non_appele"}


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return bv.parse_amount(v)
    except Exception:
        return None


def _tcr_row(rid, vals, page, log):
    for per in ("n", "n1"):
        dk, ck = f"{per}_debit", f"{per}_credit"
        for col in (dk, ck):
            v = _num(vals.get(col))
            if v is None or v >= 0:
                continue
            if rid in ONE_WAY_TCR:
                target, why = (dk if ONE_WAY_TCR[rid] == "DEBIT" else ck), "signe moins retiré : ligne à sens unique, le sens est donné par la colonne"
            elif rid in TWO_WAY_TCR:
                target, why = (ck if TWO_WAY_TCR[rid] == "DEBIT" else dk), "solde négatif porté en valeur absolue dans la colonne opposée"
            else:
                log.append({"table": "TCR", "rubrique": rid, "colonne": col, "avant": v, "apres": v, "page": page,
                            "regle": "À VÉRIFIER : rubrique sans sens connu — non modifié"})
                continue
            if target == col:
                vals[col] = abs(v)
            elif _num(vals.get(target)) in (None, 0.0):
                vals.pop(col, None)
                vals[target] = abs(v)
            else:
                log.append({"table": "TCR", "rubrique": rid, "colonne": col, "avant": v, "apres": v, "page": page,
                            "regle": "À VÉRIFIER : montant négatif et colonne d'arrivée déjà remplie — non modifié"})
                continue
            log.append({"table": "TCR", "rubrique": rid, "colonne": col if target == col else f"{col} → {target}",
                        "avant": v, "apres": abs(v), "page": page, "regle": why})


def normalize_doc(doc):
    """Renvoie (document normalisé, journal des changements de cette passe). Le document d'entrée n'est pas modifié."""
    out = copy.deepcopy(doc)
    log = []
    for p in out.get("pages") or []:
        if not isinstance(p, dict) or not isinstance(p.get("donnees"), dict):
            continue
        page = p.get("numero_page_scannee")
        for table, rows in p["donnees"].items():
            if not isinstance(rows, dict):
                continue
            for rid, vals in rows.items():
                if not isinstance(vals, dict):
                    continue
                if table == "TCR":
                    _tcr_row(rid, vals, page, log)
                elif table == "ACTIF":
                    for col in ACTIF_ABS_COLS:
                        v = _num(vals.get(col))
                        if v is not None and v < 0 and not (col == "montant_brut" and rid == "ecarts_acquisition_goodwill"):
                            vals[col] = abs(v)
                            log.append({"table": "ACTIF", "rubrique": rid, "colonne": col, "avant": v, "apres": abs(v), "page": page,
                                        "regle": "valeur absolue (amortissements / brut toujours positifs)"})
                elif table == "PASSIF" and rid in PASSIF_ABS_ROWS:
                    for col in ("n", "n1"):
                        v = _num(vals.get(col))
                        if v is not None and v < 0:
                            vals[col] = abs(v)
                            log.append({"table": "PASSIF", "rubrique": rid, "colonne": col, "avant": v, "apres": abs(v), "page": page,
                                        "regle": "valeur absolue (soustrait par la formule des capitaux propres)"})
    if log:
        seen = {(x.get("table"), x.get("rubrique"), x.get("colonne"), x.get("avant"), x.get("regle")) for x in out.get("normalisation_signes") or []}
        new = [x for x in log if (x["table"], x["rubrique"], x["colonne"], x["avant"], x["regle"]) not in seen]
        if new:
            out.setdefault("normalisation_signes", []).extend(new)
        log = new
    return out, log


def changed(log):
    """Vrai si la passe a réellement modifié des montants (et pas seulement signalé des cas à vérifier)."""
    return any(x["avant"] != x["apres"] for x in log)
