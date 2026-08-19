import {
  Activity,
  Bot,
  BrainCircuit,
  Database,
  Gauge,
  Send,
  FileText,
} from "lucide-react";

import { useState } from "react";

const agents = [
  {
    id: "energy-analyst",
    name: "Energy Analyst",
    description: "Анализ энергетических и водных данных",
    status: "Active",
    icon: BrainCircuit,
  },
  {
    id: "dispatcher",
    name: "Dispatcher Agent",
    description: "Мониторинг режимов энергосистемы",
    status: "Active",
    icon: Activity,
  },
  {
    id: "diagnostic",
    name: "Diagnostic Engineer",
    description: "Диагностика оборудования и аномалий",
    status: "Active",
    icon: Gauge,
  },
  {
    id: "documents",
    name: "Document Agent",
    description: "Работа с технической документацией",
    status: "Idle",
    icon: FileText,
  },
];

type Message = {
  role: "user" | "assistant";
  content: string;
};

export default function Agents() {
  const [selectedAgent, setSelectedAgent] = useState("energy-analyst");
  const [input, setInput] = useState("");

  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      content:
        "Здравствуйте. Я Energy Analyst. Я могу анализировать данные Energy Data Lake, энергетические объекты, гидроэнергетику и связанные документы.",
    },
  ]);

  const currentAgent =
    agents.find((agent) => agent.id === selectedAgent) ?? agents[0];

  function sendMessage() {
    const text = input.trim();

    if (!text) return;

    setMessages((prev) => [
      ...prev,
      {
        role: "user",
        content: text,
      },
      {
        role: "assistant",
        content:
          "Демо-ответ: запрос принят. После подключения backend здесь будет ответ Energy-Water Agent с использованием данных Data Lake и Knowledge Graph.",
      },
    ]);

    setInput("");
  }

  return (
    <div>
      <div className="page-heading">
        <div>
          <div className="page-eyebrow">INTELLIGENT SERVICES</div>

          <h1>AI Agents</h1>

          <p>
            Интеллектуальные агенты для анализа энергетических данных,
            мониторинга, диагностики и поддержки принятия решений.
          </p>
        </div>
      </div>

      <div className="agents-page-layout">
        <aside className="agents-sidebar panel">
          <div className="agents-sidebar-header">
            <span>Available agents</span>
            <span className="agents-count">{agents.length}</span>
          </div>

          <div className="agents-selection-list">
            {agents.map((agent) => {
              const Icon = agent.icon;

              return (
                <button
                  key={agent.id}
                  onClick={() => setSelectedAgent(agent.id)}
                  className={`agent-selection-card ${
                    selectedAgent === agent.id
                      ? "agent-selection-card-active"
                      : ""
                  }`}
                >
                  <div className="agent-selection-icon">
                    <Icon size={19} />
                  </div>

                  <div className="agent-selection-info">
                    <div className="agent-selection-name">{agent.name}</div>

                    <div className="agent-selection-description">
                      {agent.description}
                    </div>
                  </div>

                  <span
                    className={`agent-dot ${
                      agent.status === "Active"
                        ? "agent-dot-active"
                        : "agent-dot-idle"
                    }`}
                  />
                </button>
              );
            })}
          </div>
        </aside>

        <section className="agent-workspace panel">
          <header className="agent-workspace-header">
            <div className="agent-workspace-main">
              <div className="large-agent-icon">
                <Bot size={22} />
              </div>

              <div>
                <h2>{currentAgent.name}</h2>
                <p>{currentAgent.description}</p>
              </div>
            </div>

            <div className="workspace-status">
              <span />
              {currentAgent.status}
            </div>
          </header>

          <div className="agent-context-bar">
            <div>
              <Database size={15} />
              Energy Data Lake
            </div>

            <div>
              <BrainCircuit size={15} />
              Knowledge Graph
            </div>

            <div>
              <Activity size={15} />
              AI reasoning
            </div>
          </div>

          <div className="chat-area">
            {messages.map((message, index) => (
              <div
                key={index}
                className={`chat-message-row ${
                  message.role === "user"
                    ? "chat-message-row-user"
                    : "chat-message-row-assistant"
                }`}
              >
                {message.role === "assistant" && (
                  <div className="message-avatar">
                    <Bot size={16} />
                  </div>
                )}

                <div
                  className={`chat-message ${
                    message.role === "user"
                      ? "chat-message-user"
                      : "chat-message-assistant"
                  }`}
                >
                  {message.content}
                </div>
              </div>
            ))}
          </div>

          <div className="chat-input-area">
            <div className="chat-input-wrapper">
              <textarea
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    sendMessage();
                  }
                }}
                placeholder="Спросите AI Energy Analyst..."
                rows={1}
              />

              <button onClick={sendMessage} className="send-button">
                <Send size={17} />
              </button>
            </div>

            <div className="chat-hint">
              AI-generated recommendations require human verification.
            </div>
          </div>
        </section>

        <aside className="agent-details panel">
          <div className="details-section">
            <div className="details-title">Agent context</div>

            <div className="context-stat">
              <span>Data sources</span>
              <strong>15</strong>
            </div>

            <div className="context-stat">
              <span>Knowledge triples</span>
              <strong>482K</strong>
            </div>

            <div className="context-stat">
              <span>Documents</span>
              <strong>7</strong>
            </div>
          </div>

          <div className="details-divider" />

          <div className="details-section">
            <div className="details-title">Capabilities</div>

            <div className="capability-list">
              <span>Energy data analysis</span>
              <span>Hydropower analysis</span>
              <span>Entity resolution</span>
              <span>Document understanding</span>
              <span>Knowledge retrieval</span>
            </div>
          </div>

          <div className="details-divider" />

          <div className="details-section">
            <div className="details-title">Last response</div>

            <div className="confidence-card">
              <div>
                <span>Confidence</span>
                <strong>94%</strong>
              </div>

              <div className="confidence-bar">
                <div style={{ width: "94%" }} />
              </div>
            </div>

            <div className="sources-card">
              <Database size={15} />

              <div>
                <strong>3 sources used</strong>
                <span>Data Lake / Knowledge Graph</span>
              </div>
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}