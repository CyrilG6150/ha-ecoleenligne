"""Calendrier du journal de classe."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import EcoleEnLigneConfigEntry
from .entity import EcoleEnLigneEntity
from .parsing import Evenement, JournalItem, PeriodeMaison, periodes_a_la_maison

# Marge autour de la plage demandée, pour qu'un congé ne soit pas coupé en deux
# selon la fenêtre affichée (les grandes vacances durent environ 7 semaines).
_MARGE = timedelta(days=62)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoleEnLigneConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[CalendarEntity] = []
    for child_data in coordinator.data.children.values():
        entities.append(EcoleEnLigneJournalCalendar(coordinator, child_data.child, "journal"))
        entities.append(EcoleEnLigneHomeDaysCalendar(coordinator, child_data.child, "jours_maison"))
    entities.append(EcoleEnLigneSchoolCalendar(coordinator, None, "calendrier_scolaire"))
    async_add_entities(entities)


def _school_event(ev: Evenement) -> CalendarEvent:
    if ev.toute_la_journee:
        start: date | datetime = ev.debut.date()
        end: date | datetime = ev.fin.date() + timedelta(days=1)
    else:
        tz = dt_util.get_default_time_zone()
        start, end = ev.debut.replace(tzinfo=tz), ev.fin.replace(tzinfo=tz)
    return CalendarEvent(
        start=start,
        end=end,
        summary=ev.titre,
        description=ev.description or None,
        location=ev.lieu or None,
        uid=ev.uid,
    )


def _bounds(event: CalendarEvent) -> tuple[datetime, datetime]:
    start, end = event.start, event.end
    if not isinstance(start, datetime):
        start = dt_util.start_of_local_day(start)
    if not isinstance(end, datetime):
        end = dt_util.start_of_local_day(end)
    return start, end


class EcoleEnLigneSchoolCalendar(EcoleEnLigneEntity, CalendarEntity):
    """Calendrier de l'école (congés, journées pédagogiques, réunions…)."""

    def _events(self) -> list[CalendarEvent]:
        data = self.coordinator.data
        return [_school_event(ev) for ev in (data.evenements or [])] if data else []

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        upcoming = [e for e in self._events() if _bounds(e)[1] > now]
        return min(upcoming, key=lambda e: _bounds(e)[0]) if upcoming else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        events = []
        for event in self._events():
            start, end = _bounds(event)
            if start < end_date and end > start_date:
                events.append(event)
        return events


def _home_event(periode: PeriodeMaison) -> CalendarEvent:
    if periode.toute_la_journee:
        start: date | datetime = periode.debut
        end: date | datetime = periode.fin
    else:
        tz = dt_util.get_default_time_zone()
        start = periode.debut.replace(tzinfo=tz)  # type: ignore[call-arg]
        end = periode.fin.replace(tzinfo=tz)  # type: ignore[call-arg]
    return CalendarEvent(
        start=start,
        end=end,
        summary=periode.titre,
        description="\n".join(periode.raisons) or None,
        uid=periode.uid,
    )


class EcoleEnLigneHomeDaysCalendar(EcoleEnLigneEntity, CalendarEntity):
    """Jours sans école de l'enfant : week-ends, congés, jours fériés, journées
    pédagogiques, d'après le calendrier de l'école. Allumé pendant ces jours."""

    def _periodes(self, debut: date, fin: date) -> list[PeriodeMaison] | None:
        data = self.coordinator.data
        if not data or data.evenements is None:
            return None
        return periodes_a_la_maison(data.evenements, debut - _MARGE, fin + _MARGE)

    @property
    def available(self) -> bool:
        data = self.coordinator.data
        return super().available and data is not None and data.evenements is not None

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        today = now.date()
        naive_now = now.replace(tzinfo=None)
        for periode in self._periodes(today, today + timedelta(days=366)) or []:
            if periode.bornes()[1] > naive_now:
                return _home_event(periode)
        return None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        periodes = self._periodes(
            dt_util.as_local(start_date).date(), dt_util.as_local(end_date).date()
        )
        events = []
        for periode in periodes or []:
            event = _home_event(periode)
            start, end = _bounds(event)
            if start < end_date and end > start_date:
                events.append(event)
        return events


def _to_event(item: JournalItem) -> CalendarEvent:
    description = item.detail
    if item.professeur:
        description = f"{description}\n\n{item.professeur}".strip()
    return CalendarEvent(
        start=item.jour,
        end=item.jour + timedelta(days=1),
        summary=f"{item.categorie} – {item.matiere} : {item.titre}",
        description=description,
        uid=item.uid,
    )


class EcoleEnLigneJournalCalendar(EcoleEnLigneEntity, CalendarEntity):
    """Devoirs, évaluations et communications des 30 prochains jours."""

    def _items(self) -> list[JournalItem]:
        data = self.child_data
        return list(data.journal or []) if data else []

    @property
    def event(self) -> CalendarEvent | None:
        today = dt_util.now().date()
        upcoming = [item for item in self._items() if item.jour >= today]
        return _to_event(upcoming[0]) if upcoming else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        events = []
        for item in self._items():
            day_start = dt_util.start_of_local_day(item.jour)
            if day_start < end_date and day_start + timedelta(days=1) > start_date:
                events.append(_to_event(item))
        return events
