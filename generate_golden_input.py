import pandas as pd
from pathlib import Path

# Target folder: under the project root
BASE = Path("models/party_account_snapshot/v1/tests/golden_input")
BASE.mkdir(parents=True, exist_ok=True)

# ---------------------------
# HRV Party Core
# ---------------------------
party = pd.DataFrame([
    {"party_hid": "P1", "lei": "5493001KJTIIGC8Y1R12", "country_code": "DE", "is_current": True},
    {"party_hid": "P2", "lei": None,                    "country_code": "IT", "is_current": True},
    {"party_hid": "P3", "lei": "213800D1EI4B9WTWWD28", "country_code": "FR", "is_current": False},
])
party.to_parquet(BASE / "party_core_sat.parquet", engine="pyarrow", index=False)

# ---------------------------
# HRV Account Core
# ---------------------------
account = pd.DataFrame([
    {"account_hid": "A1", "iban": "DE44500105175407324931", "ccy": "EUR", "account_status": "OPEN",   "is_current": True},
    {"account_hid": "A2", "iban": "IT60X0542811101000000123456", "ccy": "EUR", "account_status": "ACTIVE", "is_current": True},
    {"account_hid": "A3", "iban": "FR7630006000011234567890189", "ccy": "EUR", "account_status": "CLOSED", "is_current": True},
])
account.to_parquet(BASE / "account_core_sat.parquet", engine="pyarrow", index=False)

# ---------------------------
# HRV Party–Account Link
# ---------------------------
link = pd.DataFrame([
    {"party_hid": "P1", "account_hid": "A1", "is_current": True},
    {"party_hid": "P2", "account_hid": "A2", "is_current": True},
    {"party_hid": "P3", "account_hid": "A3", "is_current": True},
])
link.to_parquet(BASE / "party_account_link.parquet", engine="pyarrow", index=False)

print(f"✅ Golden input parquet files created in: {BASE.resolve()}")
