"""État de la signature parentale du journal de classe."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import EcoleEnLigneConfigEntry
from .entity import EcoleEnLigneEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoleEnLigneConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        EcoleEnLigneJournalSigned(coordinator, child_data.child, "journal_signe")
        for child_data in coordinator.data.children.values()
    )


class EcoleEnLigneJournalSigned(EcoleEnLigneEntity, BinarySensorEntity):
    """Activé quand le journal de la semaine en cours est signé."""

    @property
    def is_on(self) -> bool | None:
        data = self.child_data
        if data is None or data.signature_semaine is None:
            return None
        return data.signature_semaine.signe

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self.child_data
        if data is None:
            return None
        courante = data.signature_semaine
        precedente = data.signature_semaine_precedente
        return {
            "semaine": courante.semaine if courante else None,
            "signe_le": courante.signe_le.isoformat() if courante and courante.signe_le else None,
            "semaine_precedente": precedente.semaine if precedente else None,
            "semaine_precedente_signee": precedente.signe if precedente else None,
            "semaine_precedente_signee_le": (
                precedente.signe_le.isoformat() if precedente and precedente.signe_le else None
            ),
            "semaines_a_signer": [
                s.semaine for s in (precedente, courante) if s is not None and not s.signe
            ],
        }
