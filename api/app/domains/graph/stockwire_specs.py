"""Fill in the physical specs of devices that came from Stockwire before we read them on import.

Devices dragged in from the Stockwire catalog used to be saved without their plan footprint,
weight and power (and, with a decimal-comma value, without them even when the import was fixed).
``fill_missing_specs`` goes back to the product and adds only what is still empty.

Invariants:
- A value that is already set (anything but None / "" / 0) is never touched, so something a user
  typed always wins over the catalog.
- The plan footprint is width x depth: the device's ``width_cm`` / ``depth_cm`` attributes.
  Stockwire's own height is the vertical size: the ``size_z_cm`` column (#269 phase 4), filled
  by the same only-when-empty rule. See ``product_physical_specs``.
- One product is fetched once however many devices use it; a product that cannot be fetched is
  counted and skipped, never failing the whole run.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field

from app.domains.audio.device_specs import product_physical_specs
from app.domains.graph.models import GraphDevice
from app.domains.stockwire.client import StockwireClient

# product spec -> device attribute
_ATTRIBUTE_FOR_SPEC = {
    "width_cm": "width_cm",
    "depth_cm": "depth_cm",
    "weight_kg": "weight_kg",
    "power_watts": "power_w",
}


@dataclass
class SpecsFill:
    changed: list[GraphDevice] = field(default_factory=list)
    checked: int = 0
    failed_products: int = 0


def _is_empty(value: object) -> bool:
    """Unset in the plan sense: missing, blank or zero (a 0 cm box or 0 kg is "not filled in")."""
    if value is None or value == "":
        return True
    try:
        return float(value) <= 0  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


async def fill_missing_specs(devices: Iterable[GraphDevice], sw: StockwireClient) -> SpecsFill:
    """Add missing size / weight / power to ``devices`` from their Stockwire product.

    Mutates the devices in place (assigning a new ``attributes`` dict so the JSON column is seen as
    changed) and returns which ones changed; the caller commits and publishes.
    """
    result = SpecsFill()
    linked = [d for d in devices if d.stockwire_product_id]
    specs_by_product: dict[str, dict | None] = {}
    for device in linked:
        result.checked += 1
        product_id = str(device.stockwire_product_id)
        if product_id not in specs_by_product:
            try:
                specs_by_product[product_id] = product_physical_specs(
                    await sw.get_product(product_id)
                )
            except Exception:  # noqa: BLE001 - one unreachable product must not stop the rest
                specs_by_product[product_id] = None
                result.failed_products += 1
        specs = specs_by_product[product_id]
        if not specs:
            continue
        attributes = dict(device.attributes or {})
        touched = False
        for spec_key, attribute in _ATTRIBUTE_FOR_SPEC.items():
            value = specs.get(spec_key)
            if value is not None and _is_empty(attributes.get(attribute)):
                attributes[attribute] = value
                touched = True
        height = specs.get("height_cm")
        if height is not None and _is_empty(device.size_z_cm):
            device.size_z_cm = height
            touched = True
        if touched:
            device.attributes = attributes
            result.changed.append(device)
    return result
