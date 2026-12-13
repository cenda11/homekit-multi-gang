# Changelog

## 0.1.6

- Show a HomeKit pairing QR code, with the setup code, in a notification titled HomeKit Multi-Gang Pairing.
- Advertise the bridge under the name chosen in Home Assistant.
- On setup, show example names, the detected address, and the next free bridge port as placeholders. Leave the address and port blank to keep that choice. The suggestion skips ports saved by another HomeKit bridge and any port this host cannot open.
- After pairing, and when editing a service, explain that Apple Home may briefly show Switch, Switch 2, Switch 3 until it accepts each entity name.
- On setup and when editing a service, set an Apple Home name for each entity. The field is labeled with the entity ID, a blank field keeps the Home Assistant name, and tiles may share a name.
- Stop serving the pairing QR image after the bridge is paired or unloaded.
- Load a bridge that was paired on an earlier version.

## 0.1.5

- Use each entity's Home Assistant friendly name as the suggested Apple Home name.

## 0.1.4

- Edit the gang list on an existing bridge. Each gang keeps its HomeKit service ids across reorders, and a removed gang's ids stay reserved.
- Accept on/off lights as well as switches and input booleans.

## 0.1.3 (prerelease)

- Publish switch labels after the first paired accessory read and a 30-second setup grace period. Keep existing pairings and switch IDs intact.
- Prevent bridge unload from closing Home Assistant’s shared mDNS responder.

## 0.1.2 (first public prerelease candidate)

- Expose each switch label as a HomeKit configured name, preserving existing service and characteristic IDs. Verified on an existing Apple Home pairing after upgrade.
- Use Home Assistant’s shared mDNS responder so the bridge can reload without disrupting other HomeKit bridges. Verify persistence across reload and Core restart.
- Package one grouped accessory with independently controlled switches, with documented installation, troubleshooting and local tests.

The 0.1.0 and 0.1.1 builds were private prototypes, not public releases.
