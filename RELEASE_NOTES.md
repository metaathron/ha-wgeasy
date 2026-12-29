## v1.4.0

### Added

- Long-term statistics of the numbers of configured, enabled and connected peers. They start with this version, older values are not added.

## v1.3.2

### Changed

- The declared minimum is Home Assistant 2025.8, which the options dialog has already needed.

## v1.3.1

### Fixed

- wg-easy v14: the login is no longer stored together with the cookies of other integrations. It could be sent to other services on the same hostname, and two servers on one hostname logged each other out.
- Changed options are applied right away instead of after a restart.
- The address of the server can be changed in **Reconfigure**.
- With more than one server, each has its own summary sensors. Existing sensors keep their history.
- The transfer rate of an idle peer drops to zero instead of keeping the last value.
- An entity has a state right after its entity ID is changed.
- A server that does not answer in time is reported as a connection problem, after 30 seconds instead of five minutes.
- Removing a peer no longer leaves a warning in the log.

## v1.3.0

### New

- When wg-easy refuses the token or password, Home Assistant asks for a new one.
- Diagnostics can be downloaded from the page of the integration. Names, keys and addresses of peers are hidden.
- Entity names are translated to Czech. Entity IDs do not change.

### Fixed

- wg-easy v14: a restart of wg-easy no longer makes the entities unavailable until the next update.

### Changed

- The token and password fields hide their value; the eye icon shows it.
- Devices of removed peers are deleted without the device registry calls that Home Assistant removes in future versions.

### Development

- The installation steps in the README are hidden in the Home Assistant Marketplace.
- Tightened the permissions of the GitHub workflows, pinned the actions they use and added a security policy.
- Added linting and more tests, unified the test environment with the other integrations.

## v1.2.0

### What's new

#### Peer enable/disable switches

Every peer now has an **enabled** switch that enables or disables it on the wg-easy server, the same as the toggle in the web UI. Works with both wg-easy **v14** and **v15**.

- **v14:** works out of the box, using the password you already entered.
- **v15:** needs your wg-easy **admin username and password**. They are requested in a new, optional third setup step (also available via *Reconfigure*) and are verified before saving. If you leave the password empty, no switches are created and the integration stays read-only.
- Accounts with two-factor authentication can't be used for the v15 switches, and neither can servers running with `DISABLE_PASSWORD_AUTH`. In both cases you get a clear error message.
- Enabling an expired peer is refused by wg-easy until its expiration date is changed there.

#### Other changes

- New integration icon and logos.
- Releases are now published as a `wg_easy.zip` asset.
- Added automated tests and CI (tests, hassfest, HACS validation) and Dependabot.
- English and Czech translations for the new setup step and errors.

### Upgrade notes

To get switches on v15, open the integration, choose **Reconfigure** and fill in the admin account in the last step.

## v1.1.2

### Fixed

- **v15 detection during setup was unreliable**: non-wg-easy server could wrongly be detected as v15. The `/metrics/json` probe response is now validated correctly, so detection works both ways.
- **Error message**, distinct messages were added for different errors, so the form tells you what has actually happened.
- **Setup and options screens showed raw text like `api_version`, `verify_ssl`, `not_wg_easy` instead of readable labels.** The integration was missing its `translations/` directory, which Home Assistant requires for custom integrations — `strings.json` alone isn't read at runtime. Added `translations/en.json` and `translations/cs.json`.

### Added

- **Czech translation** for the full setup and options flow.

### Compatibility notes

- No breaking changes. Bugfix and localization release only.

## v1.1.1

### Added

- **Two-step setup.** Configuring the integration is now: (1) server address + API version, (2) exactly one credential field (password for v14, token for v15).
  - Step 1 runs an unauthenticated probe against `{address}/api/release` before showing any credential field. wg-easy v14 exposes this endpoint unauthenticated and returns its version as a bare string; v15's rewrite has no route there at all — so this reliably tells the two apart, and a bad address or unreachable server is reported immediately, before you're asked for anything sensitive.
