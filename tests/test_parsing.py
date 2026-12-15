"""Tests du module parsing (données synthétiques reproduisant les formats observés).

Sans dépendance : n'importe que la bibliothèque standard et parsing.py.
Lancement depuis la racine du dépôt :  python tests/test_parsing.py
"""
import ast
import json
import pathlib
import sys
from datetime import date

import importlib.util  # noqa: E402

ROOT = (
    pathlib.Path(sys.argv[1])
    if len(sys.argv) > 1
    else pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "ecoleenligne"
)
# Chargement direct : ajouter ROOT au sys.path masquerait le module standard calendar.
_spec = importlib.util.spec_from_file_location("parsing", ROOT / "parsing.py")
p = importlib.util.module_from_spec(_spec)
sys.modules["parsing"] = p
_spec.loader.exec_module(p)

# 1. Syntaxe de tous les fichiers Python et JSON
for f in sorted(ROOT.rglob("*.py")):
    ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
for f in sorted(ROOT.rglob("*.json")):
    json.loads(f.read_text(encoding="utf-8"))
# Règle hassfest : pas d'adresse web dans les traductions (utiliser un emplacement {...}).
for f in sorted((ROOT / "translations").glob("*.json")):
    assert "http" not in f.read_text(encoding="utf-8"), f"adresse web dans {f.name}"
print("syntaxe OK")

