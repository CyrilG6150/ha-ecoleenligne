"""Analyse des réponses du portail Ecole En Ligne (eConcept).

Ce module n'a aucune dépendance externe : il peut être testé seul.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import hashlib
import html
from html.parser import HTMLParser
import json
import re
from typing import Any
import unicodedata
from urllib.parse import parse_qs, urlsplit

MOIS_FR = (
    "Janvier",
    "Février",
    "Mars",
    "Avril",
    "Mai",
    "Juin",
    "Juillet",
    "Août",
    "Septembre",
    "Octobre",
    "Novembre",
    "Décembre",
)

# Types d'éléments du journal de classe (d'après jdc.js du portail).
TYPE_EVALUATION = 1
TYPE_A_FAIRE = 2
TYPE_COMMUNICATION = 3

_CHILD_RE = re.compile(
    r"""lien_enfant\(\s*(\d+)\s*,\s*(\d+)\s*\)[^>]*>(.*?)</a>""", re.S
)
_ANCHOR_RE = re.compile(r"""<a\s[^>]*href=["']([^"']*)["'][^>]*>(.*?)</a>""", re.S | re.I)
_BADGE_RE = re.compile(
    r"""<(?:span|small)[^>]*class=["'][^"']*\blabel\b[^"']*["'][^>]*>\s*(\d+)\s*</""",
    re.S | re.I,
)
_CLASSE_RE = re.compile(r"""data-classe=["']([^"']*)["']""")
_PARENT_RE = re.compile(r"""data-parent=["'](\d+)["']""")
_TAG_RE = re.compile(r"<[^>]+>")
_VERSION_RE = re.compile(r"V\d[\w.-]*")

BADGES = {
    "messagerie/index.php": "messages",
    "frais/index.php": "frais",
    "calendrier/index.php": "calendrier",
}


class InvalidResponse(ValueError):
    """La réponse du portail n'a pas le format attendu."""


@dataclass(frozen=True)
class Child:
    """Un enfant rattaché au compte parent."""

    id: str
    opt: str
    label: str
    prenom: str
    classe: str


@dataclass(frozen=True)
class JournalItem:
    """Un élément du journal de classe (devoir, évaluation, communication)."""

    uid: str
    jour: date
    type: int
    evaluation: int
    matiere: str
    professeur: str
    titre: str
    detail: str
    points: str

    @property
    def categorie(self) -> str:
        """Libellé de la catégorie, comme sur le portail."""
        if self.type == TYPE_EVALUATION:
            return {1: "Évaluation sommative", 2: "Évaluation formative"}.get(
                self.evaluation, "Évaluation informelle"
            )
        if self.type == TYPE_A_FAIRE:
            return "À faire"
        if self.type == TYPE_COMMUNICATION:
            return "Communication"
        return "Autre"

    def as_dict(self) -> dict[str, Any]:
        """Représentation compacte pour les attributs et les événements."""
        return {
            "date": self.jour.isoformat(),
            "categorie": self.categorie,
            "matiere": self.matiere,
            "titre": self.titre,
            "detail": self.detail[:300],
            "professeur": self.professeur,
        }


@dataclass(frozen=True)
class Grade:
    """Une cote du cahier de cotes."""

    uid: str
    matiere: str
    professeur: str
    jour: date | None
    titre: str
    cote: str
    max_cote: str
    type_travail: str
    type_evaluation: str
    remarque: str

    @property
    def valeur(self) -> float | None:
        return to_float(self.cote)

    @property
    def maximum(self) -> float | None:
        return to_float(self.max_cote)

    @property
    def pourcentage(self) -> float | None:
        if self.valeur is None or not self.maximum:
            return None
        return round(self.valeur / self.maximum * 100, 1)

    @property
    def affichage(self) -> str:
        return f"{self.cote}/{self.max_cote}" if self.max_cote else self.cote

    def as_dict(self) -> dict[str, Any]:
        return {
            "date": self.jour.isoformat() if self.jour else None,
            "matiere": self.matiere,
            "titre": self.titre,
            "cote": self.cote,
            "max_cote": self.max_cote,
            "pourcentage": self.pourcentage,
            "type_evaluation": self.type_evaluation,
            "remarque": self.remarque[:300],
        }


