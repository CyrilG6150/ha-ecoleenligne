# Ecole En Ligne pour Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validation](https://github.com/CyrilG6150/ha-ecoleenligne/actions/workflows/validate.yml/badge.svg)](https://github.com/CyrilG6150/ha-ecoleenligne/actions/workflows/validate.yml)
![Version](https://img.shields.io/badge/version-0.4.1-blue)

Intégration Home Assistant **non officielle** pour le portail scolaire
**Ecole En Ligne** (eConcept), utilisé par de nombreuses écoles en Belgique
francophone. Elle affiche dans Home Assistant le journal de classe, les devoirs et
évaluations à venir, les cotes, le bulletin, le suivi des progrès, les absences,
les documents, la messagerie et le calendrier scolaire de chaque enfant du compte
parent. Elle permet aussi de signer le journal de classe.

![Tableau de bord d'exemple (maquette, données fictives)](docs/dashboard.svg)

*Le [tableau de bord d'exemple](examples/dashboard.yaml) — maquette avec des données fictives.*

> *English summary:* unofficial Home Assistant integration for the Belgian school
> portal "Ecole En Ligne" (eConcept). It reads the class diary, homework, tests,
> grades, report card, learning-unit levels, absences, documents, inbox and school
> calendar for each child of a parent account, and fires events on anything new.
> The UI is available in French and English.

---

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Installation](#installation)
- [Configuration](#configuration)
- [Entités](#entités)
- [Événements](#événements)
- [Exemples](#exemples)
- [Fonctionnement et respect du portail](#fonctionnement-et-respect-du-portail)
- [Confidentialité](#confidentialité)
- [Limites connues](#limites-connues)
- [Développement](#développement)
- [Avertissement](#avertissement)

## Fonctionnalités

| Rubrique du portail | Dans Home Assistant |
|:--|:--|
| Journal de classe | Calendrier, liste de devoirs, « à préparer pour demain », devoirs et évaluations à venir |
| Signature du journal | Capteur binaire « signé » et boutons de signature (semaine en cours / précédente) |
| Cotes | Dernière cote, moyenne en % (globale et par matière) |
| Tableau de bord | Bulletin (moyenne de la période, notes par matière), unités d'apprentissage A à D avec commentaires |
| Suivi des progrès | Dernier résultat (niveau, cote, remarque, critères) |
| Espace de travail | Documents déposés, avec lien direct |
| Absences, comportement | Compteurs et dernières absences |
| Messagerie | Nombre de non-lus et liste de la boîte de réception |
| Frais | Nombre de frais impayés |
| Calendrier de l'école | Calendrier scolaire (congés, journées pédagogiques...) et prochains événements |
| Nouveautés | Un événement Home Assistant par nouvel élément (cote, devoir, document, message...) |

Un compte parent avec plusieurs enfants crée un appareil par enfant.

## Installation

### Avec HACS (recommandé)

1. HACS › menu ⋮ › **Dépôts personnalisés**.
2. Ajoutez `https://github.com/CyrilG6150/ha-ecoleenligne`, catégorie **Intégration**.
3. Installez **Ecole En Ligne (eConcept)**, puis redémarrez Home Assistant.

### Manuellement

1. Téléchargez `ecoleenligne.zip` depuis la [dernière release](https://github.com/CyrilG6150/ha-ecoleenligne/releases/latest).
2. Décompressez-le dans `config/custom_components/ecoleenligne/`.
3. Redémarrez Home Assistant.

Home Assistant **2025.3** ou plus récent est requis.

## Configuration

**Paramètres › Appareils et services › Ajouter une intégration › Ecole En Ligne.**

| Champ | Exemple | Où le trouver |
|:--|:--|:--|
| Adresse du portail | `https://www8.ecoleenligne.be/V01234-56a/` | Copiez l'adresse affichée par votre navigateur une fois connecté. Le chemin `/Vxxxxx/` est obligatoire. |
| Code de l'école (`etp`) | `monecole` | La valeur de `etp=` dans les adresses du portail. Inutile si l'adresse collée la contient déjà. |
| Identifiant, mot de passe | | Ceux de votre compte parent. |

Coller directement une adresse complète du portail
(`.../home.php?action=view&etp=monecole`) remplit les deux premiers champs d'un coup.

- **Mot de passe changé** : Home Assistant propose de le ressaisir (réauthentification).
- **Nouvelle version du portail** (le chemin `/Vxxxxx/` change) : menu ⋮ de
  l'intégration › **Reconfigurer**.

## Entités

Les identifiants ci-dessous supposent un enfant prénommé *Alice*
(`sensor.alice_...`). Les entités du compte sont préfixées `ecole_en_ligne_`.

### Par enfant

| Entité | État | Attributs principaux |
|:--|:--|:--|
| `sensor.alice_a_preparer_pour_demain` | nombre d'éléments pour le prochain jour de cours | `date`, `elements` |
| `sensor.alice_devoirs_a_venir` | nombre de devoirs | `elements` |
| `sensor.alice_evaluations_a_venir` | nombre d'évaluations | `elements` |
| `sensor.alice_derniere_cote` | ex. `14/20` | `matiere`, `titre`, `pourcentage`, `dernieres_cotes` |
| `sensor.alice_moyenne_des_cotes` | % | `nombre_de_cotes`, `par_matiere` |
| `sensor.alice_bulletin` | moyenne /20 de la dernière période | `periode`, `periodes`, `nombre_de_notes`, `matieres` |
| `sensor.alice_unites_evaluees` | nombre d'unités évaluées | `total_unites`, `repartition` (A/B/C/D), `unites`, `legende` |
| `sensor.alice_dernier_resultat` | ex. `B (14)` | `matiere`, `titre`, `niveau`, `remarque`, `criteres`, `derniers_resultats` |
| `sensor.alice_documents` | nombre de documents | `derniers_documents` (avec `url`), `par_matiere` |
| `sensor.alice_absences` | nombre d'absences | `dernieres_absences` |
| `sensor.alice_rapports_de_comportement` | nombre de rapports | |
| `binary_sensor.alice_journal_de_classe_signe` | `on` si la semaine en cours est signée | `semaine`, `signe_le`, `semaine_precedente`, `semaine_precedente_signee`, `semaine_precedente_signee_le` |
| `button.alice_signer_le_journal_semaine_en_cours` | | signe la semaine en cours sur le portail |
| `button.alice_signer_le_journal_semaine_precedente` | | signe la semaine précédente |
| `calendar.alice_journal_de_classe` | | devoirs, évaluations et communications |
| `calendar.alice_jours_a_la_maison` | `on` les jours sans école | week-ends, congés, jours fériés, journées pédagogiques (voir plus bas) |
| `todo.alice_devoirs` | | devoirs à faire (lecture seule) |

### Pour le compte

| Entité | État | Attributs principaux |
|:--|:--|:--|
| `sensor.ecole_en_ligne_messages_non_lus` | non-lus (pastille du menu) | `boite_de_reception`, `derniers_messages` |
| `sensor.ecole_en_ligne_frais_impayes` | pastille du menu | |
| `sensor.ecole_en_ligne_evenements_du_calendrier` | pastille du menu | `prochains_evenements` (60 jours) |
| `calendar.ecole_en_ligne_calendrier_scolaire` | | tout le calendrier de l'école |

### Calendrier « Jours à la maison »

Calcule, à partir du calendrier de l'école, les jours où l'enfant n'a pas cours :
week-ends, congés scolaires, jours fériés et journées pédagogiques. Les jours
consécutifs sont regroupés : le congé de Noël et les week-ends qui l'entourent forment
un seul événement. Une demi-journée sans cours (journée pédagogique l'après-midi)
devient un événement avec ses heures.

L'entité est **allumée** pendant ces jours : elle sert de condition (« aujourd'hui,
pas d'école ») ou de déclencheur **Calendrier** (début / fin d'événement, avec
décalage), par exemple pour le chauffage :

```yaml
# Pas d'école aujourd'hui : chambre en confort toute la journée
triggers:
  - trigger: calendar
    entity_id: calendar.alice_jours_a_la_maison
    event: start
    offset: "-00:30:00"
actions:
  - action: climate.set_preset_mode
    target:
      entity_id: climate.chambre_alice
    data:
      preset_mode: comfort
```

Sont reconnus les titres contenant *congé*, *vacances*, *férié*, *journée
pédagogique* ou *jour blanc* (sans tenir compte des accents ni des majuscules). Les
autres événements (réunions, remise des bulletins, photos...) ne comptent pas. Les
horaires de cours ne sont pas disponibles sur le portail : seuls les jours entiers et
les demi-journées annoncées dans le calendrier sont connus.

Niveaux des unités d'apprentissage : **A** attendus atteints et dépassés, **B**
atteints à consolider, **C** en voie d'être atteints, **D** non atteints.

## Événements

Chaque nouvel élément déclenche un événement, que vous pouvez utiliser dans une
automatisation (déclencheur **Événement**). Rien n'est émis lors du premier
chargement : seules les vraies nouveautés comptent.

| Événement | Données |
|:--|:--|
| `ecoleenligne_nouvelle_cote` | `enfant`, `matiere`, `titre`, `cote`, `max_cote`, `pourcentage`... |
| `ecoleenligne_nouveau_devoir` | `enfant`, `matiere`, `titre`, `date`, `detail`... |
| `ecoleenligne_nouvelle_evaluation` | idem |
| `ecoleenligne_nouvelle_communication` | idem |
| `ecoleenligne_nouvelle_absence` | `enfant`, `date`, `type`, `periodes` |
| `ecoleenligne_nouveau_resultat` | `enfant`, `matiere`, `titre`, `niveau`, `cote`, `remarque`... |
| `ecoleenligne_nouvelle_note_bulletin` | `enfant`, `matiere`, `professeur`, `periode`, `note` |
| `ecoleenligne_nouveau_document` | `enfant`, `matiere`, `dossier`, `titre`, `url` |
| `ecoleenligne_nouveau_message` | `expediteur`, `sujet`, `date` |
| `ecoleenligne_nouvel_evenement` | `titre`, `debut`, `fin`, `lieu` |

Les événements par enfant portent aussi `child_id` et `classe`.

```yaml
triggers:
  - trigger: event
    event_type: ecoleenligne_nouvelle_cote
actions:
  - action: notify.mobile_app_mon_telephone
    data:
      title: "Nouvelle cote pour {{ trigger.event.data.enfant }}"
      message: >-
        {{ trigger.event.data.matiere }} : {{ trigger.event.data.cote }}/{{ trigger.event.data.max_cote }}
```

## Exemples

Le dossier [`examples/`](examples) contient :

- [`automation_notification_soir.yaml`](examples/automation_notification_soir.yaml) :
  notification du soir de ce qu'il faut préparer pour le lendemain, avec rappel de
  signature du journal (sauf semaine de congé) et un bouton **Signer** dans la
  notification. Son heure se règle avec l'assistant « École – heure de la
  notification », sans modifier l'automatisation.
- [`automation_lecture_portail.yaml`](examples/automation_lecture_portail.yaml) :
  une seule lecture du portail par jour, 10 minutes avant la notification, au lieu
  d'une lecture par heure (voir [Moins de connexions](#moins-de-connexions)).
- [`dashboard.yaml`](examples/dashboard.yaml) : un tableau de bord dans le style du
  portail, uniquement avec des cartes natives. Une ligne de tuiles en haut (à préparer,
  journal signé, frais, absences, lien vers le portail), puis trois colonnes colorées
  qui s'empilent sans vide entre les blocs :

  | Gauche (bleu) | Centre (rouge) | Droite (vert) |
  |:--|:--|:--|
  | Journal de classe, à préparer, à venir, documents | Calendrier scolaire, vie scolaire | Résultats, suivi des progrès, bulletin, unités d'apprentissage |

  Sur mobile, les colonnes se suivent dans cet ordre. Créez un tableau de bord vide,
  ouvrez l'**éditeur de configuration brute** et collez le fichier, puis remplacez
  `alice` par le prénom de votre enfant et l'adresse du portail par la vôtre.

  > Chaque colonne est une seule section : c'est ce qui évite les vides que laissent
  > des sections de hauteurs différentes. Une section n'a qu'un fond de couleur, d'où
  > une couleur par colonne plutôt que par bloc.
- [`dashboard_portail.yaml`](examples/dashboard_portail.yaml) : variante plus fidèle
  au look du portail, **facultative**. Elle demande deux cartes communautaires,
  [card-mod](https://github.com/thomasloven/lovelace-card-mod) et
  [vertical-stack-in-card](https://github.com/ofekashery/vertical-stack-in-card), à
  installer depuis la Marketplace (ou HACS avant Home Assistant 2026.11).
  - Tuiles avec un grand carré de couleur à gauche, comme les soldes du portail.
  - Chaque bloc a sa propre couleur : liseré en haut (journal, à venir, calendrier,
    absences, bulletins, résultats, suivi des progrès) ou bandeau de titre plein
    (à préparer, documents, vie scolaire).
  - Liens en bas de carte vers le portail (« Son bulletin », « Accéder aux autres
    documents », « Ouvrir la messagerie »...).
  - Fonctionne en mode clair et sombre ; les styles ne s'appliquent qu'à ce tableau
    de bord.

  Même disposition en trois colonnes, avec en plus une carte **Absences** au centre.
  Les styles card-mod peuvent mettre quelques secondes à s'appliquer au premier
  chargement, et sont à revérifier après une mise à jour de Home Assistant.

## Fonctionnement et respect du portail

- Le portail n'a pas d'API publique : l'intégration se connecte comme votre
  navigateur et lit les pages HTML et les données JSON du portail.
- **Lecture seule**, à une exception près : les boutons de signature du journal de
  classe, qui n'agissent que lorsque vous les pressez.
- Les messages ne sont **jamais ouverts** (ils resteraient sinon marqués comme lus).
- Fréquence : une lecture par heure. Le tableau de bord et le suivi des progrès,
  plus lourds, sont relus toutes les 6 heures (ou dès que le portail signale une
  nouveauté). Un dossier de documents n'est relu que si son nombre de fichiers change.
- Après un échec de lecture (coupure réseau ou DNS, portail indisponible), un nouvel
  essai a lieu après 5 minutes, puis 10, 20 et 40 minutes, avant de revenir à une
  lecture par heure. Dès qu'une lecture réussit, le rythme normal reprend. Les entités
  restent donc rarement « indisponibles » longtemps, par exemple après un redémarrage
  de Home Assistant pendant lequel le réseau n'était pas encore prêt.

### Moins de connexions

Certains portails envoient un e-mail « Votre identifiant a été utilisé » à chaque
connexion, parfois groupés en un envoi par jour. La session du portail expire entre
deux lectures horaires, donc chaque lecture est une nouvelle connexion : environ
24 e-mails par jour. Regarder le tableau de bord ne provoque aucune connexion : il
affiche les données déjà lues.

Si une lecture par jour vous suffit :

1. Désactivez la lecture horaire : **Paramètres › Appareils et services › Ecole En
   Ligne › ⋮ › Options du système**, décochez **Activer l'interrogation des
   changements**. C'est réversible à tout moment.
2. Ajoutez l'automatisation
   [`automation_lecture_portail.yaml`](examples/automation_lecture_portail.yaml), qui
   lit le portail 10 minutes avant l'heure de la notification du soir et réessaie
   deux fois en cas d'échec.

Le portail est toujours lu au démarrage de Home Assistant et juste après une
signature du journal. En contrepartie, le tableau de bord n'est mis à jour qu'une
fois par jour, et un journal signé directement sur le portail après la lecture
reste affiché « à signer » jusqu'à la lecture suivante.

## Confidentialité

- Vos identifiants restent dans Home Assistant (entrée de configuration) et ne sont
  envoyés qu'au portail de votre école.
- Les longues listes en attributs (cotes, unités, commentaires, documents...) sont
  exclues de l'historique (recorder), pour ne pas archiver indéfiniment ces données.
- Aucune donnée n'est envoyée ailleurs.

## Limites connues

- **Messagerie** : le format d'une ligne de la boîte de réception n'a pu être
  vérifié que sur une boîte vide. Si les messages s'affichent mal, ouvrez un ticket
  (sans contenu personnel).
- La pastille du calendrier est calculée par le portail (fenêtre de quelques
  semaines) ; l'attribut `prochains_evenements` couvre lui les 60 prochains jours.
- Le portail peut changer sans préavis ; un changement de structure des pages peut
  rendre une rubrique indisponible jusqu'à une mise à jour de l'intégration. Les
  autres rubriques continuent de fonctionner.
- Seuls les comptes **parent** ont été testés.

## Développement

```text
custom_components/ecoleenligne/
├── api.py            client HTTP, session, caches
├── parsing.py        analyse des pages et du JSON (sans dépendance à Home Assistant)
├── coordinator.py    mise à jour horaire et détection des nouveautés
├── config_flow.py    configuration, réauthentification, reconfiguration
└── sensor.py, binary_sensor.py, button.py, calendar.py, todo.py
```

Les tests du parsing n'utilisent que la bibliothèque standard, sur des données
**synthétiques** :

```sh
python tests/test_parsing.py
```

Pour contribuer à un nouveau format de page, fournissez un extrait **anonymisé** du
HTML concerné (noms, identifiants et contenus remplacés).

## Avertissement

Projet personnel, sans lien avec eConcept ni avec les établissements scolaires.
« Ecole En Ligne » est une marque de son éditeur. Utilisez l'intégration avec votre
propre compte et dans le respect des conditions d'utilisation du portail.
Distribué sous [licence MIT](LICENSE), sans garantie.
