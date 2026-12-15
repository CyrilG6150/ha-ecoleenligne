"""Capteurs Ecole En Ligne."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import ChildData, PortalData
from .coordinator import EcoleEnLigneConfigEntry, EcoleEnLigneCoordinator
from .entity import EcoleEnLigneEntity
from .parsing import (
    NIVEAUX_LIBELLES,
    TYPE_A_FAIRE,
    TYPE_EVALUATION,
    Child,
    Document,
    Evenement,
    Grade,
    JournalItem,
    Travail,
    Unite,
    next_school_day,
    to_float,
)

MAX_ITEMS = 20


def _upcoming(journal: list[JournalItem] | None, today: date, types: tuple[int, ...]) -> list[JournalItem] | None:
    if journal is None:
        return None
    return [item for item in journal if item.jour >= today and item.type in types]


def _tomorrow(journal: list[JournalItem] | None, today: date) -> list[JournalItem] | None:
    if journal is None:
        return None
    day = next_school_day(today)
    return [i for i in journal if i.jour == day and i.type in (TYPE_A_FAIRE, TYPE_EVALUATION)]


def _graded(grades: list[Grade] | None) -> list[Grade] | None:
    if grades is None:
        return None
    return [g for g in grades if g.cote]


def _latest_grade(grades: list[Grade] | None) -> Grade | None:
    graded = _graded(grades)
    return graded[-1] if graded else None


def _average(grades: list[Grade] | None) -> float | None:
    """Moyenne pondérée par les points : somme des cotes / somme des maxima."""
    numeric = [g for g in grades or [] if g.valeur is not None and g.maximum]
    if not numeric:
        return None
    return round(sum(g.valeur for g in numeric) / sum(g.maximum for g in numeric) * 100, 1)


def _average_by_subject(grades: list[Grade] | None) -> dict[str, float | None]:
    by_subject: dict[str, list[Grade]] = defaultdict(list)
    for grade in grades or []:
        by_subject[grade.matiere].append(grade)
    return {subject: _average(items) for subject, items in sorted(by_subject.items())}


def _items(items: list[JournalItem] | None) -> list[dict[str, Any]]:
    return [item.as_dict() for item in (items or [])[:MAX_ITEMS]]


def _count(items: list[Any] | None) -> int | None:
    return None if items is None else len(items)


def _bulletin_value(d: ChildData) -> float | None:
    bulletin = d.tableau_de_bord.bulletin if d.tableau_de_bord else None
    return bulletin.moyenne(bulletin.derniere_periode) if bulletin else None


def _bulletin_attrs(d: ChildData) -> dict[str, Any]:
    bulletin = d.tableau_de_bord.bulletin if d.tableau_de_bord else None
    if bulletin is None:
        return {}
    periode = bulletin.derniere_periode
    return {
        "periode": periode,
        "periodes": list(bulletin.periodes),
        "nombre_de_notes": sum(1 for l in bulletin.lignes if to_float(l.note(periode or "")) is not None),
        "matieres": [l.as_dict() for l in bulletin.lignes],
    }


def _unites(d: ChildData) -> list[Unite] | None:
    return None if d.tableau_de_bord is None else [u for u in d.tableau_de_bord.unites if u.evaluee]


def _unites_attrs(d: ChildData) -> dict[str, Any]:
    if d.tableau_de_bord is None:
        return {}
    evaluees = _unites(d) or []
    return {
        "total_unites": len(d.tableau_de_bord.unites),
        "repartition": {n: sum(1 for u in evaluees if u.niveau == n) for n in NIVEAUX_LIBELLES},
        "legende": NIVEAUX_LIBELLES,
        "unites": [u.as_dict() for u in evaluees],
    }


def _travaux_recents(d: ChildData) -> list[Travail]:
    notes = [t for t in d.travaux or [] if t.niveau or t.cote]
    return sorted(notes, key=lambda t: t.partage_le or datetime.min, reverse=True)


def _resultat(t: Travail) -> str:
    if t.niveau and t.cote:
        return f"{t.niveau} ({t.cote})"
    return t.niveau or t.cote


def _documents_recents(d: ChildData) -> list[Document]:
    return sorted(d.documents or [], key=lambda doc: doc.depose_le or datetime.min, reverse=True)


def _prochains_evenements(p: PortalData, jours: int = 60) -> list[Evenement]:
    now = dt_util.now().replace(tzinfo=None)
    limite = now + timedelta(days=jours)
    return [e for e in p.evenements or [] if e.fin > now and e.debut < limite]


@dataclass(frozen=True, kw_only=True)
class ChildSensorDescription(SensorEntityDescription):
    value_fn: Callable[[ChildData, date], Any]
    attrs_fn: Callable[[ChildData, date], dict[str, Any]] = lambda data, today: {}


@dataclass(frozen=True, kw_only=True)
class AccountSensorDescription(SensorEntityDescription):
    value_fn: Callable[[PortalData], Any]
    attrs_fn: Callable[[PortalData], dict[str, Any]] = lambda data: {}


CHILD_SENSORS: tuple[ChildSensorDescription, ...] = (
    ChildSensorDescription(
        key="devoirs_demain",
        icon="mdi:bag-personal",
        value_fn=lambda d, today: _count(_tomorrow(d.journal, today)),
        attrs_fn=lambda d, today: {
            "date": next_school_day(today).isoformat(),
            "elements": _items(_tomorrow(d.journal, today)),
        },
    ),
    ChildSensorDescription(
        key="devoirs_a_venir",
        icon="mdi:notebook-edit",
        value_fn=lambda d, today: _count(_upcoming(d.journal, today, (TYPE_A_FAIRE,))),
        attrs_fn=lambda d, today: {"elements": _items(_upcoming(d.journal, today, (TYPE_A_FAIRE,)))},
    ),
    ChildSensorDescription(
        key="evaluations_a_venir",
        icon="mdi:clipboard-text-clock",
        value_fn=lambda d, today: _count(_upcoming(d.journal, today, (TYPE_EVALUATION,))),
        attrs_fn=lambda d, today: {"elements": _items(_upcoming(d.journal, today, (TYPE_EVALUATION,)))},
    ),
    ChildSensorDescription(
        key="derniere_cote",
        icon="mdi:numeric",
        value_fn=lambda d, today: (g.affichage if (g := _latest_grade(d.grades)) else None),
        attrs_fn=lambda d, today: {
            **((g.as_dict()) if (g := _latest_grade(d.grades)) else {}),
            "dernieres_cotes": [g.as_dict() for g in reversed((_graded(d.grades) or [])[-10:])],
        },
    ),
    ChildSensorDescription(
        key="moyenne_cotes",
        icon="mdi:chart-line",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d, today: _average(d.grades),
        attrs_fn=lambda d, today: {
            "nombre_de_cotes": len(_graded(d.grades) or []),
            "par_matiere": _average_by_subject(d.grades),
        },
    ),
    ChildSensorDescription(
        key="absences",
        icon="mdi:account-off",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d, today: _count(d.absences),
        attrs_fn=lambda d, today: {
            "dernieres_absences": [a.as_dict() for a in sorted(
                d.absences or [], key=lambda a: a.jour or date.min, reverse=True
            )[:10]],
        },
    ),
    ChildSensorDescription(
        key="comportement",
        icon="mdi:alert-circle-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d, today: d.comportements,
    ),
    ChildSensorDescription(
        key="bulletin",
        icon="mdi:certificate-outline",
        native_unit_of_measurement="/20",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d, today: _bulletin_value(d),
        attrs_fn=lambda d, today: _bulletin_attrs(d),
    ),
    ChildSensorDescription(
        key="unites_evaluees",
        icon="mdi:view-grid-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d, today: _count(_unites(d)),
        attrs_fn=lambda d, today: _unites_attrs(d),
    ),
    ChildSensorDescription(
        key="dernier_resultat",
        icon="mdi:chart-timeline-variant",
        value_fn=lambda d, today: (
            _resultat(r[0]) if d.travaux is not None and (r := _travaux_recents(d)) else None
        ),
        attrs_fn=lambda d, today: {
            **(r[0].as_dict() if (r := _travaux_recents(d)) else {}),
            "derniers_resultats": [t.as_dict() for t in _travaux_recents(d)[:10]],
        },
    ),
    ChildSensorDescription(
        key="documents",
        icon="mdi:folder-file-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d, today: _count(d.documents),
        attrs_fn=lambda d, today: {
            "derniers_documents": [doc.as_dict() for doc in _documents_recents(d)[:10]],
            "par_matiere": dict(Counter(doc.matiere for doc in d.documents or [])),
        },
    ),
)

ACCOUNT_SENSORS: tuple[AccountSensorDescription, ...] = (
    AccountSensorDescription(
        key="messages",
        icon="mdi:email-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda p: p.badges.get("messages"),
        attrs_fn=lambda p: {
            "boite_de_reception": len(p.messages) if p.messages is not None else None,
            "derniers_messages": [m.as_dict() for m in (p.messages or [])[:10]],
        },
    ),
    AccountSensorDescription(
        key="frais",
        icon="mdi:cash-clock",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda p: p.badges.get("frais"),
    ),
    AccountSensorDescription(
        key="calendrier",
        icon="mdi:calendar-alert",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda p: p.badges.get("calendrier"),
        attrs_fn=lambda p: {
            "prochains_evenements": [e.as_dict() for e in _prochains_evenements(p)[:10]],
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoleEnLigneConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        EcoleEnLigneAccountSensor(coordinator, description) for description in ACCOUNT_SENSORS
    ]
    for child_data in coordinator.data.children.values():
        entities.extend(
            EcoleEnLigneChildSensor(coordinator, child_data.child, description)
            for description in CHILD_SENSORS
        )
    async_add_entities(entities)


class EcoleEnLigneChildSensor(EcoleEnLigneEntity, SensorEntity):
    entity_description: ChildSensorDescription
    _unrecorded_attributes = frozenset(
        {
            "elements",
            "dernieres_cotes",
            "par_matiere",
            "dernieres_absences",
            "matieres",
            "unites",
            "legende",
            "repartition",
            "criteres",
            "derniers_resultats",
            "derniers_documents",
            "periodes",
        }
    )

    def __init__(
        self,
        coordinator: EcoleEnLigneCoordinator,
        child: Child,
        description: ChildSensorDescription,
    ) -> None:
        super().__init__(coordinator, child, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        data = self.child_data
        if data is None:
            return None
        return self.entity_description.value_fn(data, dt_util.now().date())

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self.child_data
        if data is None:
            return None
        return self.entity_description.attrs_fn(data, dt_util.now().date())


class EcoleEnLigneAccountSensor(EcoleEnLigneEntity, SensorEntity):
    entity_description: AccountSensorDescription

    def __init__(
        self, coordinator: EcoleEnLigneCoordinator, description: AccountSensorDescription
    ) -> None:
        super().__init__(coordinator, None, description.key)
        self.entity_description = description

    _unrecorded_attributes = frozenset({"derniers_messages", "prochains_evenements"})

    @property
    def native_value(self) -> Any:
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.coordinator.data is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data) or None