@dataclass(frozen=True)
class Absence:
    """Une journée d'absence."""

    uid: str
    jour: date | None
    libelle_jour: str
    type: str
    periodes: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "date": self.jour.isoformat() if self.jour else self.libelle_jour,
            "type": self.type,
            "periodes": list(self.periodes),
        }


@dataclass(frozen=True)
class Signature:
    """Signature parentale du journal de classe pour une semaine ISO."""

    semaine: int
    signe: bool
    signe_le: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "semaine": self.semaine,
            "signe": self.signe,
            "signe_le": self.signe_le.isoformat() if self.signe_le else None,
        }


def make_uid(*parts: Any) -> str:
    """Identifiant stable construit à partir du contenu."""
    raw = "|".join(str(p) for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def clean(value: Any) -> str:
    """Texte nettoyé (entités HTML décodées, espaces superflus retirés)."""
    if value is None:
        return ""
    return html.unescape(str(value)).replace("\r\n", "\n").strip()


def strip_tags(value: str) -> str:
    return " ".join(html.unescape(_TAG_RE.sub(" ", value)).split())


def to_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def to_float(value: Any) -> float | None:
    try:
        return float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def parse_date(value: Any) -> date | None:
    text = clean(value)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def load_json(text: str) -> Any:
    """Décode une réponse JSON du portail (souvent précédée de lignes vides)."""
    stripped = text.lstrip("﻿").strip()
    if not stripped or stripped[0] not in "[{":
        raise InvalidResponse("Réponse non JSON")
    try:
        return json.loads(stripped)
    except json.JSONDecodeError as err:
        raise InvalidResponse(str(err)) from err


def parse_portal_url(url: str) -> tuple[str, str | None]:
    """Retourne (adresse de base avec la version, code école etp éventuel)."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("Adresse invalide")
    version = next(
        (seg for seg in parts.path.split("/") if _VERSION_RE.fullmatch(seg)), None
    )
    if version is None:
        raise ValueError("Chemin de version introuvable (ex. /V01234-56a/)")
    etp = parse_qs(parts.query).get("etp", [None])[0]
    return f"{parts.scheme}://{parts.netloc}/{version}/", etp


def parse_children(page: str) -> list[Child]:
    """Liste des enfants depuis la page d'accueil (liens lien_enfant)."""
    children: dict[str, Child] = {}
    for child_id, opt, inner in _CHILD_RE.findall(page):
        if child_id in children:
            continue
        label = strip_tags(inner)
        tokens = label.split()
        classe = tokens[-1] if tokens and re.search(r"\d", tokens[-1]) else ""
        noms = tokens[:-1] if classe else tokens
        prenom = " ".join(t for t in noms if not t.isupper()) or label or child_id
        children[child_id] = Child(child_id, opt, label, prenom, classe)
    return list(children.values())


def parse_parent_id(page: str) -> str:
    match = _PARENT_RE.search(page)
    return match.group(1) if match else ""


def parse_datetime(value: Any) -> datetime | None:
    text = clean(value)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def parse_signature(data: Any, semaine: int) -> Signature:
    """Réponse de agenda_eleve_request.php?action=get_check."""
    if not isinstance(data, dict) or "signed" not in data:
        raise InvalidResponse("Signature : champ signed absent")
    return Signature(
        semaine=semaine,
        signe=bool(data.get("signed")),
        signe_le=parse_datetime(data.get("date_time_check")),
    )


def parse_sign_result(data: Any, semaine: int) -> Signature:
    """Réponse de agenda_eleve_request.php?action=post_check."""
    if not isinstance(data, dict) or not data.get("success"):
        message = clean(data.get("message")) if isinstance(data, dict) else ""
        raise InvalidResponse(message or "Signature refusée par le portail")
    return Signature(semaine, True, parse_datetime(data.get("date_time_check")))


def iso_week(day: date) -> int:
    return day.isocalendar()[1]


def parse_classe(page: str) -> str:
    match = _CLASSE_RE.search(page)
    return match.group(1) if match else ""


def parse_badges(page: str) -> dict[str, int]:
    """Compteurs du menu (messages non lus, frais impayés, calendrier)."""
    badges: dict[str, int] = {}
    for href, inner in _ANCHOR_RE.findall(page):
        for fragment, key in BADGES.items():
            if fragment in href and key not in badges:
                match = _BADGE_RE.search(inner)
                if match:
                    badges[key] = int(match.group(1))
    return badges


def parse_journal(data: Any, child_id: str) -> list[JournalItem]:
    """Réponse de agenda_request.php?action=get."""
    if not isinstance(data, dict):
        raise InvalidResponse("Journal : objet attendu")
    result = data.get("result") or {}
    if not isinstance(result, dict):
        return []
    items: dict[str, JournalItem] = {}
    for day, entries in result.items():
        jour = parse_date(day)
        if jour is None or not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            matiere = clean(entry.get("matiere"))
            titre = clean(entry.get("titre"))
            detail = clean(entry.get("detail"))
            uid = make_uid(child_id, jour, matiere, titre, detail, entry.get("type"))
            items.setdefault(
                uid,
                JournalItem(
                    uid=uid,
                    jour=jour,
                    type=to_int(entry.get("type")),
                    evaluation=to_int(entry.get("evaluation")),
                    matiere=matiere,
                    professeur=clean(entry.get("nom_professeur")),
                    titre=titre,
                    detail=detail,
                    points=clean(entry.get("cote")),
                ),
            )
    return sorted(items.values(), key=lambda i: (i.jour, i.matiere, i.titre))


def parse_grades(data: Any, child_id: str) -> list[Grade]:
    """Réponse de cahier_cote_request.php?action=get."""
    if not isinstance(data, dict):
        raise InvalidResponse("Cotes : objet attendu")
    if data.get("success") is False:
        raise InvalidResponse(clean(data.get("message")) or "Cotes : échec")
    matieres = data.get("data") or {}
    if not isinstance(matieres, dict):
        return []
    grades: dict[str, Grade] = {}
    for matiere, bloc in matieres.items():
        if not isinstance(bloc, dict):
            continue
        professeur = clean(bloc.get("prof"))
        for ev in bloc.get("evaluations") or []:
            if not isinstance(ev, dict):
                continue
            jour = parse_date(ev.get("date"))
            titre = clean(ev.get("titre"))
            cote = clean(ev.get("cote"))
            uid = make_uid(child_id, matiere, jour, titre, cote)
            grades.setdefault(
                uid,
                Grade(
                    uid=uid,
                    matiere=clean(matiere),
                    professeur=professeur,
                    jour=jour,
                    titre=titre,
                    cote=cote,
                    max_cote=clean(ev.get("max_cote")),
                    type_travail=clean(ev.get("type_travail")),
                    type_evaluation=clean(ev.get("type_evaluation")),
                    remarque=clean(ev.get("remarque")),
                ),
            )
    return sorted(grades.values(), key=lambda g: (g.jour or date.min, g.matiere))


def parse_absences(data: Any, child_id: str) -> list[Absence]:
    """Réponse de ajax_absences.php (un mois)."""
    if not isinstance(data, dict):
        raise InvalidResponse("Absences : objet attendu")
    absences = []
    for item in data.get("absences") or []:
        if not isinstance(item, dict):
            continue
        periodes = sorted(
            (p for p in item.get("periodes") or [] if isinstance(p, dict)),
            key=lambda p: to_int(p.get("numero")),
        )
        labels = tuple(
            clean(p.get("label")) or f"Période {to_int(p.get('numero'))}"
            for p in periodes
        )
        stamp = clean(item.get("datetime_absence"))
        type_ = clean(item.get("type"))
        absences.append(
            Absence(
                uid=make_uid(child_id, stamp, type_, labels),
                jour=parse_date(stamp),
                libelle_jour=clean(item.get("jour")),
                type=type_,
                periodes=labels,
            )
        )
    return absences


def parse_comportement(data: Any) -> int:
    if not isinstance(data, dict) or "nbr_comport" not in data:
        raise InvalidResponse("Comportement : compteur absent")
    return to_int(data.get("nbr_comport"))


def mois_label(year: int, month: int) -> str:
    """Format attendu par ajax_absences.php, ex. « Octobre 2026 »."""
    return f"{MOIS_FR[month - 1]} {year}"


def school_year_months(today: date) -> list[tuple[int, int]]:
    """Mois de l'année scolaire en cours, de septembre au mois actuel."""
    start_year = today.year if today.month >= 9 else today.year - 1
    months = []
    year, month = start_year, 9
    while (year, month) <= (today.year, today.month):
        months.append((year, month))
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return months


def next_school_day(today: date) -> date:
    day = today + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


# --- Pages HTML : petit arbre DOM sans dépendance -------------------------

_VOID_TAGS = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()
)


