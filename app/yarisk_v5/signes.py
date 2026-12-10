"""Signes des montants lus sur les liasses (règle validée avec les analystes Risques, décembre 2026).

Lecture : « -1 234 », « −1 234 », « (1 234) » et « 1 234- » sont lus comme le nombre négatif -1 234 (bilan_view.parse_amount).
Affichage : YaRisk affiche toujours un négatif avec le signe « - » (jamais de parenthèses).

Calcul : les formules ne changent pas. Un montant négatif garde son signe et entre tel quel dans les formules, SAUF s'il
se trouve dans un poste qui ne peut être que positif :
TCR (solde = crédit − débit)
  - ligne à sens unique (charges au DÉBIT ; produits, CA, production au CRÉDIT ; consommations au DÉBIT) : le « - » est une
    convention d'écriture de la liasse → valeur absolue dans la colonne de son sens (« -X » d'une charge = X au débit) ;
  - ligne à double sens (variation des stocks, production stockée, impôts différés, VA, EBE, résultats) : le négatif est un
    vrai solde → il reste négatif, dans la colonne où il est imprimé (perte « -X » au crédit = -X au crédit) ;
    s'il est imprimé dans la colonne opposée à son sens naturel, il n'est pas modifié et il est signalé « à vérifier ».
ACTIF
  - brut et amortissements / provisions : toujours positifs → valeur absolue (sauf écart d'acquisition, qui peut être négatif) ;
  - net négatif d'un poste autre que l'écart d'acquisition : signe suspect → valeur absolue, à confirmer par l'analyste.
PASSIF
  - capital non appelé : valeur absolue (il est soustrait par la formule des capitaux propres) ;
  - dettes, provisions, capital émis (postes toujours positifs) : signe suspect → valeur absolue, à confirmer ;
  - résultat, report à nouveau, primes et réserves, écarts de réévaluation / d'équivalence : le signe est conservé.

Les cellules corrigées par l'analyste ne sont jamais retouchées (paramètre `skip`) : sa saisie fait foi.
Chaque changement est journalisé dans doc["normalisation_signes"] avec un statut :
  « convention » (signe d'écriture retiré), « a_confirmer » (signe suspect corrigé), « a_verifier » (non modifié, à regarder).
L'opération est idempotente ; l'extraction d'origine n'est jamais modifiée (on travaille sur une copie).
"""
import copy

import bilan_view as bv

ONE_WAY_TCR = dict(bv.TCR_SIDE_RULES, chiffre_affaires_net="CREDIT", production_exercice="CREDIT", consommations_exercice="DEBIT")
TWO_WAY_TCR = {"variation_stocks": "DEBIT", "impots_differes_resultats": "DEBIT", "production_stockee_destockee": "CREDIT"}
TWO_WAY_TCR.update({k: "CREDIT" for k in bv.TCR_FORMULAS if k not in ONE_WAY_TCR})
ACTIF_ABS_COLS = ("amortissements_provisions_pertes", "montant_brut")
ACTIF_NET_COLS = ("net_n", "net_n1")
ACTIF_SIGNED_ROWS = {"ecarts_acquisition_goodwill"}
PASSIF_ABS_ROWS = {"capital_non_appele"}
PASSIF_POSITIVE_ROWS = {"capital_emis", "emprunts_dettes_financieres", "impots_differes_provisionnes", "autres_dettes_non_courantes",
                        "provisions_produits_avance", "fournisseurs_rattaches", "impots_passif", "autres_dettes", "tresorerie_passif"}

CONVENTION, A_CONFIRMER, A_VERIFIER = "convention", "a_confirmer", "a_verifier"
STATUT_LABELS = {CONVENTION: "Signe d'écriture retiré", A_CONFIRMER: "Signe suspect corrigé — à confirmer",
                 A_VERIFIER: "À vérifier — non modifié"}


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return bv.parse_amount(v)
    except Exception:
        return None


def _entry(table, rid, col, before, after, page, regle, statut):
    return {"table": table, "rubrique": rid, "colonne": col, "avant": before, "apres": after, "page": page,
            "regle": regle, "statut": statut}


