# Journal des versions

## Non publié

- Nouvel exemple facultatif `dashboard_portail.yaml` : tableau de bord au look du
  portail (tuiles à carré de couleur, liseré ou bandeau coloré par bloc, liens en bas
  de carte, carte Absences), avec card-mod et vertical-stack-in-card. L'exemple
  `dashboard.yaml` en cartes natives reste la référence.

## 0.4.1

- Après un échec de lecture du portail (coupure réseau ou DNS, portail indisponible),
  l'intégration réessaie après 5 minutes, puis 10, 20 et 40 minutes, au lieu
  d'attendre l'heure suivante. Le rythme horaire reprend dès qu'une lecture réussit.
  Corrige des entités restées « indisponibles » pendant près d'une heure quand le
  réseau n'était pas prêt au redémarrage de Home Assistant.
- Le message d'erreur dans le journal indique le délai avant le prochain essai.
- Nouvel exemple `automation_lecture_portail.yaml` et section « Moins de connexions »
  du README : une seule lecture du portail par jour au lieu d'une par heure, pour
  éviter un e-mail de connexion du portail toutes les heures.
- La notification du soir d'exemple prend son heure dans l'assistant « École –
  heure de la notification » ; le tableau de bord d'exemple a une tuile pour la
  régler.

## 0.4.0

- Nouveau calendrier par enfant **Jours à la maison** : week-ends, congés, jours
  fériés et journées pédagogiques, regroupés en périodes, pour automatiser la maison
  (chauffage, réveils...) selon les jours d'école.
- La notification du soir d'exemple reconnaît aussi « Vavances » (faute de frappe vue
  sur un portail) pour ne pas rappeler la signature pendant l'été.
- Tableau de bord d'exemple réorganisé : ligne de tuiles puis trois colonnes colorées,
  sans vide entre les blocs.
- Maquette du tableau de bord (données fictives) dans le README.

## 0.3.0

- **Tableau de bord** : capteur *Bulletin* (moyenne de la dernière période, notes par
  matière) et *Unités évaluées* (niveaux A à D par unité d'apprentissage, avec les
  commentaires des professeurs).
- **Suivi des progrès** : capteur *Dernier résultat* (niveau, cote, remarque, critères).
- **Espace de travail** : capteur *Documents* avec lien vers chaque document.
- **Messagerie** : liste de la boîte de réception dans le capteur *Messages non lus*
  (les messages ne sont jamais ouverts, ils restent donc « non lus » sur le portail).
- **Calendrier scolaire** : nouvelle entité calendrier (congés, journées pédagogiques,
  réunions...) et liste des prochains événements dans *Événements du calendrier*.
- Nouveaux événements : `ecoleenligne_nouveau_resultat`, `_nouvelle_note_bulletin`,
  `_nouveau_document`, `_nouveau_message`, `_nouvel_evenement`.
- Les rubriques lourdes (tableau de bord, suivi des progrès) sont relues toutes les 6 h.

## 0.2.0

- Boutons de signature du journal de classe (semaine en cours, semaine précédente).
- Capteur binaire *Journal de classe signé*.

## 0.1.0

- Première version : journal de classe (calendrier, liste de devoirs), devoirs et
  évaluations à venir, cotes, absences, comportement, compteurs du menu (messages,
  frais, calendrier), événements pour les nouveautés.