class Node:
    """Élément HTML minimal (balise, attributs, enfants)."""

    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag: str, attrs: dict[str, str], parent: Node | None = None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.children: list[Node | str] = []
        self.parent = parent

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def text(self) -> str:
        parts: list[str] = []
        stack: list[Node | str] = [self]
        while stack:
            item = stack.pop()
            if isinstance(item, str):
                parts.append(item)
            else:
                stack.extend(reversed(item.children))
        return " ".join(" ".join(parts).split())

    def iter(self):
        stack: list[Node] = [self]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(reversed([c for c in node.children if isinstance(c, Node)]))

    def find_all(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> list[Node]:
        found = []
        for node in self.iter():
            if node is self:
                continue
            if tag and node.tag != tag:
                continue
            if cls and cls not in node.classes:
                continue
            if any(node.attrs.get(k) != v for k, v in attrs.items()):
                continue
            found.append(node)
        return found

    def find(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> Node | None:
        found = self.find_all(tag, cls, **attrs)
        return found[0] if found else None

    def child_elements(self) -> list[Node]:
        return [c for c in self.children if isinstance(c, Node)]


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {})
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k: v or "" for k, v in attrs}, self._stack[-1])
        self._stack[-1].children.append(node)
        if tag not in _VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k: v or "" for k, v in attrs}, self._stack[-1])
        self._stack[-1].children.append(node)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == tag:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        if data.strip():
            self._stack[-1].children.append(data)