# 2. URL
assert p.parse_portal_url("https://www8.ecoleenligne.be/V01234-56a/") == ("https://www8.ecoleenligne.be/V01234-56a/", None)
assert p.parse_portal_url("https://www8.ecoleenligne.be/V01234-56a/home.php?action=view&etp=ecole") == ("https://www8.ecoleenligne.be/V01234-56a/", "ecole")
for bad in ("https://www8.ecoleenligne.be/", "pas une url"):
    try:
        p.parse_portal_url(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(bad)

# 3. Page d'accueil : enfants et compteurs
home = """
<script>function lien_enfant(e,o){ window.location.href="x" }</script>
<li><a href="#" onclick="lien_enfant(1234, 0);"><i class="fa"></i> DUPONT Alice 1A</a></li>
<li><a href="#" onclick="lien_enfant(1234, 0);">DUPONT Alice 1A</a></li>
<li><a href="#" onclick='lien_enfant(99,1);'>DE LA TOUR Marie Anne 3B</a></li>
<a href="https://x/V1/addons/calendrier/index.php?action=liste"><i></i> <span>Calendrier</span> <span class="label pull-right bg-red">2</span></a>
<a href="https://x/V1/addons/messagerie/index.php?action=input"><span>Messagerie</span><span class="label label-success pull-right">0</span></a>
<a href="https://x/V1/addons/frais/index.php?action=solde"><span>Frais scolaires</span> <small class="label label-danger pull-right">1</small></a>
<a href="https://x/V1/membres/logout.php">Quitter</a>
"""
kids = p.parse_children(home)
assert [(k.id, k.opt, k.prenom, k.classe) for k in kids] == [("1234", "0", "Alice", "1A"), ("99", "1", "Marie Anne", "3B")], kids
assert p.parse_badges(home) == {"calendrier": 2, "messages": 0, "frais": 1}, p.parse_badges(home)
assert p.parse_classe('<div data-platform="x" data-child="1" data-classe="2C">') == "2C"

# 4. Journal (format agenda_request.php)
journal_raw = "\n\n\n" + json.dumps({
    "debug": False,
    "jours": ["2026-12-14", "2026-12-15"],
    "result": {
        "2026-12-14": [
            {"cote": "1", "type": "2", "evaluation": "0", "matiere": "Art", "nom_professeur": "Prof A", "titre": "Carte", "detail": "Collage"},
            {"cote": "", "type": "3", "evaluation": "0", "matiere": "Art", "nom_professeur": "Prof A", "titre": "Couleurs", "detail": "Cercle"},
            {"cote": "", "type": "3", "evaluation": "0", "matiere": "Art", "nom_professeur": "Prof A", "titre": "Couleurs", "detail": "Cercle"},
            {"cote": "30", "type": "1", "evaluation": "2", "matiere": "Fran&ccedil;ais", "nom_professeur": "Prof B", "titre": "Lecture", "detail": "Récit"},
        ],
        "2026-12-15": [{"cote": "", "type": "2", "evaluation": "0", "matiere": "Sciences", "nom_professeur": "Prof C", "titre": "devoir", "detail": "p. 25"}],
        "2026-12-16": [],
    },
})
journal = p.parse_journal(p.load_json(journal_raw), "1234")
assert len(journal) == 4, journal  # doublon retiré
assert {j.categorie for j in journal} == {"À faire", "Communication", "Évaluation formative"}
assert any(j.matiere == "Français" for j in journal)
assert p.parse_journal({"result": [], "debug": "Aucune donnée"}, "1") == []
uids = [j.uid for j in journal]
assert uids == [j.uid for j in p.parse_journal(p.load_json(journal_raw), "1234")], "uid stables"

# 5. Cotes
grades = p.parse_grades({"success": True, "data": {
    "Maths": {"prof": "Prof M", "evaluations": [
        {"date": "15/09/2026", "titre": "Contrôle", "cote": "6", "max_cote": "15", "type_travail": "x", "type_evaluation": "Évaluation sommative", "p_m": "", "couleur": "", "remarque": ""},
        {"date": "01/10/2026", "titre": "Interro", "cote": "7,5", "max_cote": "10", "type_travail": "x", "type_evaluation": "", "p_m": "", "couleur": "", "remarque": ""},
        {"date": "02/10/2026", "titre": "Pas encore", "cote": "", "max_cote": "20", "type_travail": "", "type_evaluation": "", "p_m": "", "couleur": "", "remarque": ""},
    ]},
}}, "1234")
assert len(grades) == 3 and grades[0].jour == date(2026, 9, 15)
assert grades[0].affichage == "6/15" and grades[0].pourcentage == 40.0
assert grades[1].valeur == 7.5 and grades[2].valeur is None
try:
    p.parse_grades({"success": False, "message": "Erreur"}, "1")
except p.InvalidResponse:
    pass
else:
    raise AssertionError("success false")

# 6. Absences
abs_ = p.parse_absences({"absences": [
    {"jour": "Jeudi 15", "periodes": [{"numero": "3", "label": "3e", "color": "", "datetime_absence": ""}, {"numero": "1", "label": "1re", "color": "", "datetime_absence": ""}], "type": "Maladie", "color": "", "datetime_absence": "2026-10-15 00:00:00"},
], "donut": [], "donutJours": []}, "1234")
assert abs_[0].jour == date(2026, 10, 15) and abs_[0].periodes == ("1re", "3e")
assert p.parse_absences({"absences": [], "donut": []}, "1") == []

# 7. Divers
assert p.parse_comportement({"nbr_comport": 0}) == 0
assert p.mois_label(2026, 10) == "Octobre 2026" and p.mois_label(2027, 2) == "Février 2027"
assert p.school_year_months(date(2026, 12, 13)) == [(2026, 9), (2026, 10), (2026, 11), (2026, 12)]
assert p.school_year_months(date(2027, 2, 1))[-1] == (2027, 2) and len(p.school_year_months(date(2027, 2, 1))) == 6
assert p.school_year_months(date(2026, 9, 1)) == [(2026, 9)]
assert p.next_school_day(date(2026, 12, 11)) == date(2026, 12, 14)  # vendredi -> lundi
assert p.next_school_day(date(2026, 12, 14)) == date(2026, 12, 15)
for bad in ("", "<html>", "   "):
    try:
        p.load_json(bad)
    except p.InvalidResponse:
        pass
    else:
        raise AssertionError(bad)
# 8. Signature du journal
assert p.parse_parent_id('<div data-platform="x" data-child="1" data-parent="4321" data-classe="1A">') == "4321"
s = p.parse_signature({"signed": False}, 50)
assert s.semaine == 50 and not s.signe and s.signe_le is None
s = p.parse_signature({"signed": True, "date_time_check": "2026-12-13 12:40:05"}, 50)
assert s.signe and s.signe_le.hour == 12 and s.as_dict()["signe_le"] == "2026-12-13T12:40:05"
for bad in ({}, [], {"success": True}):
    try:
        p.parse_signature(bad, 50)
    except p.InvalidResponse:
        pass
    else:
        raise AssertionError(bad)
r = p.parse_sign_result({"success": True, "date_time_check": "13/12/2026 12:40"}, 50)
assert r.signe and r.signe_le is not None
for bad in ({"success": False, "message": "Déjà signé"}, {}, "x"):
    try:
        p.parse_sign_result(bad, 50)
    except p.InvalidResponse:
        pass
    else:
        raise AssertionError(bad)
assert p.iso_week(date(2026, 12, 13)) == 50 and p.iso_week(date(2026, 12, 14)) == 51

# 9. Tableau de bord (bulletin + unités + commentaires), structure du portail
tdb = """
<div class="modal"><table class="table no-margin"><tr><td>Lu</td></tr></table></div>
<table class="legend-table"><tr><td class="legend-label blue">A</td></tr></table>
<table class="table table-bordered bulletin-table">
 <tr><th>Matière</th><th>Professeur</th><th class="text-center"> 1re période / 20 </th><th> 2e période / 20 </th></tr>
 <tr><td><i class="fa fa-flask"></i> <span>Sciences</span></td><td> Prof S </td><td data-label="1re période / 20"><div>—</div></td><td><div>—</div></td></tr>
 <tr><td><span>Anglais</span></td><td>Prof A</td><td><div>18</div></td><td><div>—</div></td></tr>
 <tr><td><span>Français</span></td><td>Prof F</td><td><div>16,5</div></td><td><div>—</div></td></tr>
 <tr><td><span>FES</span></td><td>Prof H</td><td><div>NC</div></td><td><div>—</div></td></tr>
 <tr><td><span>Commentaire titulaire ou co-titulaire</span></td><td>Prof H</td><td>—</td><td>—</td></tr>
</table>
<div class="tab-pane active" id="tab_a1"><div class="table-responsive"><div class="curriculum">
 <div class="course-row"><div class="course-name"> Sciences </div><div class="units">
  <div class="unit white" style="x"><a href="#" data-attendu="L&#039;élève" data-fichier="a.pdf" data-cote-chiffree=""><span class="unit-label-desktop"> U1 : Les écosystèmes </span><span class="unit-label-mobile"> U1 </span></a></div>
  <!--<div class="unit white"> <a href="#">-->
 </div></div>
 <div class="course-row"><div class="course-name"> Mathématiques </div><div class="units">
  <div class="unit yellow"><a href="#" data-cote-chiffree="9"><span class="unit-label-desktop"> U1 : Les éléments du plan </span></a><div onclick="x">9 / 20</div></div>
  <div class="unit blue"><a href="#" data-cote-chiffree="20"><span class="unit-label-desktop"> U2 : Les nombres </span></a></div>
 </div></div>
</div></div></div>
<div id="tab_a2"><div class="panel box box-primary"><div class="box-header with-border"><h4 class="box-title"><a href="#c3"><i class="fa fa-book"></i> Mathématiques </a></h4></div>
 <div id="c3" class="panel-collapse collapse"><div class="box-body">
  <div class="box-group communication-unites" id="acc3">
   <div class="panel box box-aqua"><div class="box-header with-border"><h4 class="box-title"><a href="#u1"> U1 : Les éléments du plan <span title="c"><i class="fa fa-commenting-o"></i></span></a></h4>
    <span class="pull-right"><span class="communication-resultat yellow"> 9 </span></span></div>
    <div id="u1" class="panel-collapse collapse"><div class="box-body"><p class="communication-commentaire"> Peut mieux faire </p></div></div></div>
   <div class="panel box box-aqua"><div class="box-header with-border"><h4 class="box-title"><a> U2 : Les nombres </a></h4>
    <span class="pull-right"><span class="communication-resultat blue"> 20 </span></span></div>
    <div class="panel-collapse collapse"><div class="box-body"><p class="communication-commentaire"> Aucun commentaire pour cette unité. </p></div></div></div>
  </div></div></div></div></div>
"""
root = p.parse_html(tdb)
b = p.parse_bulletin(root)
assert b.periodes == ("1re période", "2e période"), b.periodes
assert [l.matiere for l in b.lignes] == ["Sciences", "Anglais", "Français", "FES"], b.lignes
assert b.lignes[0].note("1re période") == "" and b.lignes[2].note("1re période") == "16,5"
assert b.derniere_periode == "1re période" and b.moyenne("1re période") == 17.2, b.moyenne("1re période")
assert b.moyenne(None) is None
u = p.parse_unites(root, "1234")
assert [(x.matiere, x.code, x.niveau, x.cote) for x in u] == [
    ("Sciences", "U1", None, ""), ("Mathématiques", "U1", "C", "9"), ("Mathématiques", "U2", "A", "20")], u
assert u[1].commentaire == "Peut mieux faire" and u[2].commentaire == "" and not u[0].evaluee and u[1].evaluee
assert p.parse_bulletin(p.parse_html("<p>rien</p>")) is None

# 10. Suivi des progrès
m = p.parse_suivi_matieres(p.load_json('\n\n{"success":true,"matieres":[{"id_matiere":246,"libelle":"Math\\u00e9matiques","code":"3101","nouveau":true},{"id_matiere":37,"libelle":"Sciences","nouveau":false}]}'))
assert m == [("246", "Mathématiques", True), ("37", "Sciences", False)], m
tv = p.parse_travaux({"success": True, "travaux": [
    {"id": 1300, "type_travail": 1, "type_evaluation": 1, "titre": "Chapitre 2", "cote_sommative": "C", "cote_chiffre_sommative": "9",
     "date_partage": "2026-12-11 11:20:50", "remarques_sommative": "r", "cotes": [
        {"cote": "C", "libelle_critere": "Pertinence", "code_unite": "U1", "libelle_unite": "Les éléments du plan"}]},
    {"id": 1301, "type_travail": 1, "type_evaluation": 2, "titre": "Formatif", "cote_sommative": None, "cote_chiffre_sommative": None, "cotes": []},
]}, "1234", "Mathématiques")
assert tv[0].niveau == "C" and tv[0].cote == "9" and tv[0].categorie == "Évaluation sommative"
assert tv[0].criteres == (("U1 Les éléments du plan", "Pertinence", "C"),) and tv[0].partage_le.day == 11
assert tv[1].niveau is None and tv[1].cote == "" and tv[1].categorie == "Évaluation formative"
assert tv[0].as_dict()["criteres"][0]["niveau"] == "C"
for bad in ({"success": False}, []):
    try:
        p.parse_suivi_matieres(bad)
    except p.InvalidResponse:
        pass
    else:
        raise AssertionError(bad)

# 11. Espace de travail
cloud_root = """
<li><a href="https://x/V1/addons/cloud/index.php?action=liste&opt=-1&id=-1&order=asc&etp=e">Espace</a></li>
<div class="box"><div class="box-header with-border"><h3 class="box-title">Sciences</h3><span class="label bg-green">2</span></div>
 <div class="box-body no-padding"><ul class="nav"><li><a href="https://x/V1/addons/cloud/index.php?action=liste&amp;opt=37&amp;id=85&amp;order=asc&amp;etp=e"><i class="fa fa-folder-o"></i> document /compléter le Thème 1 ( 2 ) </a></li></ul></div>
 <div class="box-body no-padding"><ul class="nav"><li><a href="https://x/V1/addons/cloud/index.php?action=liste&amp;opt=37&amp;id=127&amp;order=asc&amp;etp=e"><i class="fa fa-folder-o"></i> Thème 2 Les énergies </a></li></ul></div>
</div>
"""
dossiers = p.parse_cloud_folders(p.parse_html(cloud_root))
assert [(d.matiere, d.opt, d.id, d.nom, d.nombre) for d in dossiers] == [
    ("Sciences", "37", "85", "document /compléter le Thème 1", 2), ("Sciences", "37", "127", "Thème 2 Les énergies", 0)], dossiers
cloud_folder = """
<ul class="products-list"><li class="item"><div class="box-body chat"><div class="item"><div class="product-img mailbox-messages">
<a href="https://x/V1/addons/cloud/view.php?action=read&amp;opt=162&amp;etp=e" target="_blank" title="2ème partie du cours" class="product-title"><img src="pdf.png" alt="x" title="x" /> 2ème partie du cours</a>&nbsp;-&nbsp;<span>23/11/2026 à 16h14</span>
</div></div></div></li><li class="item"><div class="item"><div class="product-img">
<a href="https://x/V1/addons/cloud/view.php?action=read&amp;opt=161&amp;etp=e" title="1ère partie" class="product-title"><img src="pdf.png"> 1ère partie</a> - <span>23/11/2026 à 9h05</span></div></div></li></ul>
"""
docs = p.parse_cloud_documents(p.parse_html(cloud_folder), "1234", dossiers[0], "https://x/V1/")
assert [(d.id, d.titre, d.depose_le.hour, d.depose_le.minute) for d in docs] == [("162", "2ème partie du cours", 16, 14), ("161", "1ère partie", 9, 5)], docs
assert docs[0].matiere == "Sciences" and docs[0].url.startswith("https://x/V1/addons/cloud/view.php")

# 12. Calendrier de l'école
ev = p.parse_evenements(p.load_json('\n\n[{"id":"3883","title":"Cong\\u00e9 de No\\u00ebl","start":"2026-12-21 08:00:00","end":"2027-01-03 17:00:00","allDay":false,"lieu":"","description":""},'
                                    '{"id":"3892","title":"Proclamation","start":"2027-07-01 16:30:00","end":"2027-07-01 00:00:00","allDay":false,"lieu":null,"description":null},'
                                    '{"id":"3882","title":"Journ\\u00e9e p\\u00e9dagogique","start":"2026-12-18 13:00:00","end":"2026-12-18 16:00:00","lieu":"","description":""}]'))
assert [e.id for e in ev] == ["3882", "3883", "3892"]
assert ev[1].toute_la_journee and not ev[0].toute_la_journee and not ev[2].toute_la_journee
assert ev[2].fin.hour == 17 and ev[2].fin.minute == 30 and ev[1].titre == "Congé de Noël"

# 13. Messagerie : boîte vide (observée) et ligne au gabarit AdminLTE
vide = '<div class="table-responsive mailbox-messages"><table class="table"><tbody><!-- start message --></tbody></table></div>'
assert p.parse_messages(p.parse_html(vide)) == []
plein = """<div class="mailbox-messages"><table><tbody>
<tr><td><input type="checkbox"></td><td class="mailbox-star"><i class="fa fa-star-o"></i></td>
<td class="mailbox-name"><a href="read.php?id=5">Secrétariat</a></td><td class="mailbox-subject"><b>Réunion de parents</b> - le 20/01</td>
<td class="mailbox-attachment"><i class="fa fa-paperclip"></i></td><td class="mailbox-date">12/12/2026</td></tr>
<tr><td class="mailbox-name"><a href="read.php?id=4">Direction</a></td><td class="mailbox-subject">Info</td><td class="mailbox-attachment"></td><td class="mailbox-date">01/12/2026</td></tr>
</tbody></table></div>"""
msgs = p.parse_messages(p.parse_html(plein))
assert [(x.expediteur, x.sujet, x.date, x.non_lu, x.pieces_jointes) for x in msgs] == [
    ("Secrétariat", "Réunion de parents - le 20/01", "12/12/2026", True, True),
    ("Direction", "Info", "01/12/2026", False, False)], msgs
try:
    p.parse_messages(p.parse_html("<p>login</p>"))
except p.InvalidResponse:
    pass
else:
    raise AssertionError("messagerie sans liste")

# 14. Jours à la maison (week-ends, congés, fériés, journées pédagogiques)
assert p.est_sans_cours("Congé de Noël") and p.est_sans_cours("congé :Jour férié")
assert p.est_sans_cours("Vavances d'été") and p.est_sans_cours("JOURNÉE PÉDAGOGIQUE")
assert not p.est_sans_cours("Remise des bulletins") and not p.est_sans_cours("Photos élèves/classes")
cal = p.parse_evenements(json.loads(json.dumps([
    {"id": 1, "title": "Journée pédagogique", "start": "2026-12-18 13:00:00", "end": "2026-12-18 16:00:00"},
    {"id": 2, "title": "Congé de Noël", "start": "2026-12-21 08:00:00", "end": "2027-01-03 17:00:00"},
    {"id": 3, "title": "Congé Armistice", "start": "2026-11-11 08:00:00", "end": "2026-11-11 17:00:00"},
    {"id": 4, "title": "Remise des bulletins", "start": "2026-12-16 08:00:00", "end": "2026-12-16 17:00:00"},
    {"id": 5, "title": "Journée pédagogique", "start": "2026-12-12 08:00:00", "end": "2026-12-12 17:00:00"},
])))
per = p.periodes_a_la_maison(cal, date(2026, 11, 9), date(2027, 1, 10))
vues = [(x.debut.isoformat(), x.fin.isoformat(), x.titre) for x in per]
assert vues == [
    ("2026-11-11", "2026-11-12", "Congé Armistice"),
    ("2026-11-14", "2026-11-16", "Week-end"),
    ("2026-11-21", "2026-11-23", "Week-end"),
    ("2026-11-28", "2026-11-30", "Week-end"),
    ("2026-12-05", "2026-12-07", "Week-end"),
    ("2026-12-12", "2026-12-14", "Journée pédagogique"),  # samedi : fusionné au week-end
    ("2026-12-18T13:00:00", "2026-12-18T16:00:00", "Journée pédagogique"),
    ("2026-12-19", "2027-01-04", "Congé de Noël"),  # week-ends autour inclus
    ("2027-01-09", "2027-01-11", "Week-end"),
], vues
assert per[6].toute_la_journee is False and per[7].toute_la_journee and per[7].raisons == ("Congé de Noël",)
assert len({x.uid for x in per}) == len(per)
# fenêtre qui coupe un congé : seuls les jours de la fenêtre
assert [(x.debut.isoformat(), x.fin.isoformat()) for x in p.periodes_a_la_maison(cal, date(2026, 12, 28), date(2026, 12, 30))] == [("2026-12-28", "2026-12-31")]
print("tests parsing OK")
