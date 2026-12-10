"""YaRisk — remplissage du fichier CRF exporté de l'outil CRF du groupe BNP Paribas (feuille « Calculation Sheet »).

Parcours (demande des analystes Risques, décembre 2026) :
  1. l'analyste télécharge le CRF depuis l'outil groupe (fichier standard : 3 exercices, le plus récent à gauche,
     colonnes vides prévues pour un nouvel exercice ; les données contrepartie sont déjà renseignées) ;
  2. il le charge dans YaRisk, qui repère les 3 emplacements d'exercice (Valeur / Commentaire) et dit lesquels sont remplis ;
  3. il choisit le ou les exercices validés à intégrer ; YaRisk vérifie qu'ils tombent dans le bon emplacement ;
  4. YaRisk écrit UNIQUEMENT : les métadonnées de l'exercice (lignes Data Source … Opinion d'audit) et les postes financiers
     de base (tags W…, table TAG_RULES) ; jamais les données contrepartie, les totaux (formules du CRF), les ratios,
     le questionnaire Leveraged ni les commentaires. Les cellules sont repérées par leur TAG (colonne « Tag »), pas par leur ligne.
  5. Un exercice déjà rempli n'est remplacé qu'avec une habilitation (contrôlée par l'appli) ; tout est journalisé.

Montants : liasse en DZD (données YaRisk) -> CRF en Million DZD. TCR : solde crédit − débit (charge < 0, produit > 0).
Règles = celles relevées sur un CRF saisi par un analyste, comparé à ses liasses (fichier CRF_correspondance_liasse.xlsx).
Syntaxe des expressions :
    A:<rubrique>:brut|amort|net   Actif        P:<rubrique>   Passif        T:<rubrique>   TCR (crédit − débit)
    ...@1                         même rubrique, exercice précédent (variations du tableau de flux)
"""
import io
import re
from datetime import date, datetime

from openpyxl import load_workbook

import bilan_view as bv

SHEET = "Calculation Sheet"
MILLION = 1_000_000.0
SLOT_NAMES = ["N", "N-1", "N-2"]

_CORP = ("terrains", "batiments", "autres_immobilisations_corporelles", "immobilisations_en_concession", "immobilisations_en_cours")
_CORP_BRUT = " + ".join(f"A:{r}:brut" for r in _CORP)
_CORP_AMORT = " + ".join(f"A:{r}:amort" for r in _CORP)
_INCORP_CORP_BRUT = "A:immobilisations_incorporelles:brut + " + _CORP_BRUT
_AUTRES_DEB = "A:autres_debiteurs:net + A:autres_creances_assimiles:net"
_CP = ("P:capital_emis - P:capital_non_appele + P:primes_reserves + P:ecart_reevaluation + P:ecart_equivalence"
       " + P:resultat_net_passif + P:report_a_nouveau")
_SERVICES = ("T:achats_etudes_prestations + T:autres_consommations + T:rabais_remises_ristournes_obtenus_achats + T:sous_traitance_generale"
             " + T:locations + T:entretien_reparations + T:primes_assurances + T:personnel_exterieur + T:remuneration_intermediaires"
             " + T:publicite + T:deplacements_missions + T:autres_services + T:rabais_remises_ristournes_obtenus_services")


def _at1(expr):
    return re.sub(r"([APT]:[a-z0-9_]+(?::(?:brut|amort|net))?)", r"\1@1", expr)