def parse_html(page: str) -> Node:
    builder = _TreeBuilder()
    builder.feed(page)
    builder.close()
    return builder.root


# --- Tableau de bord (bulletin et unités d'apprentissage) -----------------

NIVEAUX = {"blue": "A", "green": "B", "yellow": "C", "orange": "D", "red": "D"}
NIVEAUX_LIBELLES = {
    "A": "Attendus atteints et dépassés",
    "B": "Attendus atteints, à consolider",
    "C": "Attendus en voie d'être atteints",
    "D": "Attendus non atteints",
}


@dataclass(frozen=True)
class BulletinLigne:
    """Une ligne du bulletin : une matière, un professeur, une note par période."""

    matiere: str
    professeur: str
    notes: tuple[tuple[str, str], ...]

    def note(self, periode: str) -> str:
        return dict(self.notes).get(periode, "")

    def as_dict(self) -> dict[str, Any]:
        return {"matiere": self.matiere, "professeur": self.professeur, "notes": dict(self.notes)}


@dataclass(frozen=True)
class Bulletin:
    periodes: tuple[str, ...]
    lignes: tuple[BulletinLigne, ...]

    @property
    def derniere_periode(self) -> str | None:
        """Dernière période qui contient au moins une note chiffrée."""
        for periode in reversed(self.periodes):
            if any(to_float(l.note(periode)) is not None for l in self.lignes):
                return periode
        return None

    def moyenne(self, periode: str | None) -> float | None:
        if periode is None:
            return None
        notes = [v for l in self.lignes if (v := to_float(l.note(periode))) is not None]
        return round(sum(notes) / len(notes), 1) if notes else None


@dataclass(frozen=True)
class Unite:
    """Une unité d'apprentissage du tableau de bord (U1, U2…)."""

    uid: str
    matiere: str
    code: str
    libelle: str
    niveau: str | None
    cote: str
    commentaire: str

    @property
    def evaluee(self) -> bool:
        return bool(self.niveau or self.cote)

    def as_dict(self) -> dict[str, Any]:
        return {
            "matiere": self.matiere,
            "unite": self.code,
            "libelle": self.libelle,
            "niveau": self.niveau,
            "cote": self.cote,
            "commentaire": self.commentaire[:300],
        }


def _period_label(header: str) -> str:
    """« 1re période / 20 » -> « 1re période »."""
    return header.split("/")[0].strip()


