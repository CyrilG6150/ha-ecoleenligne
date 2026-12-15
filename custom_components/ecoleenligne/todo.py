"""Liste (en lecture seule) des devoirs et évaluations à venir."""

from __future__ import annotations

from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import EcoleEnLigneConfigEntry
from .entity import EcoleEnLigneEntity
from .parsing import TYPE_A_FAIRE, TYPE_EVALUATION


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoleEnLigneConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        EcoleEnLigneHomeworkList(coordinator, child_data.child, "devoirs")
        for child_data in coordinator.data.children.values()
    )


class EcoleEnLigneHomeworkList(EcoleEnLigneEntity, TodoListEntity):
    """Devoirs et évaluations à partir d'aujourd'hui, triés par date."""

    @property
    def todo_items(self) -> list[TodoItem] | None:
        data = self.child_data
        if data is None or data.journal is None:
            return None
        today = dt_util.now().date()
        return [
            TodoItem(
                summary=f"{item.matiere} : {item.titre}"
                + (" (évaluation)" if item.type == TYPE_EVALUATION else ""),
                uid=item.uid,
                status=TodoItemStatus.NEEDS_ACTION,
                due=item.jour,
                description=item.detail or None,
            )
            for item in data.journal
            if item.jour >= today and item.type in (TYPE_A_FAIRE, TYPE_EVALUATION)
        ]
