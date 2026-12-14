"""
MALEKESA AGENT
Module: Transactions et répartition financière
Gestion financière du Moulin à Riz - Malekesa, Congo
Option B: Répartition par Période Financière
"""

from decimal import Decimal, ROUND_HALF_UP

# ==================================================
# 1. CONFIGURATION DES HUIT ALLOCATIONS
# ==================================================

ALLOCATIONS = {
    "Personnel": Decimal("20"),
    "Carburant et Lubrifiant": Decimal("27"),
    "Entretien et Réparation": Decimal("5"),
    "Pièces de Rechange": Decimal("8"),
    "Gestion et Administration": Decimal("10"),
    "Contributions et Taxes": Decimal("5"),
    "Amortissement": Decimal("15"),
    "Rétribution du Capital": Decimal("10"),
}

TOTAL_POURCENTAGE = sum(
    ALLOCATIONS.values(),
    Decimal("0")
)

CENTIME = Decimal("0.01")

# ==================================================
# 2. VALIDATION DES ALLOCATIONS
# ==================================================

def validate_allocation_percentages(allocations):
    """
    Vérifie que les huit allocations totalisent exactement 100%.
    """

    if len(allocations) != 8:
        raise ValueError(
            "Erreur : exactement huit catégories "
            "d'allocation sont requises."
        )

    total_pourcentage = sum(
        allocations.values(),
        Decimal("0")
    )

    if total_pourcentage != Decimal("100"):
        raise ValueError(
            f"Erreur : les allocations ne totalisent pas 100 %. "
            f"Total actuel : {total_pourcentage} %."
        )

    return True

# ==================================================
# 3. CALCUL FINANCIER - OPTION B: PAR PÉRIODE
# ==================================================

def calculer_repartition(entree, sortie, financial_period_id=None):
    """
    Calcule la répartition pour une PÉRIODE entière.
    
    entree: total des entrées de la période
    sortie: total des sorties de la période
    financial_period_id: id de la période dans financial_periods
                         -> correspond à period_id en SQL
    """

    # Validation préalable de la configuration financière
    validate_allocation_percentages(ALLOCATIONS)

    if financial_period_id is None:
        raise ValueError(
            "Erreur : financial_period_id est requis. "
            "La répartition se fait par période, pas par transaction."
        )

    entree = Decimal(str(entree))
    sortie = Decimal(str(sortie))

    if not entree.is_finite() or not sortie.is_finite():
        raise ValueError(
            "Les montants doivent être des nombres finis."
        )

    if entree < 0 or sortie < 0:
        raise ValueError(
            "Les montants doivent être positifs ou nuls."
        )

    solde = entree - sortie

    resultat = {
        "financial_period_id": financial_period_id,
        "entree": entree,
        "sortie": sortie,
        "solde_a_ventiler": solde,
        "statut": None,
        "allocations": {},
    }

    # CAS 1 : PERTE
    if solde < 0:
        resultat["statut"] = "PERTE"
        return resultat

    # CAS 2 : ÉQUILIBRE
    if solde == 0:
        resultat["statut"] = "EQUILIBRE"
        return resultat

    # CAS 3 : BÉNÉFICE
    resultat["statut"] = "BENEFICE"

    noms = list(ALLOCATIONS.keys())

    montant_attribue = Decimal("0")

    for nom in noms[:-1]:
        pourcentage = ALLOCATIONS[nom]

        montant = (
            solde * pourcentage / Decimal("100")
        ).quantize(
            CENTIME,
            rounding=ROUND_HALF_UP
        )

        resultat["allocations"][nom] = montant
        montant_attribue += montant

    # Le dernier montant absorbe les écarts d'arrondi.
    # Cela garantit que le total réparti égale le solde.
    dernier_nom = noms[-1]

    resultat["allocations"][dernier_nom] = (
        solde - montant_attribue
    )

    return resultat

# ==================================================
# 4. AFFICHAGE DU RAPPORT FINANCIER
# ==================================================

def afficher_repartition(resultat):

    print("\n======================================")
    print("       MALEKESA AGENT")
    print("       RAPPORT FINANCIER")
    print("======================================")

    print(f"Période ID : {resultat['financial_period_id']}")
    print(f"Entrée : {resultat['entree']:,.2f}")
    print(f"Sortie : {resultat['sortie']:,.2f}")

    print("--------------------------------------")

    print(
        f"Solde à Ventiler : "
        f"{resultat['solde_a_ventiler']:,.2f}"
    )

    print(f"Statut : {resultat['statut']}")

    print("--------------------------------------")

    if resultat["statut"] == "PERTE":

        print("ALERTE : PERTE FINANCIÈRE !")
        print("Aucune répartition positive effectuée.")

    elif resultat["statut"] == "EQUILIBRE":

        print("Aucune somme disponible à répartir.")

    else:

        print("\nDÉTAIL DES HUIT ALLOCATIONS :\n")

        for nom, montant in resultat["allocations"].items():

            print(f"{nom}: {montant:,.2f}")

        print("--------------------------------------")

        total_reparti = sum(
            resultat["allocations"].values(),
            Decimal("0")
        )

        print(
            "TOTAL RÉPARTI : "
            f"{total_reparti:,.2f}"
        )

    print("======================================")

# ==================================================
# 5. MODULE READY
# ==================================================