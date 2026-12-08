import os
import sys
import time
import json
import redis
from pubsub import pub
import meshtastic
import meshtastic.serial_interface
import threading

# Import our shared data contract cleanly thanks to PYTHONPATH=/app
from models.telemetry import NodeMetrics, MeshMessage, MeshNodeInfo

# Initialize Redis Connection
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
SERIAL_PORT = os.getenv("SERIAL_PORT", "/dev/ttyACM0")

print(f"Connecting to Redis at {REDIS_HOST}...", flush=True)
r = redis.Redis(host=REDIS_HOST, port=6379, db=0, decode_responses=True)


# Callback for Node Telemetry Tracking
def on_receive_telemetry(packet, interface):
    try:
        from_id = packet.get("fromId")
        decoded = packet.get("decoded", {})

        # Check if packet contains standard device metrics (Battery, Voltage, etc.)
        if decoded.get("portnum") == "TELEMETRY_APP":
            telemetry_data = decoded.get("telemetry", {})
            device_metrics = telemetry_data.get("deviceMetrics", {})

            if not device_metrics:
                return

            # Extract metrics safety default values
            metrics = NodeMetrics(
                node_id=str(from_id),
                battery_level=int(device_metrics.get("batteryLevel", 0)),
                voltage=float(device_metrics.get("voltage", 0.0)),
                snr=float(packet.get("rxSnr", 0.0)),
                channel_utilization=float(
                    telemetry_data.get("channelUtilization", 0.0)
                ),
                timestamp=time.time(),
            )

            # Serialize cleanly with Pydantic
            payload = metrics.model_dump_json()

            # Persist latest state in Redis Cache for rapid UI lookups
            r.set(f"node:{metrics.node_id}:latest", payload)

            # Broadcast on Redis Pub/Sub channel for FastAPI to consume instantly
            r.publish("mesh:telemetry", payload)
            print(f"📡 Telemetry Broadcasted for Node {metrics.node_id}", flush=True)

    except Exception as e:
        print(f"❌ Error parsing telemetry packet: {e}", file=sys.stderr, flush=True)


# Callback for Incoming Text Messages
# 📩 Update the text callback to check for BOTH naming variations
def on_receive_text(packet, interface):
    try:
        decoded = packet.get("decoded", {})
        portnum = decoded.get("portnum")

        # Catch older string variations or newer App-suffixed formats securely
        if portnum in ["TEXT_MESSAGE", "TEXT_MESSAGE_APP"]:
            raw_payload = decoded.get("payload", b"")
            text_str = (
                raw_payload.decode("utf-8")
                if isinstance(raw_payload, bytes)
                else str(raw_payload)
            )

            msg = MeshMessage(
                sender_id=str(packet.get("fromId", "Unknown")),
                receiver_id=str(packet.get("toId", "Unknown")),
                text=text_str,
                timestamp=time.time(),
            )

            payload = msg.model_dump_json()

            # Broadcast the live text message over Redis Pub/Sub
            r.publish("mesh:messages", payload)
            print(
                f"📩 Message Broadcasted from {msg.sender_id}: {msg.text}", flush=True
            )

    except Exception as e:
        print(f"❌ Error parsing text packet: {e}", file=sys.stderr, flush=True)


# 🗺️ Fix the comparison crash loop inside the worker thread
def broadcast_node_list(interface):
    """Background loop that collects and broadcasts reachable node metadata."""
    while True:
        try:
            if interface.isConnected:
                nodes_data = []
                current_time = time.time()

                # Loop through Meshtastic's internal database of heard nodes
                for node_num, raw_node in interface.nodes.items():
                    user_info = raw_node.get("user", {})

                    # Determine online status (heard in the last 15-20 minutes)
                    # 🛡️ DEFENSIVE FIX: Fallback to 0 if lastHeard is None or missing entirely
                    last_seen_raw = raw_node.get("lastHeard")
                    last_seen = (
                        float(last_seen_raw) if last_seen_raw is not None else 0.0
                    )

                    is_online = (
                        (current_time - last_seen) < 1200 if last_seen > 0 else False
                    )

                    node_info = MeshNodeInfo(
                        node_id=str(raw_node.get("num", node_num)),
                        long_name=str(user_info.get("longName", f"Node {node_num}")),
                        short_name=str(user_info.get("shortName", "???")),
                        macaddr=str(user_info.get("macaddr", "Unknown")),
                        hardware_model=str(user_info.get("hwModel", "Unknown")),
                        last_seen=last_seen,
                        is_online=is_online,
                    )
                    nodes_data.append(node_info.model_dump())

                # Broadcast the complete array stringified to Redis Cache and Pub/Sub
                payload_str = json.dumps(nodes_data)
                r.set("mesh:nodes:latest", payload_str)
                r.publish("mesh:nodes", payload_str)
                print(
                    f"🗺️ Discovered {len(nodes_data)} total nodes in routing database. Sync complete.",
                    flush=True,
                )

        except Exception as e:
            print(
                f"❌ Error compiling node map database layout: {e}",
                file=sys.stderr,
                flush=True,
            )

        time.sleep(60)  # Poll and refresh layout mapping once every minute


