"""Curated initial company universe for StockScout v0.1.

~100 AI infrastructure companies across 8 supply chain layers.
Tiers are approximate based on market cap at time of curation and
will be auto-adjusted by computed_tier during pipeline runs.
"""

from __future__ import annotations

from stockscout.core.models import CompanyTier, SupplyChainLayer


# Each entry: (ticker, name, primary_layer, secondary_layer, tier)
CURATED_UNIVERSE: list[tuple[str, str, SupplyChainLayer, SupplyChainLayer | None, CompanyTier]] = [
    # ── Chips & Compute (15) ──
    ("NVDA",   "Nvidia Corporation",           SupplyChainLayer.CHIPS,          None,                              CompanyTier.TIER_1),
    ("AMD",    "Advanced Micro Devices",       SupplyChainLayer.CHIPS,          None,                              CompanyTier.TIER_1),
    ("AVGO",   "Broadcom Inc",                 SupplyChainLayer.CHIPS,          SupplyChainLayer.CONNECTIVITY,     CompanyTier.TIER_1),
    ("TSM",    "Taiwan Semiconductor",         SupplyChainLayer.CHIPS,          None,                              CompanyTier.TIER_1),
    ("ASML",   "ASML Holding NV",              SupplyChainLayer.CHIPS,          SupplyChainLayer.MEMORY,           CompanyTier.TIER_1),
    ("ARM",    "Arm Holdings plc",             SupplyChainLayer.CHIPS,          None,                              CompanyTier.TIER_1),
    ("MRVL",   "Marvell Technology",           SupplyChainLayer.CHIPS,          SupplyChainLayer.CONNECTIVITY,     CompanyTier.TIER_2),
    ("TXN",    "Texas Instruments",            SupplyChainLayer.CHIPS,          None,                              CompanyTier.TIER_1),
    ("INTC",   "Intel Corporation",            SupplyChainLayer.CHIPS,          None,                              CompanyTier.TIER_1),
    ("QCOM",   "Qualcomm Incorporated",        SupplyChainLayer.CHIPS,          SupplyChainLayer.INFERENCE,        CompanyTier.TIER_1),
    ("LSCC",   "Lattice Semiconductor",        SupplyChainLayer.CHIPS,          None,                              CompanyTier.TIER_2),
    ("GFS",    "GlobalFoundries Inc",          SupplyChainLayer.CHIPS,          None,                              CompanyTier.TIER_2),
    ("ON",     "ON Semiconductor",             SupplyChainLayer.CHIPS,          SupplyChainLayer.POWER,            CompanyTier.TIER_2),
    ("SKYT",   "SkyWater Technology",          SupplyChainLayer.CHIPS,          None,                              CompanyTier.TIER_3),
    ("NVTS",   "Navitas Semiconductor",        SupplyChainLayer.CHIPS,          SupplyChainLayer.POWER,            CompanyTier.TIER_3),

    # ── Memory & Packaging (8) ──
    ("MU",     "Micron Technology",            SupplyChainLayer.MEMORY,         None,                              CompanyTier.TIER_1),
    ("AMKR",   "Amkor Technology",             SupplyChainLayer.MEMORY,         None,                              CompanyTier.TIER_2),
    ("KLAC",   "KLA Corporation",              SupplyChainLayer.MEMORY,         SupplyChainLayer.CHIPS,            CompanyTier.TIER_1),
    ("ASX",    "ASE Technology Holding",       SupplyChainLayer.MEMORY,         None,                              CompanyTier.TIER_2),
    ("RMBS",   "Rambus Inc",                   SupplyChainLayer.MEMORY,         SupplyChainLayer.CONNECTIVITY,     CompanyTier.TIER_2),
    ("POET",   "POET Technologies",            SupplyChainLayer.MEMORY,         SupplyChainLayer.CONNECTIVITY,     CompanyTier.TIER_3),
    ("ICHR",   "Ichor Holdings",               SupplyChainLayer.MEMORY,         None,                              CompanyTier.TIER_3),
    ("UCTT",   "Ultra Clean Holdings",         SupplyChainLayer.MEMORY,         None,                              CompanyTier.TIER_3),

    # ── Connectivity & Optical (10) ──
    ("CRDO",   "Credo Technology",             SupplyChainLayer.CONNECTIVITY,   None,                              CompanyTier.TIER_2),
    ("ALAB",   "Astera Labs",                  SupplyChainLayer.CONNECTIVITY,   None,                              CompanyTier.TIER_2),
    ("AAOI",   "Applied Optoelectronics",      SupplyChainLayer.CONNECTIVITY,   None,                              CompanyTier.TIER_2),
    ("LITE",   "Lumentum Holdings",            SupplyChainLayer.CONNECTIVITY,   None,                              CompanyTier.TIER_2),
    ("CIEN",   "Ciena Corporation",            SupplyChainLayer.CONNECTIVITY,   None,                              CompanyTier.TIER_2),
    ("ANET",   "Arista Networks",              SupplyChainLayer.CONNECTIVITY,   None,                              CompanyTier.TIER_1),
    ("SNPS",   "Synopsys Inc",                 SupplyChainLayer.CONNECTIVITY,   SupplyChainLayer.CHIPS,            CompanyTier.TIER_1),
    ("CDNS",   "Cadence Design Systems",       SupplyChainLayer.CONNECTIVITY,   SupplyChainLayer.CHIPS,            CompanyTier.TIER_1),
    ("KEYS",   "Keysight Technologies",        SupplyChainLayer.CONNECTIVITY,   None,                              CompanyTier.TIER_2),
    ("NPTN",   "NeoPhotonics",                 SupplyChainLayer.CONNECTIVITY,   None,                              CompanyTier.TIER_3),

    # ── Power & Energy (15) ──
    ("VST",    "Vistra Corp",                  SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_1),
    ("CEG",    "Constellation Energy",         SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_1),
    ("OKLO",   "Oklo Inc",                     SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_3),
    ("LEU",    "Centrus Energy",               SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_3),
    ("SMR",    "NuScale Power",                SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_3),
    ("BW",     "Babcock & Wilcox",             SupplyChainLayer.POWER,          SupplyChainLayer.COOLING,          CompanyTier.TIER_3),
    ("GE",     "General Electric",             SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_1),
    ("GEV",    "GE Vernova",                   SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_1),
    ("NRG",    "NRG Energy",                   SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_1),
    ("SRE",    "Sempra",                       SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_1),
    ("WMB",    "Williams Companies",           SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_1),
    ("ETN",    "Eaton Corporation",            SupplyChainLayer.POWER,          SupplyChainLayer.INFRASTRUCTURE,   CompanyTier.TIER_1),
    ("ENPH",   "Enphase Energy",               SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_2),
    ("ARRY",   "Array Technologies",           SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_3),
    ("CWEN",   "Clearway Energy",              SupplyChainLayer.POWER,          None,                              CompanyTier.TIER_2),

    # ── Cooling & Thermal (8) ──
    ("MOD",    "Modine Manufacturing",         SupplyChainLayer.COOLING,        None,                              CompanyTier.TIER_2),
    ("VRT",    "Vertiv Holdings",              SupplyChainLayer.COOLING,        SupplyChainLayer.INFRASTRUCTURE,   CompanyTier.TIER_1),
    ("TT",     "Trane Technologies",           SupplyChainLayer.COOLING,        None,                              CompanyTier.TIER_1),
    ("HUBB",   "Hubbell Incorporated",         SupplyChainLayer.COOLING,        SupplyChainLayer.INFRASTRUCTURE,   CompanyTier.TIER_2),
    ("NVT",    "nVent Electric",               SupplyChainLayer.COOLING,        SupplyChainLayer.INFRASTRUCTURE,   CompanyTier.TIER_2),
    ("WTS",    "Watts Water Technologies",     SupplyChainLayer.COOLING,        None,                              CompanyTier.TIER_2),
    ("FIX",    "Comfort Systems USA",          SupplyChainLayer.COOLING,        SupplyChainLayer.INFRASTRUCTURE,   CompanyTier.TIER_2),
    ("FLUX",   "Flux Power Holdings",          SupplyChainLayer.COOLING,        None,                              CompanyTier.TIER_3),

    # ── Physical Infrastructure (10) ──
    ("SCHN",   "Schnitzer Steel",              SupplyChainLayer.INFRASTRUCTURE, None,                              CompanyTier.TIER_2),
    ("AYI",    "Acuity Brands",                SupplyChainLayer.INFRASTRUCTURE, None,                              CompanyTier.TIER_2),
    ("PWR",    "Quanta Services",              SupplyChainLayer.INFRASTRUCTURE, None,                              CompanyTier.TIER_1),
    ("MTZ",    "MasTec Inc",                   SupplyChainLayer.INFRASTRUCTURE, None,                              CompanyTier.TIER_1),
    ("BLDR",   "Builders FirstSource",         SupplyChainLayer.INFRASTRUCTURE, None,                              CompanyTier.TIER_1),
    ("EME",    "EMCOR Group",                  SupplyChainLayer.INFRASTRUCTURE, None,                              CompanyTier.TIER_1),
    ("PRIM",   "Primoris Services",            SupplyChainLayer.INFRASTRUCTURE, None,                              CompanyTier.TIER_2),
    ("DY",     "Dycom Industries",             SupplyChainLayer.INFRASTRUCTURE, None,                              CompanyTier.TIER_2),
    ("LVWR",   "LiveWire Group",               SupplyChainLayer.INFRASTRUCTURE, None,                              CompanyTier.TIER_3),
    ("OSIS",   "OSI Systems",                  SupplyChainLayer.INFRASTRUCTURE, None,                              CompanyTier.TIER_2),

    # ── Data & Software (20) ──
    ("PLTR",   "Palantir Technologies",        SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_1),
    ("DDOG",   "Datadog Inc",                  SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_1),
    ("CRWD",   "CrowdStrike Holdings",         SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_1),
    ("SNOW",   "Snowflake Inc",                SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_1),
    ("NET",    "Cloudflare Inc",               SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_1),
    ("MDB",    "MongoDB Inc",                  SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_2),
    ("ESTC",   "Elastic NV",                   SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_2),
    ("FSLY",   "Fastly Inc",                   SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_3),
    ("PATH",   "UiPath Inc",                   SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_2),
    ("AI",     "C3.ai Inc",                    SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_3),
    ("S",      "SentinelOne Inc",              SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_2),
    ("ZS",     "Zscaler Inc",                  SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_1),
    ("PANW",   "Palo Alto Networks",           SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_1),
    ("FTNT",   "Fortinet Inc",                 SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_1),
    ("CYBR",   "CyberArk Software",            SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_2),
    ("GTLB",   "GitLab Inc",                   SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_2),
    ("CFLT",   "Confluent Inc",                SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_2),
    ("TENB",   "Tenable Holdings",             SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_2),
    ("RPD",    "Rapid7 Inc",                   SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_2),
    ("NTNX",   "Nutanix Inc",                  SupplyChainLayer.SOFTWARE,       None,                              CompanyTier.TIER_2),

    # ── Inference Hardware (10) ──
    ("SOUN",   "SoundHound AI",                SupplyChainLayer.INFERENCE,      None,                              CompanyTier.TIER_3),
    ("RGTI",   "Rigetti Computing",            SupplyChainLayer.INFERENCE,      None,                              CompanyTier.TIER_3),
    ("BBAI",   "BigBear.ai Holdings",          SupplyChainLayer.INFERENCE,      None,                              CompanyTier.TIER_3),
    ("APLD",   "Applied Digital",              SupplyChainLayer.INFERENCE,      SupplyChainLayer.INFRASTRUCTURE,   CompanyTier.TIER_3),
    ("IONQ",   "IonQ Inc",                     SupplyChainLayer.INFERENCE,      None,                              CompanyTier.TIER_3),
    ("RZNM",   "Rigetti Computing",            SupplyChainLayer.INFERENCE,      None,                              CompanyTier.TIER_3),
    ("SEMR",   "Semrush Holdings",             SupplyChainLayer.INFERENCE,      None,                              CompanyTier.TIER_3),
    ("QS",     "QuantumScape",                 SupplyChainLayer.INFERENCE,      None,                              CompanyTier.TIER_3),
    ("OLO",    "Olo Inc",                      SupplyChainLayer.INFERENCE,      None,                              CompanyTier.TIER_3),
    ("PRCT",   "PROCEPT BioRobotics",          SupplyChainLayer.INFERENCE,      None,                              CompanyTier.TIER_3),
]
