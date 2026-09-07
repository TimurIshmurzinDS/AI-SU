from src.web_assets.source_adapters.gem import (
    GEMHydropowerDiscoveryAdapter,
)
from src.web_assets.source_adapters.iha import (
    IHAOutlookDiscoveryAdapter,
)


ADAPTERS = [
    GEMHydropowerDiscoveryAdapter(),
    IHAOutlookDiscoveryAdapter(),
]


def resolve_source_adapter(
    source_name: str,
):
    for adapter in ADAPTERS:
        if adapter.supports(
            source_name
        ):
            return adapter

    return None


def discover_with_source_adapter(
    *,
    policy,
    generic_discovery,
):
    adapter = resolve_source_adapter(
        policy.source_name
    )

    if adapter is None:
        return (
            generic_discovery.discover(
                policy
            ),
            "generic_v13_7",
        )

    return (
        adapter.discover(
            policy=policy,
            generic_discovery=(
                generic_discovery
            ),
        ),
        adapter.name,
    )
