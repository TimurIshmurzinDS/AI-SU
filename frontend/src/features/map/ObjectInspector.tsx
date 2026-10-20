import { buildInspectorSections, type InspectorBundle } from "./inspector";
import { ObservationChart } from "./ObservationChart";
import { RiverProfile } from "./RiverProfile";
import { TopologyPanel } from "./TopologyPanel";
import { AskAiSu } from "./AskAiSu";
import type { WaterAgentContext } from "./agentContext";

interface ObjectInspectorProps {
  bundle: InspectorBundle | null;
  loading?: boolean;
  error?: string;
  unresolvedBlockers?: string[];
  agentContext?: WaterAgentContext | null;
}

export function ObjectInspector({ bundle, loading, error, unresolvedBlockers = [], agentContext }: ObjectInspectorProps) {
  if (loading) return <div className="object-inspector-status" role="status">Загрузка данных реки…</div>;
  if (error) return <div className="object-inspector-status is-error" role="status">{error}</div>;
  if (!bundle) {
    return <div className="object-inspector-status">{unresolvedBlockers.length ? `Не удалось связать участок: ${unresolvedBlockers.join(", ")}` : "Выберите реку на карте."}</div>;
  }
  const sections = buildInspectorSections(bundle);
  const overview = sections[0].items[0] ?? {};
  const measurements = sections.find((section) => section.id === "measurements")!;
  const topology = sections.find((section) => section.id === "topology")!;
  return (
    <div className="object-inspector" data-testid="river-inspector">
      {agentContext && <AskAiSu context={agentContext} />}
      <RiverProfile profile={overview} />
      <section><h3>Последние измерения</h3><ObservationChart observations={measurements.items} />
        {measurements.blockers.map((item) => <small className="inspector-blocker" key={item}>{item}</small>)}</section>
      <section><h3>Куда течёт и с чем связано</h3><TopologyPanel relations={topology.items} />
        {topology.blockers.map((item) => <small className="inspector-blocker" key={item}>{item}</small>)}</section>
      <details><summary>Источники и ограничения</summary>
        {[...sections[0].blockers, ...measurements.blockers, ...topology.blockers].map((item) => <code key={item}>{item}</code>)}
      </details>
    </div>
  );
}
