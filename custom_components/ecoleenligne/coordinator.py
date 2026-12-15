"""Coordinateur : lecture périodique du portail et détection des nouveautés."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ChildData, EcoleEnLigneClient, EcoleEnLigneError, InvalidAuth, PortalData
from .const import (
    DOMAIN,
    EVENT_NOUVEAU_DEVOIR,
    EVENT_NOUVEAU_DOCUMENT,
    EVENT_NOUVEAU_MESSAGE,
    EVENT_NOUVEAU_RESULTAT,
    EVENT_NOUVEL_EVENEMENT,
    EVENT_NOUVELLE_ABSENCE,
    EVENT_NOUVELLE_COMMUNICATION,
    EVENT_NOUVELLE_COTE,
    EVENT_NOUVELLE_EVALUATION,
    EVENT_NOUVELLE_NOTE_BULLETIN,
    MAX_SEEN,
    RETRY_INTERVAL,
    STORAGE_VERSION,
    UPDATE_INTERVAL,
)
from .parsing import TYPE_A_FAIRE, TYPE_COMMUNICATION, TYPE_EVALUATION, make_uid

_LOGGER = logging.getLogger(__name__)

EcoleEnLigneConfigEntry = ConfigEntry["EcoleEnLigneCoordinator"]

_JOURNAL_EVENTS = {
    TYPE_EVALUATION: EVENT_NOUVELLE_EVALUATION,
    TYPE_A_FAIRE: EVENT_NOUVEAU_DEVOIR,
    TYPE_COMMUNICATION: EVENT_NOUVELLE_COMMUNICATION,
}


class EcoleEnLigneCoordinator(DataUpdateCoordinator[PortalData]):
    """Lit le portail toutes les heures et émet un événement par nouveauté."""

    config_entry: EcoleEnLigneConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: EcoleEnLigneConfigEntry, client: EcoleEnLigneClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self._store: Store[dict[str, list[str]]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.vus"
        )
        self._seen: dict[str, list[str]] = {}

    async def async_load_seen(self) -> None:
        self._seen = await self._store.async_load() or {}

    def _next_retry_interval(self) -> timedelta:
        """Délai avant le prochain essai après un échec : 5, 10, 20, 40 min puis 60."""
        current = self.update_interval or UPDATE_INTERVAL
        if current >= UPDATE_INTERVAL:
            return RETRY_INTERVAL
        return min(current * 2, UPDATE_INTERVAL)

    async def _async_update_data(self) -> PortalData:
        # En cas d'échec, quel qu'il soit, le prochain essai arrive plus tôt ;
        # l'intervalle normal est rétabli dès qu'une lecture réussit.
        retry = self._next_retry_interval()
        self.update_interval = retry
        try:
            data = await self.client.fetch_all(dt_util.now().date(), self.data)
        except InvalidAuth as err:
            self.update_interval = UPDATE_INTERVAL
            raise ConfigEntryAuthFailed(str(err)) from err
        except EcoleEnLigneError as err:
            raise UpdateFailed(
                f"{err} (nouvel essai dans {int(retry.total_seconds() // 60)} min)"
            ) from err
        self.update_interval = UPDATE_INTERVAL
        await self._process_new_items(data)
        return data

    @staticmethod
    def _collect(
        child_data: ChildData,
    ) -> Iterator[tuple[str, list[tuple[str, str, dict[str, Any]]] | None]]:
        """Pour chaque rubrique : (clé, [(uid, événement, données)]) ou None si inconnue."""
        child = child_data.child
        base = {"enfant": child.prenom, "child_id": child.id, "classe": child.classe}
        journal = child_data.journal
        yield (
            f"{child.id}_journal",
            None
            if journal is None
            else [
                (item.uid, _JOURNAL_EVENTS[item.type], base | item.as_dict())
                for item in journal
                if item.type in _JOURNAL_EVENTS
            ],
        )
        grades = child_data.grades
        yield (
            f"{child.id}_cotes",
            None
            if grades is None
            else [
                (grade.uid, EVENT_NOUVELLE_COTE, base | grade.as_dict())
                for grade in grades
                if grade.cote
            ],
        )
        absences = child_data.absences
        yield (
            f"{child.id}_absences",
            None
            if absences is None
            else [(a.uid, EVENT_NOUVELLE_ABSENCE, base | a.as_dict()) for a in absences],
        )
        travaux = child_data.travaux
        yield (
            f"{child.id}_travaux",
            None
            if travaux is None
            else [
                (t.uid, EVENT_NOUVEAU_RESULTAT, base | t.as_dict())
                for t in travaux
                if t.niveau or t.cote
            ],
        )
        tdb = child_data.tableau_de_bord
        bulletin = tdb.bulletin if tdb else None
        yield (
            f"{child.id}_bulletin",
            None
            if bulletin is None
            else [
                (
                    make_uid(child.id, "bulletin", ligne.matiere, ligne.professeur, periode, note),
                    EVENT_NOUVELLE_NOTE_BULLETIN,
                    base
                    | {"matiere": ligne.matiere, "professeur": ligne.professeur, "periode": periode, "note": note},
                )
                for ligne in bulletin.lignes
                for periode, note in ligne.notes
                if note
            ],
        )
        documents = child_data.documents
        yield (
            f"{child.id}_documents",
            None
            if documents is None
            else [(d.uid, EVENT_NOUVEAU_DOCUMENT, base | d.as_dict()) for d in documents],
        )

    @staticmethod
    def _collect_account(
        data: PortalData,
    ) -> Iterator[tuple[str, list[tuple[str, str, dict[str, Any]]] | None]]:
        yield (
            "compte_messages",
            None
            if data.messages is None
            else [(m.uid, EVENT_NOUVEAU_MESSAGE, m.as_dict()) for m in data.messages],
        )
        yield (
            "compte_evenements",
            None
            if data.evenements is None
            else [(e.uid, EVENT_NOUVEL_EVENEMENT, e.as_dict()) for e in data.evenements],
        )

    async def _process_new_items(self, data: PortalData) -> None:
        changed = False
        groups = [self._collect(child_data) for child_data in data.children.values()]
        groups.append(self._collect_account(data))
        for group in groups:
            for key, items in group:
                if items is None:
                    continue  # rubrique non lue : on ne touche pas à l'historique
                first_time = key not in self._seen
                known = set(self._seen.get(key, []))
                new = [item for item in items if item[0] not in known]
                if not new and not first_time:
                    continue
                if not first_time:
                    for _, event_type, payload in new:
                        self.hass.bus.async_fire(event_type, payload)
                    _LOGGER.debug("%s : %d nouveauté(s)", key, len(new))
                self._seen[key] = (self._seen.get(key, []) + [uid for uid, _, _ in new])[
                    -MAX_SEEN:
                ]
                changed = True
        if changed:
            await self._store.async_save(self._seen)
