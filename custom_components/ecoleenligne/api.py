"""Client du portail Ecole En Ligne (eConcept).

Lecture seule, à une exception près : sign_journal(), appelée uniquement
quand l'utilisateur appuie sur le bouton de signature dans Home Assistant.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
import logging
import time
from typing import Any, TypeVar
from urllib.parse import urljoin

import aiohttp

from .parsing import (
    Absence,
    Bulletin,
    Child,
    Document,
    Dossier,
    Evenement,
    Grade,
    InvalidResponse,
    JournalItem,
    Message,
    Signature,
    Travail,
    Unite,
    iso_week,
    load_json,
    mois_label,
    parse_absences,
    parse_badges,
    parse_bulletin,
    parse_children,
    parse_classe,
    parse_cloud_documents,
    parse_cloud_folders,
    parse_comportement,
    parse_evenements,
    parse_grades,
    parse_html,
    parse_journal,
    parse_messages,
    parse_parent_id,
    parse_sign_result,
    parse_signature,
    parse_suivi_matieres,
    parse_travaux,
    parse_unites,
    school_year_months,
)

_LOGGER = logging.getLogger(__name__)
_T = TypeVar("_T")

LOGIN_PATH = "membres/login.php"
TIMEOUT = aiohttp.ClientTimeout(total=30)
JOURNAL_DAYS = 30
# Rubriques qui changent peu : relues moins souvent que toutes les heures.
TABLEAU_DE_BORD_INTERVAL = 6 * 3600
SUIVI_INTERVAL = 6 * 3600
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; HomeAssistant-EcoleEnLigne/0.4)",
    "Accept-Language": "fr-BE,fr;q=0.9",
}


class EcoleEnLigneError(Exception):
    """Erreur générique du portail."""


class CannotConnect(EcoleEnLigneError):
    """Portail injoignable ou en erreur."""


class InvalidAuth(EcoleEnLigneError):
    """Identifiants refusés."""


@dataclass
class ChildData:
    """Données d'un enfant. None = pas encore pu être lu."""

    child: Child
    journal: list[JournalItem] | None = None
    grades: list[Grade] | None = None
    absences: list[Absence] | None = None
    comportements: int | None = None
    signature_semaine: Signature | None = None
    signature_semaine_precedente: Signature | None = None
    tableau_de_bord: TableauDeBord | None = None
    travaux: list[Travail] | None = None
    documents: list[Document] | None = None


@dataclass
class TableauDeBord:
    bulletin: Bulletin | None
    unites: list[Unite]


@dataclass
class PortalData:
    children: dict[str, ChildData] = field(default_factory=dict)
    badges: dict[str, int] = field(default_factory=dict)
    messages: list[Message] | None = None
    evenements: list[Evenement] | None = None