# Callback function to trigger live node broadcasts
def on_node_updated(node, interface):
    """Fires instantly the millisecond any node changes status or is discovered."""
    try:
        print(
            f"🗺️ Node state shift detected for Node Num: {node.get('num')}. Triggering sync...",
            flush=True,
        )

        # We call the exact logic you already wrote to compile and publish the latest array
        # To reuse it cleanly, let's wrap it up or trigger an instant poll execution
        # (Alternatively, you can just manually invoke your existing broadcast logic here)
        send_immediate_node_update(interface)
    except Exception as e:
        print(f"❌ Error handling live node updates: {e}", file=sys.stderr, flush=True)


# Helper function extracted from your loop to prevent duplicate code lines
def send_immediate_node_update(interface):
    nodes_data = []
    current_time = time.time()
    for node_num, raw_node in interface.nodes.items():
        user_info = raw_node.get("user", {})
        last_seen_raw = raw_node.get("lastHeard")
        last_seen = float(last_seen_raw) if last_seen_raw is not None else 0.0
        is_online = (current_time - last_seen) < 1200 if last_seen > 0 else False

        node_info = MeshNodeInfo(
            node_id=str(raw_node.get("num", node_num)),
            long_name=str(user_info.get("longName", f"Node {node_num}")),
            short_name=str(user_info.get("shortName", "???")),
            macaddr=str(user_info.get("macaddr", "Unknown")),
            hardware_model=str(user_info.get("hwModel", "Unknown")),
            last_seen=last_seen,
            is_online=is_online,
        )
        nodes_data.append(node_info.model_dump())

    payload_str = json.dumps(nodes_data)
    r.set("mesh:nodes:latest", payload_str)
    r.publish(
        "mesh:nodes", payload_str
    )  # 🔌 This kicks the React UI through the WebSocket instantly!


def listen_for_outbound_messages(interface):
    """Listens to Redis for outbound commands and transmits them over the air via LoRa."""
    # Create a local synchronous Redis client connection inside the worker thread
    local_redis = redis.Redis(host=REDIS_HOST, port=6379, db=0, decode_responses=True)
    pubsub = local_redis.pubsub()
    pubsub.subscribe("mesh:outbound")

    print("🛰️ Outbound radio command queue listener running...", flush=True)

    for message in pubsub.listen():
        if message["type"] == "message":
            try:
                cmd = json.loads(message["data"])
                dest_id = cmd["dest"]
                text_payload = cmd["text"]

                if interface.isConnected:
                    print(
                        f"📡 Transmitting over-the-air to target [{dest_id}]: {text_payload}",
                        flush=True,
                    )

                    # Convert hex target string like "!f66f1f30" to internal numeric representation safely
                    if dest_id.startswith("!"):
                        try:
                            target = int(
                                dest_id[1:], 16
                            )  # Converts "!f66f1f30" to 4134477616
                        except ValueError:
                            target = dest_id
                    else:
                        try:
                            target = int(
                                dest_id
                            )  # Converts string "4134477616" to 4134477616
                        except ValueError:
                            target = dest_id

                    # Dispatch via the connected hardware radio node
                    interface.sendText(
                        text=text_payload,
                        destinationId=target,
                        wantAck=True,
                        wantResponse=True,
                    )
                    print(
                        f"✅ Text message queued in radio TX register successfully.",
                        flush=True,
                    )
            except Exception as e:
                print(
                    f"❌ Failed to dispatch outbound serial payload execution: {e}",
                    file=sys.stderr,
                    flush=True,
                )


# Main Event Loop Execution
def main():
    print(f"⚡ Initializing Meshtastic Link on {SERIAL_PORT}...", flush=True)

    while True:
        try:
            # Connect to Heltec V4. devPath specifies our mapped USB port
            interface = meshtastic.serial_interface.SerialInterface(devPath=SERIAL_PORT)

            # Bind the Meshtastic library events to our parsing callbacks
            pub.subscribe(on_receive_telemetry, "meshtastic.receive")
            pub.subscribe(on_receive_text, "meshtastic.receive")
            pub.subscribe(on_node_updated, "meshtastic.node.updated")

            my_info = interface.getMyNodeInfo()
            print(
                f"✅ Connected to Local Node! ID: {my_info.get('myNodeNum')}",
                flush=True,
            )

            # Start node lookup database loop worker thread
            node_thread = threading.Thread(
                target=broadcast_node_list, args=(interface,), daemon=True
            )
            node_thread.start()

            outbound_thread = threading.Thread(
                target=listen_for_outbound_messages, args=(interface,), daemon=True
            )
            outbound_thread.start()

            # Keep the worker script alive while the library processes incoming serial ticks
            while interface.isConnected:
                time.sleep(1)

        except Exception as e:
            print(
                f"⚠️ Connection dropped or hardware missing. Retrying in 5 seconds... ({e})",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(5)


if __name__ == "__main__":
    main()
