import os
import sys
import json
import time
import asyncio
from typing import List
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import redis.asyncio as aioredis  # Async Redis driver
from datetime import datetime

# Data Contracts
from models.telemetry import NodeMetrics, MeshMessage, OutboundMessageRequest

app = FastAPI(title="Meshtastic Microservice Gateway")

# Enable CORS so your frontend UI can communicate with this API smoothly
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuration Variables
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3055")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/meshtastic")


# 🏠 Root Route: this API port serves JSON only, so point browsers at the dashboard
@app.get("/", include_in_schema=False)
async def root():
    """Landing route so the API port never returns a bare 404 in a browser."""
    return {
        "service": "Meshtastic Microservice Gateway",
        "status": "online",
        "dashboard": FRONTEND_URL,
        "docs": "/docs",
        "endpoints": [
            "GET /api/mesh/nodes",
            "GET /api/messages/history",
            "GET /api/telemetry/history",
            "POST /api/messages/send",
            "WS /ws/live",
        ],
    }


# Lifecycle Event: DB Connections Initialization
@app.on_event("startup")
async def startup_db_client():
    print(f"🔗 Connecting to MongoDB at {MONGO_URI}...", flush=True)
    app.mongodb_client = AsyncIOMotorClient(MONGO_URI)
    app.db = app.mongodb_client.get_default_database()

    existing_collections = await app.db.list_collection_names()

    # 💡 Keep your time-series setup for telemetry metrics...
    if "telemetry_history" not in existing_collections:
        await app.db.create_collection(
            "telemetry_history",
            timeseries={
                "timeField": "timestamp_dt",
                "metaField": "node_id",
                "granularity": "minutes",
            },
        )

    # 💾 NEW: Ensure an index exists on message timestamps for optimized hourly lookups
    await app.db.messages_history.create_index([("timestamp", -1)])

    print("🚀 Initializing Async Redis Link...", flush=True)

    app.redis = aioredis.from_url(
        f"redis://{REDIS_HOST}:{REDIS_PORT}", decode_responses=True
    )

    # Kick off background listener task to pipe both telemetry and messages into Mongo
    asyncio.create_task(redis_to_mongo_worker())


# Background task: Listens to Redis and saves telemetry history to Mongo
async def redis_to_mongo_worker():
    pubsub = app.redis.pubsub()
    # 🔌 Subscribing to BOTH channels concurrently now
    await pubsub.subscribe("mesh:telemetry", "mesh:messages")
    print("📥 Background DB ingestion worker started...", flush=True)

    try:
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue

            channel = message["channel"]

            # 📡 Ingest Telemetry Updates
            if channel == "mesh:telemetry":
                metrics = NodeMetrics.model_validate_json(message["data"])
                mongo_doc = metrics.model_dump()
                mongo_doc["timestamp_dt"] = datetime.fromtimestamp(metrics.timestamp)
                await app.db.telemetry_history.insert_one(mongo_doc)
                print(
                    f"💾 Telemetry logged to Mongo Series for node {metrics.node_id}",
                    flush=True,
                )

            # 📩 Ingest Text Chat Packages
            elif channel == "mesh:messages":
                msg = MeshMessage.model_validate_json(message["data"])
                msg_doc = msg.model_dump()

                # Prevent duplicate entries if the node repeats delivery frames
                await app.db.messages_history.update_one(
                    {
                        "sender_id": msg_doc["sender_id"],
                        "timestamp": msg_doc["timestamp"],
                    },
                    {"$set": msg_doc},
                    upsert=True,
                )
                print(
                    f"💾 Chat packet from {msg.sender_id} archived to MongoDB.",
                    flush=True,
                )

    except Exception as e:
        print(f"❌ Error in DB ingestion worker: {e}", file=sys.stderr, flush=True)


