# HALeaf

Home Assistant integration for Nanoleaf Matter WiFi Essentials lights: scenes, community scenes and timed scene loops, with a dashboard card.

Tested on Holiday String Lights NL71K2, firmware 5.2.59. Other models with the same [Open API](https://nanoleaf.atlassian.net/wiki/spaces/nlapid/pages/2296381472) (NL72, NL73, NL75) should work, untested. Not affiliated with Nanoleaf.

<p>
  <img src="https://raw.githubusercontent.com/cvandend/haleaf/main/docs/card.png" alt="HALeaf card: current scene, loops, My Scenes and Community" width="300">
  <img src="https://raw.githubusercontent.com/cvandend/haleaf/main/docs/loop.png" alt="Loop editor with three scenes selected" width="300">
</p>

<!-- ha-marketplace:exclude-start -->

## Install

Requires Home Assistant 2026.10 or later.

[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=cvandend&repository=haleaf&category=integration)

Without the button: add `https://github.com/cvandend/haleaf` as a custom repository, type *Integration*, in the Marketplace (HACS before 2026.11). Install HALeaf and restart Home Assistant.

<!-- ha-marketplace:exclude-end -->

## Setup

[![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=haleaf)

Or *Settings > Devices & services > Add integration > HALeaf*.

Lights on the same network are discovered (zeroconf, `_nanoleafapi._tcp`). If not, add them by IP address and port (default 16021).

### Pairing

HALeaf uses its own token. It does not read the credentials of other integrations.

1. Pair the lights over Matter, so they are on the WiFi network and in the Nanoleaf app.
2. In the Nanoleaf app, open *Device Settings > Advanced Settings* and turn on **Enable API**.
3. Tap **Connect to API**, then **Enable**. This opens a 30 s window.
4. Within that window, submit the HALeaf form. In the manual form, leave the token empty.

If the address of discovered lights changes, HALeaf follows.

To request a token by hand, send a POST within the window (opening the address in a browser sends a GET):

```sh
curl -X POST http://<ip>:16021/api/v1/new
```

The reply holds the token: `{"auth_token": "..."}`.

## Card

```yaml
type: custom:haleaf-card
entity: select.<device>_scene
community: true   # optional, false hides community scenes
```

The integration registers the card as a dashboard resource. With resources in YAML mode it is loaded as an extra module instead. After installing, reload the browser; in the companion app, close and reopen the app.

- **My Scenes**: scenes stored on the lights.
- **Community**: Nanoleaf's featured and community scenes, by downloads. Tap to play, `+` to store on the lights.
- **Loops**: tap *New loop*, then scenes from either section in playing order; set time per scene and shuffle.

Storing scenes and editing loops requires an admin user.

## Entities

| Entity | Function |
|---|---|
| `light` | On/off, brightness, color; stored scenes as effects |
| `select … scene` | Stored scenes |
| `select … loop` | Active loop, `off` to stop |
| `button … next_scene` | Next scene of the loop, or of the stored scenes |

```yaml
action: select.select_option
target:
  entity_id: select.<device>_loop
data:
  option: Evening mix
```

## Behavior

- Picking a scene or color stops the loop, also from the Nanoleaf app.
- A loop pauses while the lights are off and survives restarts and power cuts.
- Community scenes in a loop are kept in Home Assistant; playing them needs no internet and no room on the lights.
- Motions the lights do not have (light panel scenes) are replaced by *Random* with the same colors.
- State is polled every 15 s; the API has no push events.
- Community search uses `my.nanoleaf.me`, an undocumented API. The request holds the search text only. Everything else is local.

<!-- ha-marketplace:exclude-start -->

## Tests

```sh
pip install -r requirements_test.txt \
  -c https://raw.githubusercontent.com/home-assistant/core/2026.10.4/homeassistant/package_constraints.txt
pytest
```

<!-- ha-marketplace:exclude-end -->