# tag CRF : (expression, niveau, règle)   niveau : "OK" confirmé au chiffre sur un dossier réel ; "A VALIDER" à confirmer par les Risques
TAG_RULES = {
    # ---------------- Bilan actif
    "WAGO": ("A:ecarts_acquisition_goodwill:net", "OK", "Écart d'acquisition (net)"),
    "WAIG": ("A:immobilisations_incorporelles:net", "OK", "Immobilisations incorporelles (net)"),
    "WAPE1": (_CORP_BRUT, "OK", "Immobilisations corporelles brutes, concession et en-cours inclus"),
    "WACC1": (f"-({_CORP_AMORT})", "OK", "− amortissements des immobilisations corporelles"),
    "WAAS": ("A:autres_participations_creances:net", "OK", "Autres participations et créances rattachées (net)"),
    "WAIC": ("A:autres_titres_immobilises:net", "OK", "Autres titres immobilisés (net)"),
    "WAOI": ("A:prets_actifs_financiers_non_courants:net + A:titres_mis_en_equivalence:net", "A VALIDER",
             "Prêts et autres actifs financiers non courants (+ titres mis en équivalence, à confirmer)"),
    "WATF": ("A:impots_differes_actif:net", "OK", "Impôts différés actif"),
    "WAFS1": ("A:stocks_encours:brut", "OK", "Stocks et en-cours bruts (tout en matières premières)"),
    "WACC2": ("-A:stocks_encours:amort", "OK", "− pertes de valeur sur stocks"),
    "WATRC1": ("A:clients:brut", "OK", "Clients bruts"),
    "WATRC2": ("-A:clients:amort", "OK", "− pertes de valeur sur clients"),
    "WAIT": ("A:impots_assimiles_actif:net", "OK", "Impôts et assimilés (actif)"),
    "WACA1": (_AUTRES_DEB, "OK", "Autres débiteurs + autres créances et emplois assimilés"),
    "WACM1": ("A:placements_financiers_courants:net", "OK", "Placements et autres actifs financiers courants"),
    "WACM2": ("A:tresorerie_actif:net", "OK", "Trésorerie (actif)"),
    # ---------------- Bilan passif
    "WLCS2": ("P:capital_emis - P:capital_non_appele", "OK", "Capital émis − capital non appelé"),
    "WLGR": ("P:primes_reserves", "OK", "Primes et réserves"),
    "WLRE": ("P:report_a_nouveau", "OK", "Report à nouveau"),
    "WLNI": ("P:resultat_net_passif", "OK", "Résultat net (passif)"),
    "WLOT1": ("P:ecart_reevaluation + P:ecart_equivalence", "A VALIDER", "Écarts de réévaluation et d'équivalence"),
    "WLOT2": ("P:provisions_produits_avance", "OK", "Provisions et produits constatés d'avance"),
    "WLBD": ("P:emprunts_dettes_financieres", "OK", "Emprunts et dettes financières"),
    "WLOD": ("P:autres_dettes_non_courantes", "OK", "Autres dettes non courantes"),
    "WLDT1": ("P:impots_differes_provisionnes", "A VALIDER", "Impôts différés et provisionnés"),
    "WLSB": ("P:tresorerie_passif", "OK", "Trésorerie passif (concours bancaires courants)"),
    "WLPY": ("P:fournisseurs_rattaches", "OK", "Fournisseurs et comptes rattachés"),
    "WLAC2": ("P:autres_dettes", "OK", "Autres dettes (courantes)"),
    "WLIT": ("P:impots_passif", "OK", "Impôts (passif)"),
    # ---------------- Compte de résultat par nature (crédit − débit)
    "WDSA": ("T:chiffre_affaires_net", "OK", "Chiffre d'affaires net"),
    "WNFG": ("T:production_stockee_destockee", "OK", "Production stockée ou déstockée"),
    "WNCC": ("T:production_immobilisee", "OK", "Production immobilisée"),
    "WNRM": ("T:matieres_premieres + T:autres_approvisionnements", "OK", "Matières premières + autres approvisionnements"),
    "WNME": ("T:achats_marchandises_vendues", "OK", "Achats de marchandises vendues"),
    "WNRS3": ("T:variation_stocks", "A VALIDER", "Variation des stocks (non ventilée)"),
    "WNOU": (_SERVICES, "OK", "Tous les services extérieurs et autres consommations (locations et honoraires compris)"),
    "WNEE": ("T:subvention_exploitation + T:impots_taxes_assimiles + T:autres_produits_operationnels + T:autres_charges_operationnelles",
             "OK", "Subventions + impôts et taxes + autres produits / charges opérationnels"),
    "WNLC": ("T:charges_personnel", "OK", "Charges de personnel"),
    "WDDE": ("T:dotations_amortissements", "OK", "Dotations aux amortissements"),
    "WDIP": ("T:reprises_pertes_valeur_provisions", "A VALIDER", "Reprises sur pertes de valeur et provisions (séparées des dotations)"),
    "WDPR": ("T:provisions + T:pertes_valeur", "A VALIDER", "Dotations aux provisions et pertes de valeur"),
    "WDNR1": ("T:elements_extraordinaires_produits + T:elements_extraordinaires_charges", "A VALIDER", "Éléments extraordinaires"),
    "WDIE": ("T:charges_financieres", "OK", "Charges financières"),
    "WDOI2": ("T:produits_financiers", "OK", "Produits financiers"),
    "WDTA1": ("T:impots_exigibles_resultats", "OK", "Impôts exigibles"),
    "WDTA2": ("T:impots_differes_resultats", "OK", "Impôts différés"),
    # ---------------- Tableau de flux (variations de bilan)
    "WSIN": ("T:produits_financiers + T:charges_financieres", "A VALIDER", "Résultat financier net (pratique de l'analyste)"),
    "WSTP": ("T:impots_exigibles_resultats", "OK", "Impôts exigibles"),
    "WSCI": ("-(A:stocks_encours:brut - A:stocks_encours:brut@1)", "OK", "− variation des stocks bruts"),
    "WSCR": ("-(A:clients:brut - A:clients:brut@1)", "OK", "− variation des clients bruts"),
    "WSPY": ("P:fournisseurs_rattaches - P:fournisseurs_rattaches@1", "OK", "Variation des fournisseurs"),
    "WSWC1": (f"(P:autres_dettes - P:autres_dettes@1) + (P:impots_passif - P:impots_passif@1) - (({_AUTRES_DEB}) - ({_at1(_AUTRES_DEB)}))",
              "A VALIDER", "Variation des autres dettes et dettes d'impôts − variation des autres débiteurs (sans la créance d'impôt)"),
    "WSCX1": (f"-(({_INCORP_CORP_BRUT}) - ({_at1(_INCORP_CORP_BRUT)}))", "A VALIDER", "− variation des immobilisations brutes (hors cessions)"),
    "WSCA1": (f"(({_CP}) - ({_at1(_CP)})) - P:resultat_net_passif", "A VALIDER",
              "Variation des capitaux propres hors résultat (dividendes versés, pratique de l'analyste)"),
    "WSLD2": ("(P:emprunts_dettes_financieres + P:autres_dettes_non_courantes) - (P:emprunts_dettes_financieres@1 + P:autres_dettes_non_courantes@1)",
              "OK", "Variation des emprunts et autres dettes non courantes"),
    "WSIV": ("-((A:autres_titres_immobilises:net + A:prets_actifs_financiers_non_courants:net) - (A:autres_titres_immobilises:net@1 + A:prets_actifs_financiers_non_courants:net@1))",
             "A VALIDER", "− variation des autres titres et prêts"),
    "WSSD": ("P:tresorerie_passif - P:tresorerie_passif@1", "OK", "Variation des concours bancaires courants"),
}

