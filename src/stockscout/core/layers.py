"""Supply chain layer definitions for the AI infrastructure universe.

These definitions are the source of truth for MCP resources, screening
filters, and bottleneck detection routing.
"""

from stockscout.core.models import SupplyChainLayer


LAYER_DEFINITIONS: dict[SupplyChainLayer, dict] = {
    SupplyChainLayer.CHIPS: {
        "name": "Chips & Compute",
        "description": "GPUs, ASICs, custom silicon, foundry services",
        "example_companies": ["NVDA", "AMD", "SKYT"],
        "current_bottlenecks": ["HBM supply constraints", "advanced node capacity"],
    },
    SupplyChainLayer.MEMORY: {
        "name": "Memory & Packaging",
        "description": "HBM, DRAM, advanced packaging technologies",
        "example_companies": ["MU", "SKHYNIX"],
        "current_bottlenecks": ["HBM3E yield rates", "CoWoS packaging capacity"],
    },
    SupplyChainLayer.CONNECTIVITY: {
        "name": "Connectivity & Optical",
        "description": "Transceivers, optical interconnects, CXL, switches",
        "example_companies": ["CRDO", "ALAB", "AAOI"],
        "current_bottlenecks": ["800G/1.6T transceiver supply", "optical I/O bandwidth"],
    },
    SupplyChainLayer.POWER: {
        "name": "Power & Energy",
        "description": "Power generation, nuclear, gas, renewables for data centres",
        "example_companies": ["VST", "CEG", "OKLO"],
        "current_bottlenecks": ["grid interconnection delays", "data centre power capacity"],
    },
    SupplyChainLayer.COOLING: {
        "name": "Cooling & Thermal",
        "description": "Liquid cooling, heat exchangers, HVAC for high-density racks",
        "example_companies": ["MOD", "VRT"],
        "current_bottlenecks": ["liquid cooling adoption rate", "rear-door heat exchanger supply"],
    },
    SupplyChainLayer.INFRASTRUCTURE: {
        "name": "Physical Infrastructure",
        "description": "Conduit, cabling, electrical distribution, rack systems",
        "example_companies": ["ETN", " SCHN", "HUBB"],
        "current_bottlenecks": ["electrical component lead times", "switchgear availability"],
    },
    SupplyChainLayer.SOFTWARE: {
        "name": "Data & Software",
        "description": "Analytics, observability, security, orchestration for AI workloads",
        "example_companies": ["PLTR", "DDOG", "CRWD"],
        "current_bottlenecks": ["AI observability tooling maturity", "inference orchestration"],
    },
    SupplyChainLayer.INFERENCE: {
        "name": "Inference Hardware",
        "description": "Dedicated inference ASICs, edge AI accelerators",
        "example_companies": ["CERBRAS", "QCOM"],
        "current_bottlenecks": ["inference cost per token", "edge deployment power budget"],
    },
}


def get_layer(layer: SupplyChainLayer) -> dict:
    """Get the full definition for a supply chain layer."""
    return LAYER_DEFINITIONS[layer]


def get_bottleneck_layers() -> list[SupplyChainLayer]:
    """Return layers that currently have active bottlenecks."""
    return [
        layer for layer, defn in LAYER_DEFINITIONS.items()
        if defn["current_bottlenecks"]
    ]


def format_layers_for_resource() -> str:
    """Format layer definitions as text for MCP resource exposure."""
    lines = ["# AI Infrastructure Supply Chain Layers\n"]
    for layer, defn in LAYER_DEFINITIONS.items():
        lines.append(f"## {defn['name']} (`{layer.value}`)")
        lines.append(f"{defn['description']}")
        lines.append(f"Examples: {', '.join(defn['example_companies'])}")
        if defn["current_bottlenecks"]:
            lines.append(f"Active bottlenecks: {'; '.join(defn['current_bottlenecks'])}")
        lines.append("")
    return "\n".join(lines)
