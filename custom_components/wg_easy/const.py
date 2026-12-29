DOMAIN = "wg_easy"
DEFAULT_POLL_INTERVAL = 30
DEFAULT_ONLINE_TIMEOUT_MINUTES = 5  # legacy, kept only for one-time migration
DEFAULT_ONLINE_TIMEOUT_SECONDS = 300
CONF_ONLINE_TIMEOUT_MINUTES = "online_timeout_minutes"  # legacy option key
CONF_ONLINE_TIMEOUT_SECONDS = "online_timeout_seconds"

CONF_API_VERSION = "api_version"
CONF_RESOLVED_API_VERSION = "resolved_api_version"
API_VERSION_AUTO = "auto"
API_VERSION_V14 = "v14"
API_VERSION_V15 = "v15"
API_VERSIONS = [API_VERSION_AUTO, API_VERSION_V14, API_VERSION_V15]

CONF_VERIFY_SSL = "verify_ssl"
DEFAULT_VERIFY_SSL = True

PLATFORMS = ["sensor", "binary_sensor", "switch"]

# Optional wg-easy v15 admin account, used only for the per-peer enable/disable
# switches (v15 has no token-secured write API; the admin REST API uses the
# login via HTTP Basic auth). v14 switches reuse the existing v14 password.
CONF_V15_USERNAME = "v15_username"
CONF_V15_ADMIN_PASSWORD = "v15_admin_password"

SERVER_DEVICE_ID = "wireguard_server"
ENTITY_ID_PREFIX = "wg"

SUMMARY_SENSORS = ("configured", "enabled", "connected")


def summary_unique_id(entry_id: str, kind: str) -> str:
    """Return the unique ID of a summary sensor, different for every server."""
    return f"{entry_id}_server_{kind}"