- **Optional SSL certificate verification toggle**, on by default. Turn it off only for wg-easy servers behind a self-signed certificate on a trusted network. Applies consistently to the setup probe, the credential check, and ongoing polling.
- **Inline setup help** under the token/password fields, explaining where each value comes from.

### Fixed

- **v14 peers were missing their IPv4 address.** `_normalize_payload()` only looked for v15's `ipv4Address` field; v14's real API (confirmed against its source) exposes the address as a plain `address` field, which wasn't being read. Fixed by adding it to the fallback chain. `ipv6Address` correctly stays empty on v14 — it has no IPv6 client concept at all.
- **v15 setup failing with "Invalid JSON response: Expecting value: line 1 column 1 (char 0)".** wg-easy v15 has no general Bearer-token JSON API; the only Bearer-secured endpoint is the metrics feature, and its JSON variant lives at `{address}/metrics/json`. Previously the configured address was used as-is, so entering just the base server address hit the web UI's HTML page instead. The integration now appends `/metrics/json` automatically (handling reverse-proxy subpaths like `https://host/wireguard` correctly), so entering just the base address works.
- **`endpoint`/`ipv6 address` sensors permanently unavailable on v14.** These are now created disabled-by-default instead of enabled-but-always-empty, based purely on whether a value is present when the entity is first created (no hard-coded version check) — so `ipv4Address` stays enabled on both versions, only the fields v14 genuinely doesn't provide start out disabled. You can still enable them by hand.

### Compatibility notes

- No breaking changes for existing v15 users — everything above is either additive or auto-migrated on first load after upgrading.
- Reconfiguring an existing entry now goes through the new two-step flow as well.

## v1.1.0

### Added

- **wg-easy v14 support, alongside v15.** The integration now works with both major wg-easy API generations:
  - **Auto-detect** (default): tries whichever credential you've filled in — password first (v14), then token (v15) — and keeps the first one that connects.
  - **Manual override**: pick `v14` or `v15` explicitly in the config flow if you already know your server's version; manual selection only tries that method and won't silently fall back to the other.
  - Existing installs (configured before this release) are migrated automatically to explicit `v15` mode on first load — no reconfiguration needed.
- **Inline setup help.** The config flow now explains, directly under the token and password fields, what each value is and where to find it (wg-easy web UI login password for v14; the Metrics Bearer Password from Admin Panel → General for v15).
- **README guidance** on which wg-easy version you're likely running, including a note that wg-easy's `ghcr.io/wg-easy/wg-easy:latest` Docker tag currently still points at v14, not v15 (see [wg-easy/wg-easy#2167](https://github.com/wg-easy/wg-easy/issues/2167)) — so if you're unsure, `auto` is the safer choice.

### Changed

- **Online-timeout option is now specified in seconds, not minutes** (`online_timeout_seconds` replaces `online_timeout_minutes`). Existing config entries are migrated automatically — the stored minute value is multiplied by 60 and written back once, so behavior is unchanged and no action is required.
- **Reduced unnecessary work on every poll:**
  - The coordinator now skips re-parsing the JSON payload when the server returns a byte-identical response to the previous poll.
  - Sensors and binary sensors skip pushing a new state to Home Assistant when neither the value nor availability changed since the last update.
  - Net effect: fewer CPU cycles and fewer recorder/history writes on quiet WireGuard servers, with no change in what data is ultimately shown.

### Compatibility notes

- No breaking changes for existing v15 users - everything above is either additive or auto-migrated.
- The `endpoint` peer attribute is kept (unlike the community PR this work is based on, which removed it); it's simply `None` on v14 servers that don't expose it.

### Credits

Builds on the wg-easy v14 compatibility work from PR #3 by [zevele](https://github.com/zevele), restructured to keep v15 support alongside it rather than replacing it.

## v1.0.0

Initial release for HACS.
