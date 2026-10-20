import { Bot, ExternalLink } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { saveWaterAgentContext, type WaterAgentContext } from "./agentContext";

export function AskAiSu({ context }: { context: WaterAgentContext }) {
  const navigate = useNavigate();
  return (
    <section className="ask-ai-su" aria-label="Контекст AI-SU">
      <div>
        <Bot size={17} aria-hidden="true" />
        <span><strong>Спросить AI-SU</strong><small>{context.selection.label ?? context.selection.id}</small></span>
      </div>
      <button type="button" onClick={() => { saveWaterAgentContext(context); navigate("/agents?from=map"); }}>
        Открыть аналитика <ExternalLink size={14} aria-hidden="true" />
      </button>
    </section>
  );
}
