import * as echarts from "echarts";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  analyticsApi,
  type AnalyticsDataset,
} from "../api/analytics";

import "./EnergyDataLake.css";

function formatValue(value: unknown) {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  if (Number.isFinite(n)) {
    return new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 3 }).format(n);
  }
  if (typeof value === "object") {
    try { return JSON.stringify(value); } catch { return String(value); }
  }
  return String(value);
}

function EChart({
  option,
  onClick,
}: {
  option: echarts.EChartsOption;
  onClick?: (params: any) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current);
    chart.setOption(option, true);
    if (onClick) chart.on("click", onClick);

    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(ref.current);

    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, [option, onClick]);

  return <div ref={ref} className="lake-graph" />;
}

function datasetGroup(name: string) {
  if (name.startsWith("fact_")) return "facts";
  if (name.startsWith("dim_")) return "dimensions";
  if (name.startsWith("bridge_")) return "bridges";
  if (name.startsWith("vw_")) return "views";
  return "system";
}

function groupLabel(group: string) {
  switch (group) {
    case "facts": return "Факты";
    case "dimensions": return "Справочники";
    case "bridges": return "Связующие таблицы";
    case "views": return "Представления";
    default: return "Системные";
  }
}

function groupIcon(group: string) {
  switch (group) {
    case "facts": return "▦";
    case "dimensions": return "◇";
    case "bridges": return "⇄";
    case "views": return "◫";
    default: return "⚙";
  }
}

