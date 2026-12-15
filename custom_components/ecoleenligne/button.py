"""Boutons de signature du journal de classe.

C'est la seule écriture de l'intégration sur le portail : elle n'a lieu que
lorsque l'utilisateur appuie sur un de ces boutons (ou qu'une automatisation
qu'il a écrite le fait).
"""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import EcoleEnLigneError
from .coordinator import EcoleEnLigneConfigEntry, EcoleEnLigneCoordinator
from .entity import EcoleEnLigneEntity
from .parsing import Child, iso_week

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoleEnLigneConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities = []
    for child_data in coordinator.data.children.values():
        entities.append(EcoleEnLigneSignButton(coordinator, child_data.child, previous=False))
        entities.append(EcoleEnLigneSignButton(coordinator, child_data.child, previous=True))
    async_add_entities(entities)


class EcoleEnLigneSignButton(EcoleEnLigneEntity, ButtonEntity):
    """Signe le journal de classe de la semaine en cours ou précédente."""

    _attr_icon = "mdi:draw-pen"

    def __init__(self, coordinator: EcoleEnLigneCoordinator, child: Child, previous: bool) -> None:
        super().__init__(
            coordinator, child, "signer_semaine_precedente" if previous else "signer_semaine"
        )
        self._previous = previous

    async def async_press(self) -> None:
        data = self.child_data
        if data is None:
            raise HomeAssistantError("Données de l'élève indisponibles")
        today = dt_util.now().date()
        semaine = iso_week(today - timedelta(days=7) if self._previous else today)
        statut = data.signature_semaine_precedente if self._previous else data.signature_semaine
        if statut is not None and statut.semaine == semaine and statut.signe:
            raise HomeAssistantError(f"Le journal de la semaine {semaine} est déjà signé")
        try:
            resultat = await self.coordinator.client.sign_journal(data.child, semaine, today)
        except EcoleEnLigneError as err:
            raise HomeAssistantError(f"Signature de la semaine {semaine} impossible : {err}") from err
        _LOGGER.info(
            "Journal de classe de %s signé pour la semaine %s (%s)",
            data.child.prenom,
            semaine,
            resultat.signe_le,
        )
        await self.coordinator.async_request_refresh()