class EcoleEnLigneClient:
    """Accès au portail avec une session à cookies (une par entrée)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        base_url: str,
        etp: str,
        username: str,
        password: str,
    ) -> None:
        self._session = session
        self._base = base_url
        self._etp = etp
        self._username = username
        self._password = password
        self._logged_in = False
        self._classes: dict[str, str] = {}
        self._parent_id: str | None = None
        self._absences_cache: dict[tuple[str, int, int], list[Absence]] = {}
        # Caches des rubriques lentes : clé -> (horodatage monotone, valeur).
        self._tdb_cache: dict[str, tuple[float, TableauDeBord]] = {}
        self._travaux_cache: dict[tuple[str, str], tuple[float, list[Travail]]] = {}
        self._dossiers_cache: dict[tuple[str, str, str], tuple[int, list[Document]]] = {}
        self._evenements_cache: tuple[float, list[Evenement]] | None = None
        self._evenements_badge: int | None = None

    @property
    def home_url(self) -> str:
        return urljoin(self._base, f"home.php?action=view&opt=-1&id=-1&etp={self._etp}")

    def _home_params(self) -> dict[str, str]:
        return {"action": "view", "opt": "-1", "id": "-1", "order": "desc", "etp": self._etp}

    async def _raw(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        data: dict[str, str] | None = None,
        referer: str | None = None,
    ) -> tuple[str, str, int]:
        headers = dict(HEADERS)
        if referer:
            headers["Referer"] = referer
        try:
            async with self._session.request(
                method,
                urljoin(self._base, path),
                params=params,
                data=data,
                headers=headers,
                timeout=TIMEOUT,
            ) as resp:
                text = await resp.text(errors="replace")
                return text, str(resp.url), resp.status
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CannotConnect(f"{path} : {err}") from err

    async def login(self) -> str:
        """Ouvre une session et retourne la page d'accueil."""
        self._logged_in = False
        params = {
            "action": "login",
            "opt": "2",
            "id": "1",
            "order": "desc",
            "language_init": "fr",
            "msg": "",
            "etp": self._etp,
        }
        login_url = urljoin(self._base, LOGIN_PATH)
        _, _, status = await self._raw("GET", LOGIN_PATH, params=params)
        if status >= 400:
            raise CannotConnect(f"Page de connexion : HTTP {status}")
        await self._raw(
            "POST",
            LOGIN_PATH,
            params=params,
            data={"action": "send", "login": self._username, "password": self._password},
            referer=login_url,
        )
        text, final_url, status = await self._raw("GET", "home.php", params=self._home_params())
        if status >= 400:
            raise CannotConnect(f"Accueil : HTTP {status}")
        if LOGIN_PATH in final_url or "logout.php" not in text:
            raise InvalidAuth("Identifiants refusés par le portail")
        self._logged_in = True
        _LOGGER.debug("Session ouverte sur %s", self._base)
        return text

    async def _get(self, path: str, params: dict[str, str]) -> str:
        for _ in range(2):
            if not self._logged_in:
                await self.login()
            text, final_url, status = await self._raw("GET", path, params=params)
            if LOGIN_PATH in final_url:
                self._logged_in = False
                continue
            if status >= 400:
                raise CannotConnect(f"{path} : HTTP {status}")
            return text
        raise EcoleEnLigneError(f"{path} : session refusée après reconnexion")

    async def _json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str],
        data: dict[str, str] | None = None,
        retry_on_invalid: bool = True,
    ) -> Any:
        """Appel JSON. Reconnexion si la session a expiré.

        retry_on_invalid=False pour les écritures : une réponse illisible ne doit
        pas provoquer un second envoi (seule une redirection vers la page de
        connexion, qui prouve que rien n'a été traité, autorise un nouvel essai).
        """
        last_error: Exception | None = None
        for _ in range(2):
            if not self._logged_in:
                await self.login()
            text, final_url, status = await self._raw(method, path, params=params, data=data)
            if status >= 400:
                raise CannotConnect(f"{path} : HTTP {status}")
            if LOGIN_PATH in final_url:
                self._logged_in = False
                continue
            try:
                return load_json(text)
            except InvalidResponse as err:
                # Souvent une page HTML de session expirée : on se reconnecte une fois.
                if not retry_on_invalid:
                    raise EcoleEnLigneError(f"{path} : réponse inattendue ({err})") from err
                last_error = err
                self._logged_in = False
        raise EcoleEnLigneError(f"{path} : réponse inattendue ({last_error})")

    # --- Données ---------------------------------------------------------

    async def _classe(self, child: Child) -> str:
        if child.classe:
            return child.classe
        if child.id not in self._classes:
            page = await self._get(
                "addons/agenda/parents.php",
                {"action": "view", "opt": "-1", "id": "-1", "item": "-1", "order": "asc", "etp": self._etp},
            )
            self._classes[child.id] = parse_classe(page)
        return self._classes[child.id]

    async def _parent(self) -> str:
        """Identifiant du compte parent (attribut data-parent du journal de classe)."""
        if not self._parent_id:
            page = await self._get(
                "addons/agenda/parents.php",
                {"action": "view", "opt": "-1", "id": "-1", "item": "-1", "order": "asc", "etp": self._etp},
            )
            self._parent_id = parse_parent_id(page)
            if not self._parent_id:
                raise EcoleEnLigneError("Identifiant du parent introuvable")
        return self._parent_id

    async def get_signature(self, child: Child, semaine: int) -> Signature:
        data = await self._json(
            "POST",
            "addons/agenda/agenda_eleve_request.php",
            params={"action": "get_check", "etp": self._etp},
            data={"child_id": child.id, "id_parent": await self._parent(), "num_semaine": str(semaine)},
        )
        return parse_signature(data, semaine)

    async def sign_journal(self, child: Child, semaine: int, today: date) -> Signature:
        """Signe le journal de classe d'une semaine (comme la case à cocher du portail).

        Seules la semaine en cours et la précédente sont acceptées.
        """
        allowed = {iso_week(today), iso_week(today - timedelta(days=7))}
        if semaine not in allowed:
            raise EcoleEnLigneError(f"Semaine {semaine} : seules les semaines {sorted(allowed)} peuvent être signées")
        data = await self._json(
            "POST",
            "addons/agenda/agenda_eleve_request.php",
            params={"action": "post_check", "etp": self._etp},
            data={"child_id": child.id, "id_parent": await self._parent(), "num_semaine": str(semaine)},
            retry_on_invalid=False,
        )
        try:
            return parse_sign_result(data, semaine)
        except InvalidResponse as err:
            raise EcoleEnLigneError(str(err)) from err

    async def get_journal(self, child: Child, start: date) -> list[JournalItem]:
        data = await self._json(
            "POST",
            "addons/agenda/agenda_request.php",
            params={"action": "get", "etp": self._etp},
            data={
                "date": start.isoformat(),
                "child_id": child.id,
                "classe": await self._classe(child),
                "nb_jours": str(JOURNAL_DAYS),
            },
        )
        return parse_journal(data, child.id)

    async def get_grades(self, child: Child) -> list[Grade]:
        data = await self._json(
            "POST",
            "addons/gestion-eleves/cahier_cote_request.php",
            params={"action": "get", "etp": self._etp},
            data={"child_id": child.id},
        )
        return parse_grades(data, child.id)

    async def get_absences(self, child: Child, today: date) -> list[Absence]:
        months = school_year_months(today)
        recent = set(months[-2:])
        absences: list[Absence] = []
        for year, month in months:
            key = (child.id, year, month)
            if key not in self._absences_cache or (year, month) in recent:
                data = await self._json(
                    "GET",
                    "addons/gestion-eleves/ajax_absences.php",
                    params={"mois": mois_label(year, month), "etp": self._etp},
                )
                self._absences_cache[key] = parse_absences(data, child.id)
            absences.extend(self._absences_cache[key])
        return absences

    async def get_comportements(self, child: Child) -> int:
        data = await self._json(
            "POST",
            "addons/agenda/rapport_request.php",
            params={"action": "count", "etp": self._etp},
            data={"child_id": child.id},
        )
        return parse_comportement(data)

    @staticmethod
    async def _parse(func: Callable[..., _T], *args: Any) -> _T:
        """Analyse HTML hors de la boucle d'événements (pages de plusieurs centaines de Ko)."""
        return await asyncio.get_running_loop().run_in_executor(None, func, *args)

    @staticmethod
    def _analyse_tableau_de_bord(page: str, child_id: str) -> TableauDeBord:
        root = parse_html(page)
        return TableauDeBord(bulletin=parse_bulletin(root), unites=parse_unites(root, child_id))

    async def get_tableau_de_bord(self, child: Child) -> TableauDeBord:
        cached = self._tdb_cache.get(child.id)
        if cached and time.monotonic() - cached[0] < TABLEAU_DE_BORD_INTERVAL:
            return cached[1]
        page = await self._get(
            "addons/gestion-eleves/tableau_bord.php",
            {"action": "tdb", "opt": "-1", "id": "-1", "item": "-1", "order": "asc", "etp": self._etp},
        )
        tdb = await self._parse(self._analyse_tableau_de_bord, page, child.id)
        if tdb.bulletin is None and not tdb.unites:
            raise EcoleEnLigneError("Tableau de bord : structure non reconnue")
        self._tdb_cache[child.id] = (time.monotonic(), tdb)
        return tdb

    async def get_travaux(self, child: Child) -> list[Travail]:
        """Suivi des progrès : la liste des matières à chaque mise à jour, les travaux
        d'une matière toutes les 6 h, ou tout de suite si le portail la marque « nouveau »."""
        data = await self._json(
            "POST",
            "addons/gestion-eleves/suivi_parent_request.php",
            params={"action": "get_matiere", "etp": self._etp},
            data={"child_id": child.id},
        )
        travaux: list[Travail] = []
        classe = await self._classe(child)
        for id_matiere, libelle, nouveau in parse_suivi_matieres(data):
            key = (child.id, id_matiere)
            cached = self._travaux_cache.get(key)
            if nouveau or not cached or time.monotonic() - cached[0] >= SUIVI_INTERVAL:
                reponse = await self._json(
                    "POST",
                    "addons/gestion-eleves/suivi_parent_request.php",
                    params={"action": "get_travaux", "etp": self._etp},
                    data={"child_id": child.id, "classe": classe, "id_matiere": id_matiere},
                )
                cached = (time.monotonic(), parse_travaux(reponse, child.id, libelle))
                self._travaux_cache[key] = cached
            travaux.extend(cached[1])
        return sorted(travaux, key=lambda t: (t.partage_le is None, t.partage_le), reverse=False)

    async def get_documents(self, child: Child) -> list[Document]:
        """Espace de travail : un dossier n'est relu que si son nombre de documents change."""
        racine = await self._get(
            "addons/cloud/index.php",
            {"action": "liste", "opt": "-1", "id": "-1", "order": "asc", "etp": self._etp},
        )
        dossiers: list[Dossier] = await self._parse(lambda p: parse_cloud_folders(parse_html(p)), racine)
        documents: list[Document] = []
        for dossier in dossiers:
            key = (child.id, dossier.opt, dossier.id)
            cached = self._dossiers_cache.get(key)
            if cached is None or cached[0] != dossier.nombre:
                page = await self._get(
                    "addons/cloud/index.php",
                    {"action": "liste", "opt": dossier.opt, "id": dossier.id, "order": "asc", "etp": self._etp},
                )
                docs = await self._parse(
                    lambda p, d=dossier: parse_cloud_documents(parse_html(p), child.id, d, self._base), page
                )
                cached = (dossier.nombre, docs)
                self._dossiers_cache[key] = cached
            documents.extend(cached[1])
        return documents

    async def get_evenements(self, badge: int | None) -> list[Evenement]:
        """Calendrier de l'école : relu toutes les 6 h, ou quand le badge du menu change."""
        cached = self._evenements_cache
        if (
            cached is None
            or time.monotonic() - cached[0] >= TABLEAU_DE_BORD_INTERVAL
            or badge != self._evenements_badge
        ):
            data = await self._json(
                "GET",
                "addons/calendrier/event_agenda.php",
                params={"action": "liste", "opt": "-1", "id": "-1", "etp": self._etp},
            )
            cached = (time.monotonic(), parse_evenements(data))
            self._evenements_cache = cached
            self._evenements_badge = badge
        return cached[1]

    async def get_messages(self) -> list[Message]:
        """Boîte de réception (liste seulement : aucun message n'est ouvert)."""
        page = await self._get(
            "addons/messagerie/index.php",
            {"action": "input", "opt": "-1", "id": "-1", "order": "desc", "etp": self._etp},
        )
        return await self._parse(lambda p: parse_messages(parse_html(p)), page)

    async def _safe(self, what: str, coro: Awaitable[_T], fallback: _T) -> _T:
        try:
            return await coro
        except InvalidAuth:
            raise
        except (EcoleEnLigneError, InvalidResponse) as err:
            _LOGGER.warning("Ecole En Ligne : lecture « %s » impossible : %s", what, err)
            return fallback

    async def fetch_all(self, today: date, previous: PortalData | None) -> PortalData:
        """Lit toutes les rubriques. Une rubrique en échec garde sa valeur précédente."""
        home = await self._get("home.php", self._home_params())
        children = parse_children(home)
        if not children:
            raise EcoleEnLigneError("Aucun enfant trouvé sur la page d'accueil")
        badges = parse_badges(home)
        result = PortalData(
            badges=badges,
            messages=await self._safe(
                "messagerie", self.get_messages(), previous.messages if previous else None
            ),
            evenements=await self._safe(
                "calendrier de l'école",
                self.get_evenements(badges.get("calendrier")),
                previous.evenements if previous else None,
            ),
        )
        for child in children:
            prev = previous.children.get(child.id) if previous else None
            if len(children) > 1:
                # Les absences dépendent de l'enfant sélectionné dans la session.
                await self._get(
                    "home.php",
                    {"action": "select", "opt": child.opt, "id": child.id, "order": "desc", "etp": self._etp},
                )
            result.children[child.id] = ChildData(
                child=child,
                journal=await self._safe(
                    "journal de classe", self.get_journal(child, today), prev.journal if prev else None
                ),
                grades=await self._safe(
                    "cahier de cotes", self.get_grades(child), prev.grades if prev else None
                ),
                absences=await self._safe(
                    "absences", self.get_absences(child, today), prev.absences if prev else None
                ),
                comportements=await self._safe(
                    "comportement", self.get_comportements(child), prev.comportements if prev else None
                ),
                signature_semaine=await self._safe(
                    "signature (semaine en cours)",
                    self.get_signature(child, iso_week(today)),
                    prev.signature_semaine if prev else None,
                ),
                signature_semaine_precedente=await self._safe(
                    "signature (semaine précédente)",
                    self.get_signature(child, iso_week(today - timedelta(days=7))),
                    prev.signature_semaine_precedente if prev else None,
                ),
                tableau_de_bord=await self._safe(
                    "tableau de bord", self.get_tableau_de_bord(child), prev.tableau_de_bord if prev else None
                ),
                travaux=await self._safe(
                    "suivi des progrès", self.get_travaux(child), prev.travaux if prev else None
                ),
                documents=await self._safe(
                    "espace de travail", self.get_documents(child), prev.documents if prev else None
                ),
            )
        return result
