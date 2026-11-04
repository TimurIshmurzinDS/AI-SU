import { blockerMessage, buildInspectorSections, type InspectorBundle } from "./inspector";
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
  if (loading) return <div className="object-inspector-status" role="status">Загрузка данных водного объекта…</div>;
  if (error) return <div className="object-inspector-status is-error" role="status">{error}</div>;
  if (!bundle) {
    return <div className="object-inspector-status">{unresolvedBlockers.length ? `Не удалось связать объект: ${unresolvedBlockers.join(", ")}` : "Выберите водный объект на карте."}</div>;
  }
  const sections = buildInspectorSections(bundle);
  const overview = sections[0].items[0] ?? {};
  const isWaterbody = overview.object_class === "Озеро" || overview.object_class === "Водохранилище";
  const measurements = sections.find((section) => section.id === "measurements")!;
  const topology = sections.find((section) => section.id === "topology")!;
  return (
    <div className="object-inspector" data-testid="river-inspector">
      {agentContext && <AskAiSu context={agentContext} />}
      <RiverProfile profile={overview} />
      <section><h3>Последние измерения</h3><ObservationChart observations={measurements.items} />
        {measurements.blockers.map((item) => <small className="inspector-blocker" key={item}>{blockerMessage(item)}</small>)}</section>
      <section><h3>{isWaterbody ? "Связи с реками и сооружениями" : "Куда течёт и с чем связано"}</h3><TopologyPanel relations={topology.items} />
        {topology.blockers.map((item) => <small className="inspector-blocker" key={item}>{blockerMessage(item)}</small>)}</section>
      <details><summary>Источники и ограничения</summary>
        <code>{bundle.profile.entity_id}</code>
        {typeof overview.name_source_url === "string" && <a href={overview.name_source_url} target="_blank" rel="noreferrer">Источник названия — OpenStreetMap</a>}
        {[...sections[0].blockers, ...measurements.blockers, ...topology.blockers].map((item, index) => <code key={`${item}-${index}`}>{item}</code>)}
      </details>
    </div>
  );
}
