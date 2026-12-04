"""Shared settings for the NFIP pipeline.

Every column pulled from OpenFEMA is listed here, so the download step, the SQL
and the tests all agree on one schema.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = ROOT / "data" / "nfip.duckdb"
SQL_DIR = ROOT / "sql"
TABLEAU_DIR = ROOT / "outputs" / "tableau"

API_BASE = "https://www.fema.gov/api/open"

# States to pull. Two-letter codes as used in the API's `state` (claims) and
# `propertyState` (policies) fields. The MVP is New York; add "NJ", "CT" etc.
DEFAULT_STATES = ["NY"]

PAGE_SIZE = 10_000          # rows per API call
PAUSE_SECONDS = 0.3         # pause between calls, to be polite to the API

# NFIP Redacted Claims v3 (dataset name dropped the old "Fima" prefix).
CLAIMS = {
    "entity": "NfipClaims",
    "version": "v3",
    "state_field": "state",
    "columns": [
        "id", "state", "countyCode", "censusGeoid", "dateOfLoss", "yearOfLoss",
        "ratedFloodZone", "floodZoneCurrent", "occupancyType",
        "primaryResidenceIndicator", "policyCount",
        "amountPaidOnBuildingClaim", "amountPaidOnContentsClaim",
        "amountPaidOnIncreasedCostOfComplianceClaim",
        "buildingDamageAmount", "contentsDamageAmount",
        "totalBuildingInsuranceCoverage", "totalContentsInsuranceCoverage",
        "causeOfDamage", "floodEvent", "eventDesignationNumber",
    ],
}

# NFIP Redacted Policies v3. Note: there is no countyCode field in this file;
# county is derived from the first five characters of censusGeoid.
POLICIES = {
    "entity": "NfipPolicies",
    "version": "v3",
    "state_field": "propertyState",
    "columns": [
        "id", "propertyState", "censusGeoid", "ratedFloodZone", "floodZoneCurrent",
        "occupancyType", "primaryResidenceIndicator",
        "policyEffectiveDate", "policyTerminationDate",
        "cancellationDateOfFloodPolicy", "policyTermIndicator", "policyCount",
        "totalInsurancePremiumOfThePolicy", "policyCost", "fullRiskPremium",
        "totalBuildingInsuranceCoverage", "totalContentsInsuranceCoverage",
    ],
}

# NFIP Residential Penetration Rates v1: one row per county, national, small.
PENETRATION_URL = f"{API_BASE}/v1/NfipResidentialPenetrationRates.csv"


def raw_file(dataset: dict, states: list[str]) -> Path:
    """File name for a pulled extract, e.g. data/raw/nfip_claims_v3_NY.csv.gz."""
    tag = "-".join(sorted(states))
    name = dataset["entity"].replace("Nfip", "nfip_").lower()
    return RAW_DIR / f"{name}_{dataset['version']}_{tag}.csv.gz"


PENETRATION_FILE = RAW_DIR / "nfip_penetration_rates_v1.csv.gz"
MANIFEST_FILE = RAW_DIR / "manifest.json"
