from pydantic import BaseModel, Field
from typing import Optional


class NodeMetrics(BaseModel):
    """Unified telemetry contract for tracking node health over time."""

    node_id: str
    # 🔋 Changed 'le=100' to 'le=120' to absorb Heltec charging saturation limits safely
    battery_level: int = Field(..., ge=0, le=120)
    voltage: float
    snr: float = Field(..., description="Signal-to-Noise Ratio for signal strength")
    channel_utilization: float
    timestamp: float


class MeshMessage(BaseModel):
    """Unified layout for text alerts parsing through the system."""

    sender_id: str
    receiver_id: str
    text: str
    timestamp: float


class MeshNodeInfo(BaseModel):
    """Unified schema representing a reachable node in the mesh topology."""

    node_id: str
    long_name: str
    short_name: str
    macaddr: Optional[str] = "Unknown"
    hardware_model: Optional[str] = "Unknown"
    last_seen: float
    is_online: bool = True


class OutboundMessageRequest(BaseModel):
    dest_node_id: str  # Can be hex format like "!f66f1f30" or integer string
    text: str