def parse_bulletin(root: Node) -> Bulletin | None:
    table = root.find("table", "bulletin-table")
    if table is None:
        return None
    rows = table.find_all("tr")
    if not rows:
        return None
    headers = [c.text() for c in rows[0].child_elements() if c.tag in ("th", "td")]
    periodes = tuple(_period_label(h) for h in headers[2:])
    lignes = []
    for row in rows[1:]:
        cells = [c.text() for c in row.child_elements() if c.tag in ("th", "td")]
        if len(cells) < 2 or cells[0].lower().startswith("commentaire"):
            continue
        valeurs = [("" if v in ("—", "-", "–") else v) for v in cells[2:]]
        lignes.append(
            BulletinLigne(cells[0], cells[1], tuple(zip(periodes, valeurs)))
        )
    return Bulletin(periodes, tuple(lignes))


def _unit_parts(label: str) -> tuple[str, str]:
    """« U1 : Les écosystèmes » -> (« U1 », « Les écosystèmes »)."""
    code, sep, libelle = label.partition(":")
    if not sep:
        return "", label.strip()
    return code.strip(), libelle.strip()


def _unit_comments(root: Node) -> dict[tuple[str, str], tuple[str, str]]:
    """Onglet Commentaires : (matière, libellé d'unité) -> (cote, commentaire)."""
    comments: dict[tuple[str, str], tuple[str, str]] = {}
    for group in root.find_all("div", "communication-unites"):
        # Remonte jusqu'au panneau de la matière (box-primary) pour son nom.
        matiere = ""
        node = group.parent
        while node is not None:
            if "box-primary" in node.classes and "panel" in node.classes:
                header = node.find("div", "box-header")
                matiere = header.text() if header else ""
                break
            node = node.parent
        for panel in group.child_elements():
            title = panel.find("h4", "box-title")
            resultat = panel.find("span", "communication-resultat")
            texte = panel.find("p", "communication-commentaire")
            commentaire = texte.text() if texte else ""
            if commentaire.lower().startswith("aucun commentaire"):
                commentaire = ""
            if title:
                comments[(matiere, title.text())] = (resultat.text() if resultat else "", commentaire)
    return comments


def parse_unites(root: Node, child_id: str) -> list[Unite]:
    comments = _unit_comments(root)
    by_label = {label: value for (_, label), value in comments.items()}
    unites = []
    for row in root.find_all("div", "course-row"):
        name = row.find("div", "course-name")
        matiere = name.text() if name else ""
        for unit in row.find_all("div", "unit"):
            label_node = unit.find("span", "unit-label-desktop")
            label = label_node.text() if label_node else unit.text()
            link = unit.find("a")
            cote = clean(link.attrs.get("data-cote-chiffree")) if link else ""
            couleur = next((c for c in unit.classes if c in NIVEAUX or c == "white"), "white")
            niveau = NIVEAUX.get(couleur)
            cote_commentaire, commentaire = comments.get((matiere, label)) or by_label.get(label, ("", ""))
            code, libelle = _unit_parts(label)
            unites.append(
                Unite(
                    uid=make_uid(child_id, "unite", matiere, label, niveau, cote or cote_commentaire),
                    matiere=matiere,
                    code=code,
                    libelle=libelle,
                    niveau=niveau,
                    cote=cote or cote_commentaire,
                    commentaire=commentaire,
                )
            )
    return unites


# --- Suivi des progrès -----------------------------------------------------


@dataclass(frozen=True)
class Travail:
    """Un travail évalué du suivi des progrès (grille de critères A-D)."""

    uid: str
    id: str
    matiere: str
    titre: str
    categorie: str
    niveau: str | None
    cote: str
    partage_le: datetime | None
    remarque: str
    criteres: tuple[tuple[str, str, str], ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, Any]:
        return {
            "matiere": self.matiere,
            "titre": self.titre,
            "categorie": self.categorie,
            "niveau": self.niveau,
            "cote": self.cote,
            "partage_le": self.partage_le.isoformat() if self.partage_le else None,
            "remarque": self.remarque[:300],
            "criteres": [
                {"unite": u, "critere": c, "niveau": n} for u, c, n in self.criteres
            ],
        }


