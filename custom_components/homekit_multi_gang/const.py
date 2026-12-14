"""Constants for HomeKit Multi-Gang."""

DOMAIN = "homekit_multi_gang"
NAME = "HomeKit Multi-Gang"
VERSION = "0.1.6"
CONF_ENTITIES = "entities"
CONF_MEMBERS = "members"
CONF_SERVICE_IDS = "service_ids"
CONF_LABELS = "labels"
CONF_ADDRESS = "address"
DEFAULT_PORT = 51840
MIN_GANGS = 2
MAX_GANGS = 8
GROUP_AID = 2
SUPPORTED_DOMAINS = ("switch", "input_boolean", "light")
MAX_PENDING_COMMANDS = 32
