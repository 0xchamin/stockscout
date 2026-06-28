"""Quick end-to-end test with a small subset of tickers."""
import asyncio
from stockscout.pipeline.runner import run_pipeline
from stockscout.core.models import CompanyTier, SupplyChainLayer

test_universe = [
    ("NVDA",  "Nvidia Corporation",  SupplyChainLayer.CHIPS,        None,                           CompanyTier.TIER_1),
    ("CRDO",  "Credo Technology",    SupplyChainLayer.CONNECTIVITY, None,                           CompanyTier.TIER_2),
    ("MOD",   "Modine Manufacturing",SupplyChainLayer.COOLING,      None,                           CompanyTier.TIER_2),
    ("OKLO",  "Oklo Inc",            SupplyChainLayer.POWER,        None,                           CompanyTier.TIER_3),
]

result = asyncio.run(run_pipeline(db_path="/tmp/stockscout_test.db", universe=test_universe))
print(f"\nResult: {result}")
