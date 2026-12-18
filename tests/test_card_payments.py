"""Payments made with the cards of Pennylane's business account ("Compte Pro").

API v2 has no card object and no card filter. A movement paid with one of
these cards carries `pro_account_expense = {employee, card_masked_number}`;
every other movement carries `null`. The movement has no VAT: it is the
matched supplier invoice's, reached through `matched_invoices`. And the
vendor filters transactions on `bank_account_id`, while each one carries a
`bank_account` reference: the mock reads one through the other.
"""

from __future__ import annotations

import json
from urllib.parse import quote

from conftest import BASE, H, tout_paginer


def _filtre(*filtres: dict) -> str:
    return quote(json.dumps(list(filtres)))


def test_only_card_payments_carry_the_card_and_its_holder(client):
    mouvements = tout_paginer(client, f"{BASE}/transactions", limite=100)
    cartes = [m for m in mouvements if m["pro_account_expense"] is not None]
    assert cartes, "the dataset must hold card payments, or a consumer reading them proves nothing"
    assert all(m["label"].startswith("CB ") and float(m["amount"]) < 0 for m in cartes)
    assert {m["pro_account_expense"]["card_masked_number"][-4:] for m in cartes} == {"4242", "1881"}
    depense = cartes[0]["pro_account_expense"]
    assert set(depense) == {"employee", "card_masked_number"}
    assert set(depense["employee"]) == {"id", "first_name", "last_name"}
    assert depense["card_masked_number"].startswith("**** ")
    # A direct debit is a plain movement.
    assert any(
        m["label"].startswith("PRLV SEPA") and m["pro_account_expense"] is None for m in mouvements
    )


def test_the_vat_of_a_card_payment_is_its_matched_supplier_invoice_s(client):
    mouvements = tout_paginer(client, f"{BASE}/transactions", limite=100)
    carte = next(m for m in mouvements if m["pro_account_expense"] is not None)
    assert "tax" not in carte and "currency_tax" not in carte
    reponse = client.get(f"{BASE}/transactions/{carte['id']}/matched_invoices", headers=H)
    assert reponse.status_code == 200, reponse.text
    (facture,) = reponse.json()["items"]
    assert "supplier" in facture and facture["currency_amount"] == carte["currency_amount"].lstrip(
        "-"
    )
    assert float(facture["currency_tax"]) > 0 and facture["public_file_url"].startswith("https://")


def test_transactions_filter_on_the_bank_account_id(client):
    tous = tout_paginer(client, f"{BASE}/transactions", limite=100)
    comptes = {m["bank_account"]["id"] for m in tous}
    assert len(comptes) >= 2
    for compte in comptes:
        filtre = _filtre({"field": "bank_account_id", "operator": "eq", "value": str(compte)})
        filtres = tout_paginer(client, f"{BASE}/transactions?filter={filtre}", limite=100)
        assert filtres and {m["bank_account"]["id"] for m in filtres} == {compte}
        assert len(filtres) == sum(1 for m in tous if m["bank_account"]["id"] == compte)
    filtre = _filtre({"field": "bank_account_id", "operator": "eq", "value": 1})
    assert tout_paginer(client, f"{BASE}/transactions?filter={filtre}", limite=100)


def test_a_filter_on_a_missing_reference_matches_nothing(client):
    filtre = _filtre({"field": "nothing_id", "operator": "eq", "value": "1"})
    reponse = client.get(f"{BASE}/transactions?filter={filtre}", headers=H)
    assert reponse.status_code == 200 and reponse.json()["items"] == []