def parse_suivi_matieres(data: Any) -> list[tuple[str, str, bool]]:
    """suivi_parent_request.php?action=get_matiere -> [(id, libellé, nouveau)]."""
    if not isinstance(data, dict) or not data.get("success"):
        raise InvalidResponse("Suivi : liste des matières absente")
    return [
        (str(m.get("id_matiere")), clean(m.get("libelle")), bool(m.get("nouveau")))
        for m in data.get("matieres") or []
        if isinstance(m, dict) and m.get("id_matiere") is not None
    ]


def _categorie_travail(type_travail: int, type_evaluation: int) -> str:
    if type_travail == TYPE_A_FAIRE and type_evaluation == 0:
        return "Devoir"
    if type_travail == TYPE_EVALUATION:
        return {1: "Évaluation sommative", 2: "Évaluation formative"}.get(
            type_evaluation, "Évaluation"
        )
    return "Travail"


def parse_travaux(data: Any, child_id: str, matiere: str) -> list[Travail]:
    """suivi_parent_request.php?action=get_travaux (une matière)."""
    if not isinstance(data, dict) or not data.get("success"):
        raise InvalidResponse("Suivi : travaux absents")
    travaux = []
    for t in data.get("travaux") or []:
        if not isinstance(t, dict):
            continue
        criteres = tuple(
            (
                f"{clean(c.get('code_unite'))} {clean(c.get('libelle_unite'))}".strip(),
                clean(c.get("libelle_critere")),
                clean(c.get("cote")),
            )
            for c in t.get("cotes") or []
            if isinstance(c, dict)
        )
        niveau = clean(t.get("cote_sommative")) or None
        cote = clean(t.get("cote_chiffre_sommative"))
        travaux.append(
            Travail(
                uid=make_uid(child_id, "travail", t.get("id"), niveau, cote),
                id=str(t.get("id")),
                matiere=matiere,
                titre=clean(t.get("titre")),
                categorie=_categorie_travail(to_int(t.get("type_travail")), to_int(t.get("type_evaluation"))),
                niveau=niveau,
                cote=cote,
                partage_le=parse_datetime(t.get("date_partage")),
                remarque=clean(t.get("remarques_sommative")),
                criteres=criteres,
            )
        )
    return travaux


# --- Espace de travail (documents) ----------------------------------------


@dataclass(frozen=True)
class Dossier:
    matiere: str
    opt: str
    id: str
    nom: str
    nombre: int


@dataclass(frozen=True)
class Document:
    uid: str
    id: str
    matiere: str
    dossier: str
    titre: str
    depose_le: datetime | None
    url: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "matiere": self.matiere,
            "dossier": self.dossier,
            "titre": self.titre,
            "depose_le": self.depose_le.isoformat() if self.depose_le else None,
            "url": self.url,
        }


_FOLDER_HREF_RE = re.compile(r"cloud/index\.php\?action=liste&opt=(\d+)&id=(\d+)")
_FOLDER_COUNT_RE = re.compile(r"\(\s*(\d+)\s*\)\s*$")
_DOC_ID_RE = re.compile(r"cloud/view\.php\?action=read&opt=(\d+)")
_DOC_DATE_RE = re.compile(r"(\d{2}/\d{2}/\d{4})\s*à\s*(\d{1,2})h(\d{2})")


def parse_cloud_folders(root: Node) -> list[Dossier]:
    """Page racine de l'espace de travail : un encadré par matière, des dossiers dedans."""
    dossiers: dict[tuple[str, str], Dossier] = {}
    for box in root.find_all("div", "box"):
        title = box.find("h3", "box-title")
        if title is None:
            continue
        for link in box.find_all("a"):
            match = _FOLDER_HREF_RE.search(link.attrs.get("href", ""))
            if not match or match.group(2) == "-1":
                continue
            label = link.text()
            count = _FOLDER_COUNT_RE.search(label)
            nom = _FOLDER_COUNT_RE.sub("", label).strip()
            key = (match.group(1), match.group(2))
            dossiers.setdefault(
                key,
                Dossier(title.text(), match.group(1), match.group(2), nom, int(count.group(1)) if count else 0),
            )
    return list(dossiers.values())


