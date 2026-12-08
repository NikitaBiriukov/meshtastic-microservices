import React, { useState, useEffect, useRef } from 'react';
import { Radio, Network, MessageSquareCode, History, BatteryCharging, Signal, ChevronRight } from 'lucide-react';
import { Line } from 'react-chartjs-2';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Filler,
  Legend,
} from 'chart.js';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Title, Tooltip, Filler, Legend);

const hostName = window.location.hostname;
const API_BASE = import.meta.env.VITE_API_URL || `http://${hostName}:8055`;
const WS_URL = import.meta.env.VITE_WS_URL || `ws://${hostName}:8055/ws/live`;

export default function App() {
  const [hours, setHours] = useState(24);
  const [nodeFilter, setNodeFilter] = useState('all');
  const [nodes, setNodes] = useState([]);
  const [messages, setMessages] = useState([]);
  const [selectedNode, setSelectedNode] = useState(null);
  const [telemetryData, setTelemetryData] = useState({ labels: [], battery: [], snr: [] });
  const [wsConnected, setWsConnected] = useState(false);
  const [typedMessage, setTypedMessage] = useState("");
  const [sending, setSending] = useState(false);
  const socketRef = useRef(null);

  const fetchMessages = async (targetHours) => {
    try {
      const res = await fetch(`${API_BASE}/api/messages/history?hours=${targetHours}`);
      const data = await res.json();
      setMessages(data.messages || []);
    } catch (err) {
      console.error("Message history pull failure:", err);
    }
  };

  const fetchNodes = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/mesh/nodes`);
      const data = await res.json();
      setNodes(data);
      if (!selectedNode && data.length > 0) {
        const activeNode = data.find(n => n.is_online);
        if (activeNode) setSelectedNode(activeNode.node_id);
      }
    } catch (err) {
      console.error("Node pull failure:", err);
    }
  };

  const fetchTelemetryHistory = async (nodeId) => {
    if (!nodeId) return;
    try {
      const res = await fetch(`${API_BASE}/api/telemetry/history?node_id=${encodeURIComponent(nodeId)}&period=24h`);
      const payload = await res.json();
      const labels = payload.data.map(d => new Date(d.timestamp * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
      setTelemetryData({
        labels,
        battery: payload.data.map(d => d.battery_level),
        snr: payload.data.map(d => d.snr)
      });
    } catch (err) {
      console.error("Graph matrix fetch error:", err);
    }
  };

  useEffect(() => {
    fetchNodes();
    fetchMessages(hours);

    const connectWS = () => {
      socketRef.current = new WebSocket(WS_URL);
      socketRef.current.onopen = () => setWsConnected(true);
      socketRef.current.onclose = () => {
        setWsConnected(false);
        setTimeout(connectWS, 5000);
      };
      socketRef.current.onmessage = (event) => {
        const packet = JSON.parse(event.data);
        if (packet.event === 'message') {
          setMessages(prev => [packet.payload, ...prev]);
        } else if (packet.event === 'nodes') {
          fetchNodes();
        } else if (packet.event === 'telemetry') {
          if (packet.payload.node_id === selectedNode) {
            fetchTelemetryHistory(selectedNode);
          }
        }
      };
    };

    connectWS();
    return () => socketRef.current?.close();
  }, []);

  useEffect(() => {
    fetchTelemetryHistory(selectedNode);
  }, [selectedNode]);

  const handleSendMessage = async (e) => {
    e.preventDefault();
    if (!typedMessage.trim() || !selectedNode) return;
    setSending(true);
    try {
      const response = await fetch(`${API_BASE}/api/messages/send`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dest_node_id: selectedNode, text: typedMessage })
      });
      if (response.ok) setTypedMessage("");
    } catch (err) {
      console.error("Outbound submission pipeline issue:", err);
    } finally {
      setSending(false);
    }
  };

  const filteredNodes = nodes.filter(n => {
    if (nodeFilter === 'active') return n.is_online;
    if (nodeFilter === 'inactive') return !n.is_online;
    if (nodeFilter === 'hardware') return n.hardware_model && n.hardware_model !== "Unknown";
    return true;
  });

  const buildChartData = (label, dataValues, color) => ({
    labels: telemetryData.labels,
    datasets: [{
      label, data: dataValues, borderColor: color, backgroundColor: color + '10',
      borderWidth: 2, tension: 0.3, fill: true, pointRadius: 1
    }]
  });

  const chartOptions = {
    responsive: true, maintainAspectRatio: false,
    plugins: { legend: { display: false } },
    scales: {
      x: { display: false },
      y: { grid: { color: '#1f2937' }, ticks: { color: '#9ca3af', font: { family: 'monospace', size: 9 } } }
    }
  };

  const targetNodeDetails = nodes.find(n => n.node_id === selectedNode);

    return (
    <div className="bg-gray-950 text-gray-100 min-h-screen flex flex-col font-sans selection:bg-yellow-500 selection:text-black">
      <header className="bg-gray-900 border-b border-gray-800 px-6 py-4 sticky top-0 z-50 flex flex-col sm:flex-row justify-between items-center gap-4 shadow-xl">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-yellow-500/10 text-yellow-500 rounded-xl border border-yellow-500/20">
            <Radio className={`w-6 h-6 ${wsConnected ? 'animate-pulse' : ''}`} />
          </div>
          <div>
            <h1 className="text-lg font-bold tracking-tight">MeshGrid Control Dashboard</h1>
            <p className="text-xs text-gray-500 font-mono">Dynamic Node Comms</p>
          </div>
        </div>
        <div className={`flex items-center gap-2 border px-3 py-1.5 rounded-xl text-xs font-mono tracking-wider ${wsConnected ? 'bg-green-500/10 border-green-500/20 text-green-400' : 'bg-red-500/10 border-red-500/20 text-red-400'}`}>
          <span className={`w-2 h-2 rounded-full ${wsConnected ? 'bg-green-500 shadow-[0_0_8px_#22c55e]' : 'bg-red-500'}`}></span>
          {wsConnected ? 'LINK ACTIVE' : 'DISCONNECTED'}
        </div>
      </header>

      <main className="max-w-7xl mx-auto w-full p-4 lg:p-6 grid grid-cols-1 lg:grid-cols-12 gap-6 flex-grow">
        <section className="lg:col-span-4 bg-gray-900 rounded-2xl p-5 border border-gray-800 flex flex-col h-[780px] shadow-2xl">
          <div className="flex items-center justify-between border-b border-gray-800 pb-4 mb-4">
            <div className="flex items-center gap-2 text-gray-400">
              <Network className="w-4 h-4" />
              <h2 className="text-sm font-semibold uppercase tracking-wider">Nodes Directory</h2>
            </div>
            <span className="bg-gray-950 text-yellow-400 border border-gray-800 text-xs px-2.5 py-0.5 rounded-full font-mono">{filteredNodes.length} Nodes</span>
          </div>

          <div className="grid grid-cols-2 gap-2 mb-4 text-xs">
            {['all', 'active', 'inactive', 'hardware'].map((type) => (
              <button
                key={type}
                onClick={() => setNodeFilter(type)}
                className={`py-2 px-3 rounded-xl border font-medium transition-all ${nodeFilter === type ? 'bg-gray-800 border-yellow-500/30 text-yellow-400 shadow-md' : 'bg-gray-950 border-gray-800 text-gray-400 hover:bg-gray-800'}`}
              >
                {type.charAt(0).toUpperCase() + type.slice(1)}
              </button>
            ))}
          </div>

          <div className="space-y-2 overflow-y-auto flex-grow pr-1 custom-scrollbar">
            {filteredNodes.map(node => {
              const isSelected = selectedNode === node.node_id;
              return (
                <div
                  key={node.node_id}
                  onClick={() => setSelectedNode(node.node_id)}
                  className={`bg-gray-950/60 p-3 rounded-xl border transition-all cursor-pointer flex items-center justify-between group ${isSelected ? 'border-yellow-500/50 bg-gray-900/60 shadow-lg' : 'border-gray-800/80'}`}
                >
                  <div className="min-w-0">
                    <div className="font-bold font-mono text-xs text-yellow-400 truncate flex items-center gap-1">
                      {node.short_name} <span className="text-[10px] text-gray-500 font-normal">({node.long_name})</span>
                    </div>
                    <div className="text-[10px] text-gray-400 font-mono mt-0.5 truncate">{node.node_id} • <span className="text-gray-500">{node.hardware_model}</span></div>
                  </div>
                  <div className="flex items-center gap-2 pl-2">
                    <span className={`w-1.5 h-1.5 rounded-full ${node.is_online ? 'bg-green-500 shadow-[0_0_6px_#22c55e]' : 'bg-gray-700'}`}></span>
                    <ChevronRight className={`w-3.5 h-3.5 text-gray-600 transition-transform group-hover:text-gray-400 ${isSelected ? 'translate-x-0.5 text-yellow-400' : ''}`} />
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        <div className="lg:col-span-8 flex flex-col gap-6 h-[780px]">
          <section className="bg-gray-900 rounded-2xl p-5 border border-gray-800 flex flex-col h-[340px] shadow-2xl overflow-hidden">
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 border-b border-gray-800 pb-3 mb-3">
              <div className="flex items-center gap-2 text-gray-400">
                <MessageSquareCode className="w-4 h-4" />
                <h2 className="text-sm font-semibold uppercase tracking-wider">Radio Text Logs</h2>
              </div>
              <div className="flex items-center gap-2 bg-gray-950 px-2.5 py-1 rounded-xl border border-gray-800">
                <History className="w-3.5 h-3.5 text-gray-500" />
                <select
                  value={hours}
                  onChange={(e) => { setHours(Number(e.target.value)); fetchMessages(e.target.value); }}
                  className="bg-transparent text-xs text-yellow-400 focus:outline-none font-mono font-semibold cursor-pointer"
                >
                  <option value="1">Last 1 Hour</option>
                  <option value="2">Last 2 Hours</option>
                  <option value="24">Last 24 Hours</option>
                  <option value="48">Last 48 Hours</option>
                </select>
              </div>
            </div>

            <div className="space-y-3 overflow-y-auto flex-grow pr-1 custom-scrollbar">
              {messages.map((msg, i) => (
                <div key={i} className="bg-gray-950/40 border border-gray-800/60 p-3 rounded-xl flex gap-3 hover:border-gray-700 transition-colors">
                  <div className="flex-shrink-0 w-7 h-7 rounded-full bg-gray-800 border border-gray-700 flex items-center justify-center text-xs text-yellow-500 font-bold font-mono">
                    {msg.sender_id.slice(-2).toUpperCase()}
                  </div>
                  <div className="min-w-0 flex-grow">
                    <div className="flex justify-between items-center text-[10px] font-mono text-gray-500 mb-0.5">
                      <span className="text-gray-400 font-bold">!{msg.sender_id}</span>
                      <span>{new Date(msg.timestamp * 1000).toLocaleTimeString()}</span>
                    </div>
                    <p className="text-gray-200 text-sm break-words whitespace-pre-wrap">{msg.text}</p>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="bg-gray-900 border border-gray-800 p-4 rounded-2xl shadow-2xl flex flex-col justify-center">
            <form onSubmit={handleSendMessage} className="flex flex-col sm:flex-row gap-3 items-center">
              <div className="w-full sm:w-1/4 bg-gray-950 border border-gray-800 rounded-xl px-3 py-2 flex flex-col justify-center h-12">
                <span className="text-[9px] font-bold font-mono text-gray-500 tracking-wider uppercase">Target Node</span>
                <span className="text-xs font-mono font-bold text-yellow-400 truncate">
                  {targetNodeDetails ? `${targetNodeDetails.short_name} (${targetNodeDetails.node_id})` : 'Select a Node'}
                </span>
              </div>
              <input
                type="text"
                placeholder={selectedNode ? `Type message to deliver out to ${targetNodeDetails?.short_name}...` : "Please choose target node client address configuration..."}
                disabled={!selectedNode || sending}
                value={typedMessage}
                onChange={(e) => setTypedMessage(e.target.value)}
                className="w-full sm:flex-grow bg-gray-950 border border-gray-800 rounded-xl px-4 h-12 text-sm text-gray-200 focus:outline-none focus:border-yellow-500/50 transition-colors placeholder-gray-600 disabled:opacity-40 disabled:cursor-not-allowed"
              />
              <button
                type="submit"
                disabled={!selectedNode || !typedMessage.trim() || sending}
                className="w-full sm:w-auto px-6 h-12 rounded-xl bg-yellow-500 hover:bg-yellow-400 text-gray-950 font-bold text-xs uppercase tracking-wider transition-all disabled:opacity-30 disabled:cursor-not-allowed shadow-md"
              >
                {sending ? 'Sending...' : 'Transmit'}
              </button>
            </form>
          </section>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 bg-gray-900 border border-gray-800 p-4 rounded-2xl shadow-2xl">
            <div className="relative h-36 bg-gray-950/50 p-2 rounded-xl border border-gray-800/80">
              <div className="absolute top-2 left-2 flex items-center gap-1.5 z-10 text-[10px] text-gray-400 font-bold font-mono">
                <BatteryCharging className="w-3.5 h-3.5 text-green-400" /> BATTERY LOG LEVEL (%)
              </div>
              <Line data={buildChartData('Battery', telemetryData.battery, '#10b981')} options={chartOptions} />
            </div>
            <div className="relative h-36 bg-gray-950/50 p-2 rounded-xl border border-gray-800/80">
              <div className="absolute top-2 left-2 flex items-center gap-1.5 z-10 text-[10px] text-gray-400 font-bold font-mono">
                <Signal className="w-3.5 h-3.5 text-blue-400" /> SIGNAL ATTENUATION (SNR dB)
              </div>
              <Line data={buildChartData('SNR', telemetryData.snr, '#3b82f6')} options={chartOptions} />
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