# Métadonnées d'exercice (lignes 5-16 du CRF), écrites dans la colonne Valeur ET la colonne Commentaire comme dans l'export.
META_TAGS = ["DATASOURCE", "TYPE", "STARTDATE", "CLOSINGDATE", "INTERIMYEARLENGTH", "LENGTH", "OCCURENCE", "CONSOL", "ACCSTD", "AUDITMETHOD"]
META_DEFAULTS = {"DATASOURCE": "OWN", "TYPE": "YearEnd", "INTERIMYEARLENGTH": 12, "LENGTH": 12, "OCCURENCE": 0,
                 "CONSOL": "Social", "ACCSTD": "Local Gaap", "AUDITMETHOD": "Comptes non audités"}
META_CHOICES = {"CONSOL": ["Social", "Consolidé"], "ACCSTD": ["Local Gaap", "IFRS"],
                "AUDITMETHOD": ["Comptes non audités", "Comptes audités", "Comptes certifiés"]}
DURATION_TAG = "TI_FIN_BDUR"

_TOKEN = re.compile(r"([APT]):([a-z0-9_]+)(?::(brut|amort|net))?(@1)?")


# ---------------------------------------------------------------------------
# Évaluation des règles sur les données consolidées YaRisk (bilan_view.consolidate)
# ---------------------------------------------------------------------------
_TABLE = {"A": "ACTIF", "P": "PASSIF", "T": "TCR"}