def parse_cloud_documents(root: Node, child_id: str, dossier: Dossier, base_url: str) -> list[Document]:
    documents: dict[str, Document] = {}
    for link in root.find_all("a"):
        href = link.attrs.get("href", "")
        match = _DOC_ID_RE.search(href)
        if not match or match.group(1) in documents:
            continue
        titre = clean(link.attrs.get("title")) or link.text()
        depose_le = None
        parent = link.parent
        stamp = parent.find("span") if parent else None
        date_match = _DOC_DATE_RE.search(stamp.text() if stamp else (parent.text() if parent else ""))
        if date_match:
            day, hour, minute = date_match.groups()
            depose_le = datetime.strptime(f"{day} {hour}:{minute}", "%d/%m/%Y %H:%M")
        documents[match.group(1)] = Document(
            uid=make_uid(child_id, "document", match.group(1)),
            id=match.group(1),
            matiere=dossier.matiere,
            dossier=dossier.nom,
            titre=titre,
            depose_le=depose_le,
            url=href if href.startswith("http") else base_url + href.lstrip("/"),
        )
    return list(documents.values())


# --- Calendrier de l'école (badge rouge « Calendrier » du menu) -------------


@dataclass(frozen=True)
class Evenement:
    uid: str
    id: str
    titre: str
    debut: datetime
    fin: datetime
    lieu: str
    description: str

    @property
    def toute_la_journee(self) -> bool:
        """Les événements de l'école sont saisis de 8 h à 17 h pour « toute la journée »."""
        return self.debut.time() <= datetime.strptime("08:15", "%H:%M").time() and self.fin.hour >= 16

    def as_dict(self) -> dict[str, Any]:
        return {
            "titre": self.titre,
            "debut": self.debut.isoformat(),
            "fin": self.fin.isoformat(),
            "lieu": self.lieu,
            "description": self.description[:300],
        }


def parse_evenements(data: Any) -> list[Evenement]:
    """calendrier/event_agenda.php?action=liste (toute l'année scolaire)."""
    if not isinstance(data, list):
        raise InvalidResponse("Calendrier : liste attendue")
    evenements = []
    for e in data:
        if not isinstance(e, dict):
            continue
        debut = parse_datetime(e.get("start"))
        if debut is None:
            continue
        fin = parse_datetime(e.get("end")) or debut
        if fin <= debut:  # ex. « 16:30 -> 00:00 » le même jour
            fin = debut + timedelta(hours=1)
        titre = clean(e.get("title"))
        evenements.append(
            Evenement(
                uid=make_uid("evenement", e.get("id"), titre, debut),
                id=str(e.get("id")),
                titre=titre,
                debut=debut,
                fin=fin,
                lieu=clean(e.get("lieu")),
                description=clean(e.get("description")),
            )
        )
    return sorted(evenements, key=lambda ev: ev.debut)


# --- Jours à la maison (sans école) -----------------------------------------

# Titres du calendrier de l'école qui signifient « pas de cours ». Comparés sans
# accents ni majuscules ; « vavan » couvre une faute de frappe vue sur un portail.
_SANS_COURS_RE = re.compile(r"cong|vacan|vavan|ferie|pedagogique|jour blanc")


def _sans_accents(texte: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texte) if unicodedata.category(c) != "Mn"
    ).lower()


def est_sans_cours(titre: str) -> bool:
    """Vrai si l'événement du calendrier de l'école signifie qu'il n'y a pas cours."""
    return bool(_SANS_COURS_RE.search(_sans_accents(titre)))


@dataclass(frozen=True)
class PeriodeMaison:
    """Jours (ou demi-journée) sans école. Pour des jours, fin est exclue."""

    debut: date | datetime
    fin: date | datetime
    titre: str
    raisons: tuple[str, ...]

    @property
    def toute_la_journee(self) -> bool:
        return not isinstance(self.debut, datetime)

    @property
    def uid(self) -> str:
        return make_uid("maison", self.debut, self.fin)

    def bornes(self) -> tuple[datetime, datetime]:
        """Début et fin en datetimes naïfs (heure locale)."""
        if isinstance(self.debut, datetime):
            return self.debut, self.fin  # type: ignore[return-value]
        return (
            datetime.combine(self.debut, datetime.min.time()),
            datetime.combine(self.fin, datetime.min.time()),  # type: ignore[arg-type]
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "titre": self.titre,
            "debut": self.debut.isoformat(),
            "fin": self.fin.isoformat(),
            "toute_la_journee": self.toute_la_journee,
        }


