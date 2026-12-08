# 📻 Meshtastic Grid Microservice Gateway

A production-grade, containerized microservice pipeline designed to bridge local **Meshtastic LoRa hardware meshes** directly into modern database platforms. It captures real-time data from a USB-tethered radio node, routes payloads via a high-speed Redis broker, provides storage optimizations in MongoDB, and exposes an async API with live WebSockets.

---

## 🏗️ System Architecture

Data flows fluidly through decoupled, event-driven layers:
`Heltec V4 (USB)` ➔ `Python Worker` ➔ `Redis Pub/Sub` ➔ `FastAPI Backend` ➔ `MongoDB (Time-Series)`

*   **`usb-worker`**: Multi-threaded Python listener running the native `meshtastic` API directly against the mapped serial port device.
*   **`redis`**: High-performance, in-memory transport broker routing live data frames via channels (`mesh:messages`, `mesh:telemetry`, `mesh:nodes`).
*   **`backend`**: High-concurrency FastAPI service processing asynchronous ingestion workers, multi-client WebSockets, and database filters.
*   **`mongodb`**: Document storage utilizing high-speed **Time-Series engine collections** (`telemetry_history`) for compact indexing.

---

## 🛠️ Features

*   **Hourly Messaging Filter**: Dedicated engine routes to poll messages captured precisely for the last `1`, `2`, `24`, or `48` hours.
*   **Influx-Style Telemetry Logs**: Highly dense telemetry collection archiving battery percentages, voltage fluctuations, and signal properties (`SNR`).
*   **Active Routing Engine**: Background routing daemon polling and broadcasting grid node changes across the mesh topology every 60 seconds.
*   **Duplication Protection**: Signature-based upsert execution checking unique message fingerprints before archival to protect database integrity.

---

## 🔌 Hardware Setup & Local CLI Testing

Before running the automated Docker cluster, utilize these terminal routines directly on your Linux host laptop to identify the USB hardware interface and verify standard radio behavior.

### 1. Find Device Connected via USB
Ensure your Meshtastic device is plugged into your laptop via a secure USB data cable. Check for standard active serial mount ports:
```bash
ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null
```
To check system bus footprints, poll USB identifiers:
```bash
lsusb
```
When debugging a **Heltec V4** board, look specifically for this identifier string line inside the `lsusb` list payload:
```text
Espressif USB JTAG/serial debug unit
```

### 2. Device Information Lookups
Extract node information summaries directly through the device interface using the `meshtastic` package library on your host:
```bash
meshtastic --port /dev/ttyACM0 --info
```
To quickly determine your current radio module type configuration, pipe your info block directly into `grep`:
```bash
meshtastic --port /dev/ttyACM0 --info | grep hwModel
```

### 3. Grid Routing Table Discovery
To list all visible heard nodes saved inside your local hardware device trace log:
```bash
meshtastic --port /dev/ttyACM0 --nodes
```

### 4. Transmit Direct Text Messages via Host CLI
Send a direct target frame payload out to a designated short or long name address destination grid node (e.g., `'quadro'`):
```bash
meshtastic --port /dev/ttyACM0 --dest "quadro" --sendtext "Hello quadro, checking in from my Linux laptop!"
```
*(Note: Remember to substitute single quotes around hexadecimal ID strings, e.g., `'!f66f1f30'`, if you are targeting a direct hardware address value to prevent shell character conflicts.)*

---

## 🚀 Building & Running Containers

With hardware detection checked and set up, use Docker Compose to orchestrate your persistent microservice tier.

### 1. Device Group Permissions Link
Ensure your current profile can interact with local dial-out channels:
```bash
sudo usermod -a -G dialout $USER
```
*(Log out and log back in for this permission adjustment to apply).*

### 2. Launch the Application Stack
Execute the following to cleanly rebuild files and launch your containers concurrently:
```bash
docker compose up --build
```
Verify inside the standard log outputs that the `mesh_usb_worker` successfully latches onto your mapped hardware endpoint (`/dev/ttyACM0`).

---

## 🧪 API Verification

The system automatically generates dynamic OpenAPI endpoints upon deployment.

1. Open the React dashboard (note the ports come from `.env`):
   👉 **Dashboard: `http://localhost:3055`**
   👉 **API docs: `http://localhost:8055/docs`**

   > ⚠️ `8055` is the **API-only** port and serves JSON. The dashboard is served by the
   > `frontend` container on `3055`. Opening `http://localhost:8055/` shows service info,
   > not the UI.

2. **Test Chat Logs Lookup**: Target `GET /api/messages/history` and enter an hourly parameter value (`1`, `2`, `24`, or `48`) to pull recent message arrays out of MongoDB.
3. **Test Telemetry History**: Target `GET /api/telemetry/history` specifying a `node_id` and a time parameter (`1h`, `24h`, `48h`, `7d`) to receive hardware metrics.