def _tcr(cons, rid, year):
    """Solde crédit − débit ; pour une ligne calculée non imprimée (CA, VA…), somme de ses composantes."""
    vals = cons["data"]["TCR"].get(rid) or {}
    d, c = vals.get(f"{year}:debit"), vals.get(f"{year}:credit")
    if d is not None or c is not None:
        return (c or 0) - (d or 0)
    parts = [_tcr(cons, r, year) for r in bv.TCR_FORMULAS.get(rid, [])]
    parts = [p for p in parts if p is not None]
    return sum(parts) if parts else None


def _get(cons, kind, rid, col, year):
    data = cons["data"]
    if kind == "A":
        vals = data["ACTIF"].get(rid) or {}
        b, a, n = vals.get(f"{year}:brut"), vals.get(f"{year}:amort"), vals.get(f"{year}:net")
        if col == "net":
            return n if n is not None else (None if b is None and a is None else (b or 0) - (a or 0))
        if b is None and a is None:          # exercice connu par sa seule colonne N-1 : le net tient lieu de brut (règle V20)
            return n if col == "brut" else (0.0 if n is not None else None)
        return b if col == "brut" else a
    if kind == "P":
        return (data["PASSIF"].get(rid) or {}).get(f"{year}:v")
    return _tcr(cons, rid, year)


def has_year(cons, year):
    return int(year) in [int(y) for y in cons.get("years") or []]


def has_table(cons, kind, year):
    return str(int(year)) in ((cons.get("sources") or {}).get(_TABLE[kind]) or {})


def evaluate(expr, cons, year):
    """Valeur en Million DZD, ou None (rien à écrire) si :
    - un état utilisé par la règle manque pour l'exercice (ou pour l'exercice précédent, dans une variation) ;
    - aucun poste de la règle n'est renseigné ; - le résultat est nul (le CRF laisse la cellule vide).
    Un poste absent d'un état disponible compte pour 0 (rubrique vide de la liasse)."""
    toks = list(_TOKEN.finditer(expr))
    for m in toks:
        if not has_table(cons, m.group(1), year - 1 if m.group(4) else year):
            return None
    present = []

    def sub(m):
        kind, rid, col, prev = m.group(1), m.group(2), m.group(3) or "net", m.group(4)
        v = _get(cons, kind, rid, col, year - 1 if prev else year)
        if v is not None:
            present.append(1)
        return f"({0.0 if v is None else float(v)!r})"

    py = _TOKEN.sub(sub, expr)
    if not present:
        return None
    val = eval(py, {"__builtins__": {}}, {})       # expression construite à partir de TAG_RULES uniquement
    val = round(val / MILLION, 6)
    return None if abs(val) < 1e-9 else val


def days_between(start, end):
    return (end - start).days + 1


# ---------------------------------------------------------------------------
# Lecture du fichier CRF de l'outil groupe
# ---------------------------------------------------------------------------
def _as_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
            try:
                return datetime.strptime(v.strip()[:10], fmt).date()
            except ValueError:
                pass
    return None


def _is_formula(cell):
    return isinstance(cell.value, str) and cell.value.startswith("=")


