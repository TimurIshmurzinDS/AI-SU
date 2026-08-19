import {
  Activity,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Bot,
  BrainCircuit,
  CheckCircle2,
  Database,
  Gauge,
  Zap,
} from "lucide-react";

import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const chartData = [
  { time: "00:00", generation: 9.8, demand: 10.4 },
  { time: "03:00", generation: 9.4, demand: 9.8 },
  { time: "06:00", generation: 10.8, demand: 11.6 },
  { time: "09:00", generation: 12.7, demand: 12.4 },
  { time: "12:00", generation: 14.2, demand: 12.8 },
  { time: "15:00", generation: 13.8, demand: 13.1 },
  { time: "18:00", generation: 13.4, demand: 14.1 },
  { time: "21:00", generation: 11.9, demand: 12.5 },
];

const agents = [
  {
    name: "Energy Analyst",
    description: "Data analysis & recommendations",
    status: "Active",
    icon: BrainCircuit,
  },
  {
    name: "Dispatcher Agent",
    description: "Grid monitoring",
    status: "Active",
    icon: Activity,
  },
  {
    name: "Diagnostic Engineer",
    description: "Equipment diagnostics",
    status: "Active",
    icon: Gauge,
  },
  {
    name: "Document Agent",
    description: "Technical documentation",
    status: "Idle",
    icon: Database,
  },
];

const alerts = [
  {
    title: "Load anomaly detected",
    location: "Almaty Region",
    time: "4 min ago",
    severity: "High",
  },
  {
    title: "Transformer temperature",
    location: "Substation #14",
    time: "18 min ago",
    severity: "Medium",
  },
  {
    title: "Generation deviation",
    location: "HPP cluster",
    time: "31 min ago",
    severity: "Medium",
  },
];

function MetricCard({
  title,
  value,
  unit,
  change,
  positive = true,
  icon: Icon,
}: {
  title: string;
  value: string;
  unit?: string;
  change?: string;
  positive?: boolean;
  icon: React.ElementType;
}) {
  return (
    <div className="metric-card">
      <div className="metric-header">
        <span>{title}</span>

        <div className="metric-icon">
          <Icon size={19} />
        </div>
      </div>

      <div className="metric-value">
        {value}

        {unit && <span>{unit}</span>}
      </div>

      {change && (
        <div className={`metric-change ${positive ? "positive" : "negative"}`}>
          {positive ? (
            <ArrowUpRight size={15} />
          ) : (
            <ArrowDownRight size={15} />
          )}

          {change}

          <span>vs previous period</span>
        </div>
      )}
    </div>
  );
}

export default function Dashboard() {
  return (
    <div>
      <div className="page-heading dashboard-heading">
        <div>
          <div className="page-eyebrow">NATIONAL ENERGY INTELLIGENCE</div>

          <h1>Energy Overview</h1>

          <p>
            Monitoring, analytics and AI-assisted decision support for the
            energy sector.
          </p>
        </div>

        <button className="primary-button">
          <Bot size={18} />
          Ask AI Agent
        </button>
      </div>

      <section className="metrics-grid">
        <MetricCard
          title="Total Generation"
          value="14.2"
          unit="GW"
          change="4.6%"
          icon={Zap}
        />

        <MetricCard
          title="Current Demand"
          value="12.8"
          unit="GW"
          change="2.1%"
          icon={Activity}
        />

        <MetricCard
          title="System Reliability"
          value="99.6"
          unit="%"
          change="0.3%"
          icon={CheckCircle2}
        />

        <MetricCard
          title="Active Alerts"
          value="7"
          change="12%"
          positive={false}
          icon={AlertTriangle}
        />
      </section>

      <section className="dashboard-grid">
        <div className="panel energy-chart-panel">
          <div className="panel-header">
            <div>
              <h2>Generation & Consumption</h2>
              <p>National energy balance · today</p>
            </div>

            <div className="chart-legend">
              <div>
                <span className="legend-dot generation-dot" />
                Generation
              </div>

              <div>
                <span className="legend-dot demand-dot" />
                Demand
              </div>
            </div>
          </div>

          <div className="chart-container">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData}>
                <defs>
                  <linearGradient
                    id="generationGradient"
                    x1="0"
                    y1="0"
                    x2="0"
                    y2="1"
                  >
                    <stop
                      offset="5%"
                      stopColor="#22c55e"
                      stopOpacity={0.25}
                    />
                    <stop
                      offset="95%"
                      stopColor="#22c55e"
                      stopOpacity={0}
                    />
                  </linearGradient>

                  <linearGradient
                    id="demandGradient"
                    x1="0"
                    y1="0"
                    x2="0"
                    y2="1"
                  >
                    <stop
                      offset="5%"
                      stopColor="#3b82f6"
                      stopOpacity={0.2}
                    />
                    <stop
                      offset="95%"
                      stopColor="#3b82f6"
                      stopOpacity={0}
                    />
                  </linearGradient>
                </defs>

                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke="#1f2937"
                  vertical={false}
                />

                <XAxis
                  dataKey="time"
                  stroke="#64748b"
                  tickLine={false}
                  axisLine={false}
                />

                <YAxis
                  stroke="#64748b"
                  tickLine={false}
                  axisLine={false}
                  domain={[8, 16]}
                  tickFormatter={(value) => `${value} GW`}
                />

                <Tooltip
                  contentStyle={{
                    background: "#111827",
                    border: "1px solid #263244",
                    borderRadius: 10,
                  }}
                />

                <Area
                  type="monotone"
                  dataKey="generation"
                  stroke="#22c55e"
                  strokeWidth={2}
                  fill="url(#generationGradient)"
                />

                <Area
                  type="monotone"
                  dataKey="demand"
                  stroke="#3b82f6"
                  strokeWidth={2}
                  fill="url(#demandGradient)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="panel alerts-panel">
          <div className="panel-header">
            <div>
              <h2>Active Alerts</h2>
              <p>AI-detected events</p>
            </div>

            <button className="text-button">View all</button>
          </div>

          <div className="alerts-list">
            {alerts.map((alert) => (
              <div className="alert-item" key={alert.title}>
                <div className="alert-icon">
                  <AlertTriangle size={18} />
                </div>

                <div className="alert-content">
                  <div className="alert-title">{alert.title}</div>

                  <div className="alert-location">{alert.location}</div>

                  <div className="alert-bottom">
                    <span>{alert.time}</span>

                    <span
                      className={`severity ${
                        alert.severity === "High"
                          ? "severity-high"
                          : "severity-medium"
                      }`}
                    >
                      {alert.severity}
                    </span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="panel agents-panel">
        <div className="panel-header">
          <div>
            <h2>AI Agents</h2>
            <p>Intelligent services connected to the Energy Data Lake</p>
          </div>

          <button className="text-button">Manage agents</button>
        </div>

        <div className="agent-grid">
          {agents.map((agent) => {
            const Icon = agent.icon;

            return (
              <div className="agent-card" key={agent.name}>
                <div className="agent-icon">
                  <Icon size={21} />
                </div>

                <div className="agent-info">
                  <div className="agent-name">{agent.name}</div>
                  <div className="agent-description">{agent.description}</div>
                </div>

                <div
                  className={`agent-status ${
                    agent.status === "Active"
                      ? "agent-active"
                      : "agent-idle"
                  }`}
                >
                  <span />
                  {agent.status}
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}