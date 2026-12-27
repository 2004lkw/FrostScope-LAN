[FrostScope](../README.md) / [User guide](guide.md)

# UniFi Insights

Add device names, MAC addresses and wireless readings to [Full network](guide.md#full-network-and-network-map). This optional integration reads data from your local consoles. It leaves the scan scope, device configuration and DNS records unchanged.

![Sample UniFi clients with individual MAC copy buttons, signal bars and Wi-Fi bands](images/unifi.jpg)

## Connect a console

1. Enable **Settings → Plugins → UniFi Insights** and save. Open **Tools → UniFi Insights → Add console**.
2. Create a local key in **UniFi Network → Integrations**. Grant the minimum access needed to read sites and clients. See [Ubiquiti’s API guide](https://help.ui.com/hc/en-us/articles/30076656117655-Getting-Started-with-the-Official-UniFi-API). A Site Manager cloud key will not work here.
3. Enter a location name, the console’s private IPv4 address, an optional HTTPS port and the local Network key. Use a trusted connection to FrostScope when entering credentials.
4. For a self-signed certificate, select **Read fingerprint**. Compare the SHA-256 value with the console certificate independently before pasting it in. The fingerprint lookup sends no API key.
5. Choose **Test connection**, then **Save console**. Repeat for each location. If you change the address or certificate fingerprint, enter the key again.

There is no fixed console limit. FrostScope refreshes up to three consoles at a time. Use **Refresh all**, refresh one console, or turn off **Refresh every 15 minutes** for manual updates.

## Find a client

FrostScope hides a trailing pair such as `ab:0f` in a UniFi name only when it matches the last two bytes of that device’s MAC. The original name stays in the cache. Custom names and DNS records are unchanged.

Search by name, location, model, MAC address, vendor or band. **Wi-Fi clients** shows wireless devices. **Wi-Fi · 1–2 bars** narrows the list to weak signals. An orange dot on the network map marks a connected UniFi device. The normal scan status remains independent.

**Full network** and **UniFi Insights** show three separate columns. Multiple connected clients at the same IP each get their own row.

| Column | How to use it |
| --- | --- |
| MAC address | Select the copy icon to copy only the address. If clipboard access is blocked, use your browser’s Copy command on the selected text. |
| Signal | Read the 1–5 bar score. Select the IP for the measurement in dBm and its observation time. |
| Band | View the reported 2.4, 5 or 6 GHz connection. |

You can include these fields in CSV or HTML exports and review previous readings in [30-day history](guide.md#30-day-history).

### MAC vendors

The name under each MAC comes from the bundled [IEEE public listings](https://standards.ieee.org/products-programs/regauth/). Select the IP to see the organizationally unique identifier (OUI) or a more specific 28-bit or 36-bit prefix. FrostScope uses the longest match, including for previously saved scans. It never sends MAC addresses to a lookup service.

The registered company may have made the network adapter rather than the device. **Locally assigned** can indicate a randomized address. **Private registration** means the registry withholds the name. **Unknown vendor** means the bundled list had no match.

### Signal scale

FrostScope uses this scale based on [Ubiquiti’s signal guidance](https://help.ui.com/hc/en-us/articles/32064585817495-WiFi-Troubleshooting-Guide). Each reading reflects the last refresh.

| Bars | Signal in dBm |
| --- | --- |
| 5 | −60 or stronger |
| 4 | −70 to −61 |
| 3 | −75 to −71 |
| 2 | −80 to −76 |
| 1 | Below −80 |

## Missing or stale data

- **Unavailable** means the console did not supply the reading. Supported fields depend on the Network version and key permissions. FrostScope can make one extra read-only client statistics request per site using the same key. It matches by site and MAC, or a unique same-site IP when the client lacks a MAC.
- **Cached** device details remain visible after a failed refresh. A failed poll or 30 minutes without a fresh observation clears connected status. Wired, disconnected and stale clients show no live wireless readings.
- **Check mapping** flags a mapping that needs review, such as duplicate MAC addresses or differing DNS records. The add-on keeps arrivals, moves and renames for 30 days after its first comparison.

FrostScope reads visible sites, connected clients, adopted devices and supported A and CNAME policies. It shows only in-scope, non-excluded IPv4 addresses. An unsupported optional endpoint can produce a warning while the other data remains available.

## Disable or remove a console

Turning the add-on off hides its fields and tools and stops refreshes. Removing a console clears its live cache and saved key. Historical snapshots can retain older observations until they expire.

Protect `/data/unifi-controllers.enc` and `/data/unifi-controllers.key` together. [Database backups](maintenance.md#backups) contain cached inventory and exclude console keys. Preserve the whole volume to keep your connections.
