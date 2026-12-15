"""Entité de base Ecole En Ligne."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import ChildData
from .const import DOMAIN
from .coordinator import EcoleEnLigneCoordinator
from .parsing import Child


class EcoleEnLigneEntity(CoordinatorEntity[EcoleEnLigneCoordinator]):
    """Entité rattachée à un enfant, ou au compte si child est None."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: EcoleEnLigneCoordinator, child: Child | None, key: str) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._child_id = child.id if child else None
        self._attr_translation_key = key
        if child:
            device_id = f"{entry_id}_{child.id}"
            name = child.prenom
            model = f"Élève {child.classe}".strip()
        else:
            device_id = f"{entry_id}_compte"
            name = "Ecole En Ligne"
            model = "Compte parent"
        self._attr_unique_id = f"{device_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=name,
            manufacturer="eConcept",
            model=model,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=coordinator.client.home_url,
        )

    @property
    def child_data(self) -> ChildData | None:
        if self._child_id is None or self.coordinator.data is None:
            return None
        return self.coordinator.data.children.get(self._child_id)

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        return self._child_id is None or self.child_data is not None
