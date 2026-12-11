
import pytest
from decimal import Decimal

from app.caisse.transactions import calculer_repartition


def test_benefice():
    resultat = calculer_repartition("1000", "200")

    assert resultat["statut"] == "BENEFICE"
    assert resultat["solde_a_ventiler"] == Decimal("800")

    assert resultat["allocations"]["Personnel"] == Decimal("160.00")
    assert resultat["allocations"]["Carburant et Lubrifiant"] == Decimal("216.00")


def test_equilibre():
    resultat = calculer_repartition("1000", "1000")

    assert resultat["statut"] == "EQUILIBRE"
    assert resultat["solde_a_ventiler"] == Decimal("0")
    assert resultat["allocations"] == {}


def test_perte():
    resultat = calculer_repartition("80000", "120000")

    assert resultat["statut"] == "PERTE"
    assert resultat["solde_a_ventiler"] == Decimal("-40000")
    assert resultat["allocations"] == {}


@pytest.mark.parametrize("entree, sortie", [
    ("-100", "200"),
    ("100", "-200"),
    ("-100", "-200"),
])
def test_montants_negatifs(entree, sortie):
    with pytest.raises(ValueError):
        calculer_repartition(entree, sortie)


def test_total_allocations():
    resultat = calculer_repartition("1000", "200")

    total = sum(
        resultat["allocations"].values(),
        Decimal("0")
    )

    assert total == resultat["solde_a_ventiler"]


def test_huit_categories():
    resultat = calculer_repartition("1000", "200")

    assert len(resultat["allocations"]) == 8