export default function EnergyDataLake() {
  const [tab, setTab] = useState<"graph" | "postgres">("postgres");
  const [catalog, setCatalog] = useState<any>(null);
  const [relationships, setRelationships] = useState<any>(null);
  const [graph, setGraph] = useState<any>(null);
  const [selectedDataset, setSelectedDataset] = useState("");
  const [datasetRows, setDatasetRows] = useState<any>(null);
  const [selectedEntity, setSelectedEntity] = useState<any>(null);
  const [search, setSearch] = useState("");
  const [tableSearch, setTableSearch] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.allSettled([
      analyticsApi.catalog(),
      analyticsApi.relationships(),
      analyticsApi.graphExplorer(400),
    ]).then(([catalogResult, relationshipResult, graphResult]) => {
      if (catalogResult.status === "fulfilled") {
        const data = catalogResult.value.data;
        setCatalog(data);

        const preferred =
          data?.datasets?.find((item: AnalyticsDataset) =>
            item.name.includes("hydropower_generation")
          ) ??
          data?.datasets?.find((item: AnalyticsDataset) =>
            item.name.startsWith("fact_")
          ) ??
          data?.datasets?.[0];

        if (preferred) setSelectedDataset(preferred.name);
      }

      if (relationshipResult.status === "fulfilled") {
        setRelationships(relationshipResult.value.data);
      }

      if (graphResult.status === "fulfilled") {
        setGraph(graphResult.value.data);
      } else {
        setError("GraphDB не ответил. PostgreSQL доступен.");
      }
    });
  }, []);

  useEffect(() => {
    if (!selectedDataset) return;
    setDatasetRows(null);

    analyticsApi
      .rows(selectedDataset, 100, 0)
      .then((response) => setDatasetRows(response.data))
      .catch((cause) =>
        setError(
          cause instanceof Error ? cause.message : "Не удалось открыть таблицу"
        )
      );
  }, [selectedDataset]);

  const datasets: AnalyticsDataset[] = catalog?.datasets ?? [];

  const groupedDatasets = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = datasets.filter(
      (item) =>
        !q ||
        item.label.toLowerCase().includes(q) ||
        item.name.toLowerCase().includes(q)
    );

    const result: Record<string, AnalyticsDataset[]> = {
      facts: [],
      dimensions: [],
      bridges: [],
      views: [],
      system: [],
    };

    for (const item of filtered) {
      result[datasetGroup(item.name)].push(item);
    }
    return result;
  }, [datasets, search]);

  const selectedMeta = useMemo(
    () => datasets.find((item) => item.name === selectedDataset) ?? null,
    [datasets, selectedDataset]
  );

  const relatedTables = useMemo(() => {
    if (!selectedDataset) return [];

    const edges = relationships?.edges ?? [];
    const nodes = relationships?.nodes ?? [];
    const nodeMap = new Map(nodes.map((node: any) => [node.id, node]));

    return edges
      .filter(
        (edge: any) =>
          edge.source === selectedDataset || edge.target === selectedDataset
      )
      .map((edge: any) => {
        const other =
          edge.source === selectedDataset ? edge.target : edge.source;
        const node: any = nodeMap.get(other);

        return {
          name: other,
          label: node?.label ?? other,
          relation: edge.label,
          columns:
            edge.source === selectedDataset
              ? edge.source_columns
              : edge.target_columns,
          inferred: Boolean(edge.inferred),
        };
      });
  }, [relationships, selectedDataset]);

  const graphOption = useMemo<echarts.EChartsOption>(() => {
    const nodes = graph?.nodes ?? [];
    const edges = graph?.edges ?? [];
    const categoryFor = (item: any) =>
      item.kind === "ONTOLOGY_CLASS"
        ? "Ontology class"
        : String(item.type ?? "Entity");
    const types: string[] = Array.from(
      new Set(nodes.map(categoryFor)),
    );

    return {
      tooltip: {
        formatter: (params: any) => {
          if (params.dataType === "edge") return params.data?.label ?? "";
          const kind = params.data?.kind === "ONTOLOGY_CLASS" ? "Ontology class" : "Instance";
          return `<strong>${params.data?.name ?? ""}</strong><br/>${kind} · ${params.data?.type ?? ""}`;
        },
      },
      legend: [{ data: types, type: "scroll", bottom: 0 }],
      series: [
        {
          type: "graph",
          layout: "force",
          roam: true,
          draggable: true,
          force: { repulsion: 250, edgeLength: [70, 160], gravity: 0.06 },
          label: { show: true, position: "right", formatter: "{b}", fontSize: 10 },
          edgeLabel: {
            show: true,
            fontSize: 9,
            formatter: (params: any) =>
              params.data?.kind === "DOMAIN" ? params.data?.label ?? "" : "",
          },
          lineStyle: { opacity: 0.48, curveness: 0.08 },
          emphasis: { focus: "adjacency" },
          categories: types.map((type) => ({ name: type })),
          data: nodes.map((item: any) => ({
            id: item.id,
            name: item.label,
            type: item.type,
            kind: item.kind,
            label:
              item.type === "HydrologicalStation"
                ? { show: false }
                : undefined,
            emphasis: { label: { show: true } },
            category: Math.max(0, types.indexOf(categoryFor(item))),
            symbol: item.kind === "ONTOLOGY_CLASS" ? "diamond" : "circle",
            itemStyle:
              item.kind === "ONTOLOGY_CLASS"
                ? { borderColor: "#ffffff", borderWidth: 2 }
                : undefined,
            symbolSize:
              item.kind === "ONTOLOGY_CLASS"
                ? 34
                : item.type === "HydropowerPlant"
                ? 28
                : item.type === "River"
                  ? 24
                  : 20,
            value: item.id,
          })),
          links: edges.map((item: any) => ({
            source: item.source,
            target: item.target,
            label: item.label,
            kind: item.kind,
            lineStyle:
              item.kind === "INSTANCE_OF"
                ? { type: "dashed", opacity: 0.22, width: 1 }
                : item.kind === "SUBCLASS_OF"
                  ? { type: "dotted", opacity: 0.55, width: 1.5 }
                  : { opacity: 0.58, width: 2 },
          })),
        },
      ],
    };
  }, [graph]);

  async function openEntity(iri: string) {
    try {
      const response = await analyticsApi.graphEntity(iri);
      setSelectedEntity(response.data);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Ошибка GraphDB");
    }
  }

  const filteredRows = useMemo(() => {
    const rows = datasetRows?.rows ?? [];
    const q = tableSearch.trim().toLowerCase();
    if (!q) return rows;

    return rows.filter((row: any) =>
      Object.values(row).some((value) =>
        String(value ?? "").toLowerCase().includes(q)
      )
    );
  }, [datasetRows, tableSearch]);

  return (
    <div className="lake-page">
      <header className="lake-header">
        <div>
          <span className="lake-kicker">ENERGY DATA LAKE</span>
          <h1>Каталог данных</h1>
          <p>
            PostgreSQL DWH как каталог наборов данных, GraphDB как
            семантическая карта знаний.
          </p>
        </div>

        <div className="lake-header-stats">
          <div><span>Таблицы</span><strong>{catalog?.table_count ?? "—"}</strong></div>
          <div><span>Views</span><strong>{catalog?.view_count ?? "—"}</strong></div>
          <div><span>Semantic</span><strong>{formatValue(graph?.semantic_triples)}</strong></div>
          <div><span>Provenance</span><strong>{formatValue(graph?.provenance_triples)}</strong></div>
        </div>
      </header>

      {error && <div className="lake-error">{error}</div>}

      <div className="lake-tabs">
<button
          className={tab === "postgres" ? "active" : ""}
          onClick={() => setTab("postgres")}
        >
          PostgreSQL Catalog
        </button>
        <button
          className={tab === "graph" ? "active" : ""}
          onClick={() => setTab("graph")}
        >
          Knowledge Graph
        </button>
      </div>

      {tab === "postgres" ? (
        <div className="catalog-workspace">
          <aside className="catalog-sidebar">
            <div className="catalog-sidebar-head">
              <strong>Datasets</strong>
              <span>{datasets.length}</span>
            </div>

            <input
              className="catalog-search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Поиск по каталогу…"
            />

            <div className="catalog-groups">
              {Object.entries(groupedDatasets).map(([group, items]) => {
                if (!items.length) return null;

                return (
                  <section key={group} className="catalog-group">
                    <div className="catalog-group-title">
                      <span>{groupIcon(group)}</span>
                      <strong>{groupLabel(group)}</strong>
                      <small>{items.length}</small>
                    </div>

                    {items.map((item) => (
                      <button
                        key={item.name}
                        className={selectedDataset === item.name ? "active" : ""}
                        onClick={() => setSelectedDataset(item.name)}
                      >
                        <strong>{item.label}</strong>
                        <span>{item.name}</span>
                        <small>
                          {formatValue(item.row_count)} строк · {item.kind}
                        </small>
                      </button>
                    ))}
                  </section>
                );
              })}
            </div>
          </aside>

          <main className="dataset-workspace">
            {!selectedMeta ? (
              <div className="dataset-empty">Выберите таблицу слева.</div>
            ) : (
              <>
                <div className="dataset-titlebar">
                  <div>
                    <span className="dataset-kind">
                      {selectedMeta.kind === "view" ? "VIEW" : "TABLE"}
                    </span>
                    <h2>{selectedMeta.label}</h2>
                    <p>{selectedMeta.name}</p>
                  </div>

                  <div className="dataset-summary">
                    <div><span>Строк</span><strong>{formatValue(datasetRows?.total)}</strong></div>
                    <div><span>Полей</span><strong>{selectedMeta.columns.length}</strong></div>
                    <div><span>Связей</span><strong>{relatedTables.length}</strong></div>
                  </div>
                </div>

                <div className="dataset-section">
                  <div className="section-heading">
                    <div>
                      <strong>Структура набора данных</strong>
                      <span>Человеческие названия + технические поля.</span>
                    </div>
                  </div>

                  <div className="field-cards">
                    {selectedMeta.columns.map((column) => (
                      <div className="field-card" key={column.name}>
                        <div className={`field-type ${column.kind}`}>
                          {column.kind === "numeric"
                            ? "#"
                            : column.kind === "datetime"
                              ? "◷"
                              : column.kind === "boolean"
                                ? "✓"
                                : column.kind === "json"
                                  ? "{}"
                                  : "A"}
                        </div>

                        <div>
                          <strong>{column.label}</strong>
                          <span>{column.name}</span>
                          <small>
                            {column.type}
                            {column.nullable ? " · nullable" : ""}
                          </small>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="dataset-section">
                  <div className="section-heading">
                    <div>
                      <strong>Связанные наборы данных</strong>
                      <span>
                        Переходы по FK/ID без схемы-графа.
                      </span>
                    </div>
                  </div>

                  <div className="relation-cards">
                    {!relatedTables.length && (
                      <div className="relation-empty">
                        Явных FK/ID-связей для этой таблицы не найдено.
                      </div>
                    )}

                    {relatedTables.map((item: any, index: number) => (
                      <button
                        key={`${item.name}-${index}`}
                        onClick={() => setSelectedDataset(item.name)}
                      >
                        <span className="relation-arrow">→</span>
                        <div>
                          <strong>{item.label}</strong>
                          <span>{item.name}</span>
                          <small>
                            {item.relation}
                            {item.columns?.length
                              ? ` · ${item.columns.join(", ")}`
                              : ""}
                            {item.inferred ? " · inferred" : ""}
                          </small>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="dataset-section">
                  <div className="section-heading preview-heading">
                    <div>
                      <strong>Data Preview</strong>
                      <span>
                        Первые {datasetRows?.rows?.length ?? 0} строк.
                      </span>
                    </div>

                    <input
                      value={tableSearch}
                      onChange={(event) => setTableSearch(event.target.value)}
                      placeholder="Поиск в preview…"
                    />
                  </div>

                  <div className="dataset-table-wrap">
                    <table>
                      <thead>
                        <tr>
                          {selectedMeta.columns.map((column) => (
                            <th key={column.name}>
                              <strong>{column.label}</strong>
                              <small>{column.name}</small>
                            </th>
                          ))}
                        </tr>
                      </thead>

                      <tbody>
                        {filteredRows.map((row: any, index: number) => (
                          <tr key={index}>
                            {selectedMeta.columns.map((column) => (
                              <td key={column.name}>
                                {formatValue(row[column.name])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </>
            )}
          </main>
        </div>
      ) : (
        <div className="graph-workspace">
          <main className="lake-main-card">
            <div className="lake-card-header">
              <div>
                <strong>Семантическая карта</strong>
                <span>
                  Здесь граф уместен: ГЭС, реки, регионы и организации.
                </span>
              </div>

              <span className={graph?.available ? "status-ok" : "status-off"}>
                {graph?.available ? "GraphDB online" : "GraphDB offline"}
              </span>
            </div>

            <EChart
              option={graphOption}
              onClick={(params) => {
                if (
                  params.dataType === "node" &&
                  typeof params.data?.value === "string"
                ) {
                  void openEntity(params.data.value);
                }
              }}
            />
          </main>

          <aside className="lake-inspector">
            <div className="lake-inspector-title">Сущность</div>

            {!selectedEntity ? (
              <div className="lake-empty">
                Выберите узел графа, чтобы увидеть свойства и связи.
              </div>
            ) : (
              <>
                <div className="entity-heading">
                  <strong>{selectedEntity.label}</strong>
                  <span>{selectedEntity.type}</span>
                </div>

                <div className="property-list">
                  {selectedEntity.properties.map((item: any, index: number) => (
                    <div key={index}>
                      <span>{item.label}</span>
                      <strong>{formatValue(item.display_value)}</strong>
                    </div>
                  ))}
                </div>

                {!!selectedEntity.incoming?.length && (
                  <>
                    <div className="lake-inspector-title secondary">
                      Входящие связи
                    </div>

                    <div className="incoming-list">
                      {selectedEntity.incoming.map(
                        (item: any, index: number) => (
                          <button
                            key={index}
                            onClick={() => void openEntity(item.subject)}
                          >
                            <strong>{item.subject_label}</strong>
                            <span>{item.predicate_label}</span>
                          </button>
                        )
                      )}
                    </div>
                  </>
                )}
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
