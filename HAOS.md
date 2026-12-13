# A30EN proxy setup for Home Assistant OS

This fork adds conditional local locking for SHP-A30EN. It has been tested with simulated MQTT messages only. An existing HTTPS app command cannot establish the lock's MQTT command format. The relay and commissioning programs are third-party binaries.

## 1. Prepare the LAN

Keep any existing Home Assistant web tunnel. Give HAOS a reserved LAN address. Use a separate hostname under a domain you control, such as `lock.example.com`. Configure **local DNS** so the lock's own resolver returns the HAOS LAN address for this name. A hosts-file entry on a laptop only affects that laptop. If your router cannot set a local record, use a local DNS server with a host override and have DHCP advertise it. Verify resolution on the same Wi-Fi network as the lock.

Do not create a public tunnel route or forward router ports. Cloudflare's [published TCP applications](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/routing-to-tunnel/protocols/) require client software the lock cannot run. The lock needs direct LAN connectivity to HAOS on TCP 18883 and UDP 5683. Allow these from the device network. Keep the observer internal.

## 2. Issue a separate certificate

In Settings → Apps → App store, install the official [Let's Encrypt app](https://github.com/home-assistant/addons/blob/master/letsencrypt/DOCS.md). For a Cloudflare-hosted DNS zone, use a zone-scoped API token with DNS editing permission. Enter the token only in the app. A DNS challenge needs no inbound port or public address record for the lock. If an existing certificate job serves other services, preserve it and use a separate ACME client or an existing suitable certificate.

Example full app configuration with placeholders:

```yaml
domains:
  - lock.example.com
email: owner@example.com
certfile: zigbang-fullchain.pem
keyfile: zigbang-privkey.pem
challenge: dns
dns:
  provider: dns-cloudflare
  cloudflare_api_token: REPLACE_LOCALLY
```

In the app's DNS provider field enter just the two keys under dns. Start the app and verify issuance in its logs. Schedule regular renewal checks by starting the Let's Encrypt app daily with a Home Assistant automation. The relay watches its certificate files for updates.

## 3. Install the external relay

In the App store menu, add this repository under Repositories:

`https://github.com/quintenbuwalda/zigbang_relay`

Install Zigbang Doorlock Relay. Select **proxy**, keep the dedicated certificate filenames above, set both observer credentials and leave CoAP off. Use TCP 18883 and UDP 5683. Start the app, enable start on boot and check for two routes and no bind or certificate errors. This fork uses the upstream 0.1.18 container. Its observer can send commands. Keep TCP 9883 internal. The upstream sample disables upstream certificate verification. The compiled add-on's effective upstream verification setting has not been independently confirmed.

## 4. Install the integration

1. In [HACS → menu → Custom repositories](https://www.hacs.xyz/docs/faq/custom_repositories/) add `https://github.com/quintenbuwalda/zigbang_doorlock` as type **Integration**. Install the fork from the default branch. Install only one copy of the zigbang_doorlock domain.
2. Restart Home Assistant. Open Settings → Devices & services → Add integration → Zigbang Doorlock.
3. Select **External**. Use the automatically detected add-on hostname and port 9883 with the two observer credentials. If detection fails, use the hostname from the app info page. Do not use the public HA URL.
4. HA's account login for cloud metadata is optional. It is separate from the commissioning login. No entities are expected until a device connects.

**Stop here before changing a working door.** The integration can automatically add a dedicated unlock credential when a device connects. Pair only the intended lock. Keep an independent mechanical means of access, a person on site and a verified recovery procedure. HA backups can contain credentials. A Home Assistant backup cannot undo a lock reset.

## 5. Commissioning and verification

The [upstream guide](RELAY_SETUP.md) uses a different lock. Confirm the exact model's pairing, reset effects and recovery instructions first. Do not use the DP960SG button sequence on an A30EN. The [upstream release](https://github.com/3735943886/zigbang_relay/releases/tag/v0.1.18) provides the separate provision program. Review the binary's provenance before entrusting it with account and Wi-Fi credentials.

For a confirmed compatible model, the program takes the app account for continued cloud use, the LAN-resolving relay hostname, ports 18883 and 5683 and the home Wi-Fi credentials. The setup computer joins the lock's temporary Wi-Fi during commissioning. Return it to the home network afterwards. A 1.0.0 handshake denotes the legacy CoAP path, which lacks local control here. Stop if that occurs. A 2.x MQTT handshake still requires device-specific verification.

After the relay shows a connection, verify the correct door, normal app operation and physical state before using HA actions. With someone at the door, use the official app to lock an unlocked, closed door. Check the lock entity in Developer Tools → States for `remote_lock_observed: true`. The client looks for a compatible lock request and subsequent locked event for the same device and service within ten seconds. The message timestamps must be within ten seconds of the HA clock. It persists a per-device capability flag. This is a correlation, not cryptographic proof of command origin. An incompatible command format, missing observer traffic or a different model leaves the action disabled.

With the door safely back in an unlocked, closed state, use Developer Tools → Actions → **Lock** on that entity only. The integration requires an existing registered HA key, a successful wake reply and a fresh lock event within ten seconds. Check the bolt physically. On error, verify the door before any further action. There is no automatic retry or cloud fallback. Proxy mode alone does not demonstrate WAN-independent operation.

## Recovery

Disable any new automations if the result differs from the physical state. Keep the relay running while the lock depends on it. Removing the integration does not restore the original vendor endpoint or necessarily remove its credential. Restore vendor pairing using the model-specific procedure, confirm access and review enrolled keys before retiring the relay.
