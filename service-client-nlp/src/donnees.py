"""Données : Banking77 (PolyAI, Casanueva et al., 2020), 13 083 messages réels de clients d'une banque en ligne,
chacun étiqueté parmi 77 motifs de contact (carte non reçue, virement bloqué, frais inconnus…). Textes en anglais."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SOURCE = "https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/master/banking_data/{}"

# 77 motifs regroupés en 8 équipes de traitement
EQUIPES = {
    "Cartes": ["card_arrival", "card_delivery_estimate", "card_linking", "activate_my_card", "get_physical_card", "order_physical_card",
               "getting_spare_card", "card_about_to_expire", "getting_virtual_card", "get_disposable_virtual_card", "disposable_card_limits",
               "virtual_card_not_working", "card_not_working", "contactless_not_working", "card_swallowed", "card_acceptance", "visa_or_mastercard",
               "supported_cards_and_currencies", "apple_pay_or_google_pay", "pin_blocked", "change_pin"],
    "Sécurité et fraude": ["lost_or_stolen_card", "compromised_card", "lost_or_stolen_phone", "card_payment_not_recognised",
                           "cash_withdrawal_not_recognised", "direct_debit_payment_not_recognised", "passcode_forgotten"],
    "Paiements par carte": ["pending_card_payment", "declined_card_payment", "reverted_card_payment?", "transaction_charged_twice",
                            "card_payment_fee_charged", "card_payment_wrong_exchange_rate", "extra_charge_on_statement", "request_refund", "Refund_not_showing_up"],
    "Virements": ["cancel_transfer", "transfer_not_received_by_recipient", "declined_transfer", "pending_transfer", "transfer_timing",
                  "beneficiary_not_allowed", "transfer_fee_charged", "receiving_money", "failed_transfer", "transfer_into_account",
                  "balance_not_updated_after_bank_transfer"],
    "Rechargements": ["automatic_top_up", "top_up_by_bank_transfer_charge", "pending_top_up", "top_up_limits", "top_up_reverted", "topping_up_by_card",
                      "verify_top_up", "top_up_by_cash_or_cheque", "top_up_failed", "top_up_by_card_charge", "balance_not_updated_after_cheque_or_cash_deposit"],
    "Espèces et distributeurs": ["pending_cash_withdrawal", "wrong_amount_of_cash_received", "atm_support", "declined_cash_withdrawal",
                                 "wrong_exchange_rate_for_cash_withdrawal", "cash_withdrawal_charge"],
    "Change et devises": ["exchange_rate", "fiat_currency_support", "exchange_via_app", "exchange_charge", "country_support"],
    "Compte et identité": ["age_limit", "edit_personal_details", "why_verify_identity", "unable_to_verify_identity", "verify_my_identity",
                           "verify_source_of_funds", "terminate_account"],
}
EQUIPE_DE = {m: e for e, ms in EQUIPES.items() for m in ms}


def telecharger(nom: str) -> Path:
    DATA.mkdir(exist_ok=True)
    chemin = DATA / nom
    if chemin.exists() and chemin.stat().st_size > 1000:
        return chemin
    for essai in range(5):
        try:
            r = requests.get(SOURCE.format(nom), timeout=60)
            r.raise_for_status()
            chemin.write_bytes(r.content)
            return chemin
        except requests.RequestException:
            if essai == 4:
                raise
            time.sleep(5 * (essai + 1))
    return chemin


def charger() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    app, test = pd.read_csv(telecharger("train.csv")), pd.read_csv(telecharger("test.csv"))
    motifs = json.loads(telecharger("categories.json").read_text())
    controles = {"messages_apprentissage": int(len(app)), "messages_test": int(len(test)), "motifs": len(motifs),
                 "motifs_sans_equipe": sorted(set(motifs) - set(EQUIPE_DE)), "textes_vides": int((app.text.str.strip() == "").sum() + (test.text.str.strip() == "").sum()),
                 "doublons_apprentissage_test": int(test.text.str.lower().str.strip().isin(set(app.text.str.lower().str.strip())).sum()),
                 "motifs_inconnus": int((~app.category.isin(motifs)).sum() + (~test.category.isin(motifs)).sum())}
    if controles["motifs_sans_equipe"] or controles["motifs_inconnus"]:
        raise SystemExit(f"Contrôles en échec : {controles}")
    return app, test, controles
