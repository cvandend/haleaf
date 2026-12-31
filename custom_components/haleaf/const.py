"""Constants for HALeaf."""

from datetime import timedelta

DOMAIN = "haleaf"
NANOLEAF_DOMAIN = "nanoleaf"

CONF_NANOLEAF_ENTRY = "nanoleaf_entry_id"
CONF_SCENES = "scenes"
CONF_SECONDS = "seconds"
CONF_SHUFFLE = "shuffle"

DEFAULT_PORT = 16021
SUBENTRY_LOOP = "loop"
LOOP_OFF = "off"
MIN_SECONDS = 5
MAX_SECONDS = 24 * 3600

SCAN_INTERVAL = timedelta(seconds=15)
# The scene list rarely changes, so it is read less often than the state.
SCENES_INTERVAL = 60.0

FRONTEND_URL = "/haleaf_static"