# 🌐 API ENDPOINT: Fetch Time-Horizon Graph Data
@app.get("/api/telemetry/history")
async def get_telemetry_history(
    node_id: str, period: str = Query("24h", description="Options: 1h, 24h, 48h, 7d")
):
    """Fetches custom historical graph metrics for battery levels and signal strings."""
    now = time.time()

    # Map periods to seconds
    time_deltas = {"1h": 3600, "24h": 86400, "48h": 172800, "7d": 604800}
    cutoff_time = now - time_deltas.get(period, 86400)

    # Query MongoDB Time-Series
    cursor = app.db.telemetry_history.find(
        {"node_id": node_id, "timestamp": {"$gte": cutoff_time}}
    ).sort("timestamp", 1)

    results = []
    async for doc in cursor:
        results.append(
            {
                "timestamp": doc["timestamp"],
                "battery_level": doc["battery_level"],
                "voltage": doc["voltage"],
                "snr": doc["snr"],
            }
        )

    return {
        "node_id": node_id,
        "period": period,
        "datapoints_count": len(results),
        "data": results,
    }


# 🕒 API ENDPOINT: Fetch chat data for the last 1, 2, 24, 48 hours
@app.get("/api/messages/history")
async def get_messages_history(
    hours: int = Query(24, description="Hours cutoff window (e.g., 1, 2, 24, 48)"),
):
    """Retrieves chat messages within a specific relative hour filter frame."""
    now = time.time()
    cutoff_time = now - (hours * 3600)

    # Query matching logs using your timestamp index, sorted newest first
    cursor = app.db.messages_history.find({"timestamp": {"$gte": cutoff_time}}).sort(
        "timestamp", -1
    )

    results = []
    async for doc in cursor:
        results.append(
            {
                "sender_id": doc.get("sender_id"),
                "receiver_id": doc.get("receiver_id"),
                "text": doc.get("text"),
                "timestamp": doc.get("timestamp"),
            }
        )

    return {
        "requested_hours_window": hours,
        "messages_count": len(results),
        "messages": results,
    }


# 🕸️ WEBSOCKET ENDPOINT: Real-time Live Event Streaming
@app.websocket("/ws/live")
async def websocket_endpoint(websocket: WebSocket):
    """Establishes real-time communication channel with the React/Vue UI."""
    await websocket.accept()
    print("🔌 New frontend UI client attached to live WebSocket layer.", flush=True)

    pubsub = app.redis.pubsub()
    await pubsub.subscribe("mesh:telemetry", "mesh:messages", "mesh:nodes")

    try:
        while True:
            # Non-blocking listen to incoming messages routed through Redis
            message = await pubsub.get_message(
                ignore_subscribe_messages=True, timeout=1.0
            )
            if message:
                channel = message["channel"]
                data = json.loads(message["data"])

                # Bundle the outgoing payload with an event type tag for easy JS switching
                payload = {
                    "event": "telemetry"
                    if channel == "mesh:telemetry"
                    else "message"
                    if channel == "mesh:messages"
                    else "nodes",
                    "payload": data,
                }

                await websocket.send_json(payload)

            await asyncio.sleep(0.01)  # Yield context thread

    except WebSocketDisconnect:
        print("🔌 Frontend UI client disconnected from WebSocket channel.", flush=True)
    finally:
        await pubsub.unsubscribe("mesh:telemetry", "mesh:messages", "mesh:nodes")


@app.get("/api/mesh/nodes")
async def get_mesh_nodes():
    """Fetches the latest cached snapshot of all known reachable mesh nodes."""
    # Try fetching directly from ultra-fast Redis cache first
    cached_nodes = await app.redis.get("mesh:nodes:latest")
    if cached_nodes:
        return json.loads(cached_nodes)

    return []


# 📡 Outbound Message Dispatch Trigger
@app.post("/api/messages/send")
async def send_mesh_message(payload: OutboundMessageRequest):
    """Publishes an outbound text message request to Redis for the USB worker to transmit."""
    command_payload = {"dest": payload.dest_node_id, "text": payload.text}
    # Hand off execution to Redis so the API returns instantly
    await app.redis.publish("mesh:outbound", json.dumps(command_payload))
    return {
        "status": "queued",
        "destination": payload.dest_node_id,
        "text": payload.text,
    }