def read_crf(data):
    """data : octets du fichier .xlsx. Renvoie la description du fichier (emplacements, tags) ou lève ValueError."""
    wb = load_workbook(io.BytesIO(data))
    if SHEET not in wb.sheetnames:
        raise ValueError(f"feuille « {SHEET} » introuvable (feuilles : {', '.join(wb.sheetnames)})")
    ws = wb[SHEET]
    tag_col = None
    for row in ws.iter_rows(min_row=1, max_row=40):
        for c in row:
            if isinstance(c.value, str) and c.value.strip().upper() == "DATASOURCE":
                tag_col = c.column
                break
        if tag_col:
            break
    if not tag_col:
        raise ValueError("tag « DATASOURCE » introuvable : ce n'est pas un export CRF standard")
    rows_by_tag = {}
    for r in range(1, ws.max_row + 1):
        t = ws.cell(r, tag_col).value
        if isinstance(t, str) and t.strip():
            rows_by_tag.setdefault(t.strip(), []).append(r)
    if "DISPLAYTYPE" not in rows_by_tag or "CLOSINGDATE" not in rows_by_tag:
        raise ValueError("lignes DISPLAYTYPE / CLOSINGDATE introuvables")
    disp = rows_by_tag["DISPLAYTYPE"][0]
    value_cols = []
    c = tag_col + 1
    while c <= ws.max_column and len(value_cols) < 3:
        v = ws.cell(disp, c).value
        if isinstance(v, str) and v.strip().lower() == "valeur":
            value_cols.append(c)
        c += 1
    if len(value_cols) < 3:                     # export sans libellés : colonnes Valeur / Commentaire alternées après le tag
        value_cols = [tag_col + 1, tag_col + 3, tag_col + 5]
    first_fin = min([rows_by_tag[t][0] for t in TAG_RULES if t in rows_by_tag] or [ws.max_row])
    fin_tags = [t for t in rows_by_tag if t in TAG_RULES]
    slots = []
    for i, vc in enumerate(value_cols):
        cd = _as_date(ws.cell(rows_by_tag["CLOSINGDATE"][0], vc).value)
        sd = _as_date(ws.cell(rows_by_tag["STARTDATE"][0], vc).value) if "STARTDATE" in rows_by_tag else None
        n_vals = 0
        for t in fin_tags:
            for r in rows_by_tag[t]:
                cell = ws.cell(r, vc)
                if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool) and not _is_formula(cell):
                    n_vals += 1
        autres = []                       # saisies de l'analyste sur des postes que YaRisk ne remplit pas (annexes, hors bilan…)
        for t, rows in rows_by_tag.items():
            if t in TAG_RULES or t in META_TAGS or t == DURATION_TAG or not t.startswith("W"):   # ratios / Leveraged : calculés par l'outil
                continue
            for r in rows:
                cell = ws.cell(r, vc)
                if r > first_fin and isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool) and not _is_formula(cell):
                    autres.append({"tag": t, "ligne": r, "valeur": cell.value})
        slots.append({"index": i, "nom": SLOT_NAMES[i], "col": vc, "col_lettre": ws.cell(1, vc).column_letter,
                      "col_commentaire": vc + 1, "cloture": cd, "debut": sd, "annee": cd.year if cd else None,
                      "nb_valeurs": n_vals, "rempli": n_vals > 0, "autres_saisies": autres})
    missing = sorted(t for t in TAG_RULES if t not in rows_by_tag)
    return {"tag_col": tag_col, "rows_by_tag": rows_by_tag, "slots": slots, "first_fin_row": first_fin,
            "tags_absents": missing, "max_row": ws.max_row}


def anchor_year(info, chosen):
    """Exercice N (emplacement de gauche) du fichier : déduit des dates déjà présentes, sinon de l'exercice le plus récent choisi."""
    anchors = {s["annee"] + s["index"] for s in info["slots"] if s["annee"]}
    if len(anchors) > 1:
        raise ValueError("dates de clôture incohérentes entre les colonnes du CRF : " +
                         ", ".join(f"{s['nom']} = {s['annee']}" for s in info["slots"] if s["annee"]))
    if anchors:
        return anchors.pop()
    return max(chosen) if chosen else None


# ---------------------------------------------------------------------------
# Plan de remplissage
# ---------------------------------------------------------------------------
def build_plan(info, cons, chosen, meta=None, closing=None):
    """chosen : exercices à intégrer. meta : {année: {tag: valeur}} (opinion d'audit…). closing : {année: (début, fin)}.
    Renvoie {"affectation": {année: emplacement}, "erreurs": [...], "remplacements": [années], "ecritures": [...]}."""
    meta, closing = meta or {}, closing or {}
    chosen = sorted({int(y) for y in chosen}, reverse=True)
    out = {"affectation": {}, "erreurs": [], "remplacements": [], "ecritures": [], "non_calcules": []}
    if not chosen:
        return out
    try:
        n_year = anchor_year(info, chosen)
    except ValueError as exc:
        out["erreurs"].append(str(exc))
        return out
    for y in chosen:
        idx = n_year - y
        if not 0 <= idx <= 2:
            out["erreurs"].append(f"{y} ne peut pas aller dans ce CRF : ses colonnes couvrent {n_year} (N), {n_year - 1} (N-1) et {n_year - 2} (N-2).")
            continue
        if not has_year(cons, y):
            out["erreurs"].append(f"{y} : exercice absent des liasses validées de ce dossier.")
            continue
        slot = info["slots"][idx]
        out["affectation"][y] = slot
        if slot["rempli"]:
            out["remplacements"].append(y)
    rbt = info["rows_by_tag"]
    for y, slot in out["affectation"].items():
        start, end = closing.get(y) or (date(y, 1, 1), date(y, 12, 31))
        vals = dict(META_DEFAULTS, STARTDATE=start, CLOSINGDATE=end)
        vals.update(meta.get(y) or {})
        for tag in META_TAGS:
            if tag in rbt:
                for col in (slot["col"], slot["col_commentaire"]):
                    out["ecritures"].append({"annee": y, "ligne": rbt[tag][0], "col": col, "tag": tag, "valeur": vals[tag],
                                             "type": "meta", "niveau": "OK", "regle": "Métadonnée de l'exercice"})
        for r in rbt.get(DURATION_TAG, []):
            if r > info["first_fin_row"]:          # durées des sections financières (pas celle de l'en-tête contrepartie)
                out["ecritures"].append({"annee": y, "ligne": r, "col": slot["col"], "tag": DURATION_TAG,
                                         "valeur": days_between(start, end), "type": "duree", "niveau": "OK", "regle": "Durée de l'exercice (jours)"})
        for tag, (expr, niveau, regle) in TAG_RULES.items():
            if tag not in rbt:
                continue
            v = evaluate(expr, cons, y)
            if v is None:
                out["non_calcules"].append({"annee": y, "tag": tag, "regle": regle})
                continue
            for r in rbt[tag]:
                out["ecritures"].append({"annee": y, "ligne": r, "col": slot["col"], "tag": tag, "valeur": v,
                                         "type": "financier", "niveau": niveau, "regle": regle})
    return out


