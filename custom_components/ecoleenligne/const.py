"""Constantes de l'intégration Ecole En Ligne."""

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "ecoleenligne"

CONF_BASE_URL = "base_url"
CONF_ETP = "etp"
CONF_URL = "url"

# Exemple affiché dans l'aide du formulaire (fictif).
EXAMPLE_URL = "https://www8.ecoleenligne.be/V01234-56a/"

UPDATE_INTERVAL = timedelta(minutes=60)
# Après un échec (réseau, DNS, portail indisponible) : nouvel essai après 5 min,
# puis 10, 20, 40 min, sans jamais dépasser l'intervalle normal.
RETRY_INTERVAL = timedelta(minutes=5)
PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CALENDAR,
    Platform.SENSOR,
    Platform.TODO,
]

STORAGE_VERSION = 1
MAX_SEEN = 3000

EVENT_NOUVELLE_COTE = f"{DOMAIN}_nouvelle_cote"
EVENT_NOUVEAU_DEVOIR = f"{DOMAIN}_nouveau_devoir"
EVENT_NOUVELLE_EVALUATION = f"{DOMAIN}_nouvelle_evaluation"
EVENT_NOUVELLE_COMMUNICATION = f"{DOMAIN}_nouvelle_communication"
EVENT_NOUVELLE_ABSENCE = f"{DOMAIN}_nouvelle_absence"
EVENT_NOUVEAU_RESULTAT = f"{DOMAIN}_nouveau_resultat"
EVENT_NOUVELLE_NOTE_BULLETIN = f"{DOMAIN}_nouvelle_note_bulletin"
EVENT_NOUVEAU_DOCUMENT = f"{DOMAIN}_nouveau_document"
EVENT_NOUVEAU_MESSAGE = f"{DOMAIN}_nouveau_message"
EVENT_NOUVEL_EVENEMENT = f"{DOMAIN}_nouvel_evenement"