def _tcr_row(rid, vals, page, log, skip):
    for per in ("n", "n1"):
        dk, ck = f"{per}_debit", f"{per}_credit"
        for col in (dk, ck):
            if ("TCR", rid, col) in skip:
                continue
            v = _num(vals.get(col))
            if v is None or v >= 0:
                continue
            if rid in ONE_WAY_TCR:
                target = dk if ONE_WAY_TCR[rid] == "DEBIT" else ck
                if target == col:
                    vals[col] = abs(v)
                elif _num(vals.get(target)) in (None, 0.0) and ("TCR", rid, target) not in skip:
                    vals.pop(col, None)
                    vals[target] = abs(v)
                else:
                    log.append(_entry("TCR", rid, col, v, v, page, "montant négatif et colonne de son sens déjà remplie : non modifié",
                                      A_VERIFIER))
                    continue
                log.append(_entry("TCR", rid, col if target == col else f"{col} → {target}", v, abs(v), page,
                                  "ligne à sens unique : le « - » est une convention d'écriture, le sens est donné par la colonne", CONVENTION))
            elif rid in TWO_WAY_TCR:
                natural = dk if TWO_WAY_TCR[rid] == "DEBIT" else ck
                if col != natural and rid in bv.TCR_FORMULAS:
                    continue      # solde calculé imprimé en négatif dans l'autre colonne : le contrôle de calcul le signale
                if col != natural:
                    log.append(_entry("TCR", rid, col, v, v, page, "solde négatif imprimé dans la colonne opposée à son sens : non modifié",
                                      A_VERIFIER))
                # imprimé dans sa colonne naturelle : vrai solde négatif, gardé tel quel (aucune écriture au journal)
            else:
                log.append(_entry("TCR", rid, col, v, v, page, "rubrique sans sens connu : non modifié", A_VERIFIER))


def normalize_doc(doc, skip=None):
    """Renvoie (document normalisé, journal des changements de cette passe). Le document d'entrée n'est pas modifié.
    skip : ensemble de (table, rubrique, colonne JSON) corrigés par l'analyste, jamais retouchés."""
    skip = set(skip or ())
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
                    _tcr_row(rid, vals, page, log, skip)
                elif table == "ACTIF":
                    for col in ACTIF_ABS_COLS + ACTIF_NET_COLS:
                        if (table, rid, col) in skip or rid in ACTIF_SIGNED_ROWS:
                            continue
                        v = _num(vals.get(col))
                        if v is None or v >= 0:
                            continue
                        vals[col] = abs(v)
                        if col in ACTIF_ABS_COLS:
                            log.append(_entry("ACTIF", rid, col, v, abs(v), page,
                                              "brut et amortissements toujours positifs : « - » d'écriture retiré", CONVENTION))
                        else:
                            log.append(_entry("ACTIF", rid, col, v, abs(v), page,
                                              "net négatif sur un poste toujours positif : signe corrigé", A_CONFIRMER))
                elif table == "PASSIF" and (rid in PASSIF_ABS_ROWS or rid in PASSIF_POSITIVE_ROWS):
                    for col in ("n", "n1"):
                        if (table, rid, col) in skip:
                            continue
                        v = _num(vals.get(col))
                        if v is None or v >= 0:
                            continue
                        vals[col] = abs(v)
                        if rid in PASSIF_ABS_ROWS:
                            log.append(_entry("PASSIF", rid, col, v, abs(v), page,
                                              "capital non appelé en valeur absolue (soustrait par la formule des capitaux propres)", CONVENTION))
                        else:
                            log.append(_entry("PASSIF", rid, col, v, abs(v), page,
                                              "montant négatif sur un poste toujours positif (dette, provision, capital) : signe corrigé",
                                              A_CONFIRMER))
    if log:
        seen = {(x.get("table"), x.get("rubrique"), x.get("colonne"), x.get("avant"), x.get("regle")) for x in out.get("normalisation_signes") or []}
        new = [x for x in log if (x["table"], x["rubrique"], x["colonne"], x["avant"], x["regle"]) not in seen]
        if new:
            out.setdefault("normalisation_signes", []).extend(new)
        log = new
    return out, log


def statut(entry):
    """Statut d'une ligne du journal (les journaux antérieurs n'avaient pas de statut)."""
    if entry.get("statut"):
        return entry["statut"]
    return A_VERIFIER if entry.get("avant") == entry.get("apres") else CONVENTION


def changed(log):
    """Vrai si la passe a réellement modifié des montants (et pas seulement signalé des cas à vérifier)."""
    return any(x["avant"] != x["apres"] for x in log)


def skip_from_corrections(corrections, doc_id):
    """Cellules corrigées par l'analyste pour un document (corrections.json : champ « TABLE.rubrique.colonne »)."""
    out = set()
    for c in corrections or []:
        if c.get("document") != doc_id:
            continue
        parts = str(c.get("champ") or "").split(".")
        if len(parts) == 3:
            out.add(tuple(parts))
    return out