def apply_plan(data, info, plan, replace_ok=False):
    """Écrit le plan dans une copie du fichier. Renvoie (octets du fichier rempli, rapport).
    Les cellules contenant une formule ne sont jamais écrasées. Un emplacement déjà rempli n'est vidé puis réécrit
    que si replace_ok (habilitation vérifiée par l'appli)."""
    if plan["remplacements"] and not replace_ok:
        raise PermissionError("exercice(s) déjà rempli(s) dans le CRF : " + ", ".join(map(str, plan["remplacements"])) +
                              " — remplacement réservé aux profils habilités")
    wb = load_workbook(io.BytesIO(data))
    ws = wb[SHEET]
    rep = {"ecrites": 0, "formules_preservees": [], "anciennes_valeurs": {}, "videes": 0}
    rbt = info["rows_by_tag"]
    # 1. remplacement : on vide les postes financiers de base de l'emplacement (les anciennes valeurs vont au journal)
    for y in plan["remplacements"]:
        col = plan["affectation"][y]["col"]
        for tag in TAG_RULES:
            for r in rbt.get(tag, []):
                cell = ws.cell(r, col)
                if cell.value is not None and not _is_formula(cell):
                    rep["anciennes_valeurs"][cell.coordinate] = cell.value
                    cell.value = None
                    rep["videes"] += 1
    # 2. écritures
    for w in plan["ecritures"]:
        cell = ws.cell(w["ligne"], w["col"])
        if _is_formula(cell):
            rep["formules_preservees"].append(f"{cell.coordinate} ({w['tag']})")
            continue
        if cell.value is not None and cell.coordinate not in rep["anciennes_valeurs"] and w["type"] != "meta":
            rep["anciennes_valeurs"][cell.coordinate] = cell.value
        old_fmt = cell.number_format
        v = w["valeur"]
        if isinstance(v, date) and not isinstance(v, datetime):
            v = datetime(v.year, v.month, v.day)
        cell.value = v
        if isinstance(v, datetime):
            cell.number_format = old_fmt if old_fmt and "d" in old_fmt.lower() else "dd/mm/yyyy"
        rep["ecrites"] += 1
    try:                                                   # Excel recalcule toutes les formules du CRF à l'ouverture
        wb.calculation.fullCalcOnLoad = True
    except AttributeError:
        pass
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), rep


def tag_labels(data, info):
    """Libellés (colonne de gauche du tag) pour l'aperçu."""
    wb = load_workbook(io.BytesIO(data), read_only=True)
    ws = wb[SHEET]
    lab_col = info["tag_col"] - 1
    out = {}
    for tag, rows in info["rows_by_tag"].items():
        if lab_col >= 1:
            v = ws.cell(rows[0], lab_col).value
            out[tag] = str(v).strip() if v is not None else tag
    wb.close()
    return out