def periodes_a_la_maison(
    evenements: list[Evenement], debut: date, fin: date
) -> list[PeriodeMaison]:
    """Jours sans école de debut à fin (inclus) : week-ends, congés, jours fériés,
    journées pédagogiques. Les jours consécutifs sont regroupés (un congé et les
    week-ends qui l'entourent forment une seule période). Une demi-journée sans cours
    (journée pédagogique l'après-midi, par exemple) donne une période horaire.
    """
    un_jour = timedelta(days=1)
    raisons: dict[date, list[str]] = {}
    partiels: list[Evenement] = []
    for ev in evenements:
        if not est_sans_cours(ev.titre):
            continue
        if ev.toute_la_journee:
            jour, dernier = max(ev.debut.date(), debut), min(ev.fin.date(), fin)
            while jour <= dernier:
                raisons.setdefault(jour, []).append(ev.titre)
                jour += un_jour
        elif ev.debut.date() <= fin and ev.fin.date() >= debut:
            partiels.append(ev)

    jour = debut
    while jour <= fin:
        if jour.weekday() >= 5:
            raisons.setdefault(jour, [])
        jour += un_jour

    periodes: list[PeriodeMaison] = []
    jours = sorted(raisons)
    i = 0
    while i < len(jours):
        j = i
        while j + 1 < len(jours) and jours[j + 1] - jours[j] == un_jour:
            j += 1
        titres = tuple(dict.fromkeys(t for d in jours[i : j + 1] for t in raisons[d] if t))
        periodes.append(
            PeriodeMaison(
                debut=jours[i],
                fin=jours[j] + un_jour,
                titre=" + ".join(titres) or "Week-end",
                raisons=titres,
            )
        )
        i = j + 1

    for ev in partiels:
        if ev.debut.date() not in raisons:
            periodes.append(PeriodeMaison(ev.debut, ev.fin, ev.titre, (ev.titre,)))
    return sorted(periodes, key=lambda p: p.bornes()[0])


# --- Messagerie (liste seulement : ouvrir un message le marquerait comme lu) -


@dataclass(frozen=True)
class Message:
    uid: str
    expediteur: str
    sujet: str
    date: str
    non_lu: bool
    pieces_jointes: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "expediteur": self.expediteur,
            "sujet": self.sujet,
            "date": self.date,
            "non_lu": self.non_lu,
            "pieces_jointes": self.pieces_jointes,
        }


def parse_messages(root: Node) -> list[Message]:
    """Boîte de réception (gabarit AdminLTE : mailbox-name / -subject / -date)."""
    container = root.find("div", "mailbox-messages")
    if container is None:
        raise InvalidResponse("Messagerie : liste introuvable")
    messages = []
    for row in container.find_all("tr"):
        cells = [c for c in row.child_elements() if c.tag == "td"]
        if not cells:
            continue

        def cell(name: str) -> Node | None:
            return next((c for c in cells if f"mailbox-{name}" in c.classes), None)

        name, subject, when = cell("name"), cell("subject"), cell("date")
        texts = [c.text() for c in cells if c.text()]
        expediteur = name.text() if name else (texts[0] if texts else "")
        sujet = subject.text() if subject else (texts[1] if len(texts) > 1 else "")
        quand = when.text() if when else (texts[-1] if len(texts) > 2 else "")
        attachment = cell("attachment")
        link = row.find("a")
        href = link.attrs.get("href", "") if link else ""
        non_lu = (
            "unread" in row.classes
            or row.find("b") is not None
            or row.find("strong") is not None
            or any(i.attrs.get("class", "").split().count("fa-envelope") for i in row.find_all("i"))
        )
        if not (expediteur or sujet):
            continue
        messages.append(
            Message(
                uid=make_uid("message", href or (expediteur, sujet, quand)),
                expediteur=expediteur,
                sujet=sujet,
                date=quand,
                non_lu=non_lu,
                pieces_jointes=bool(attachment and attachment.find("i")),
            )
        )
    return messages
