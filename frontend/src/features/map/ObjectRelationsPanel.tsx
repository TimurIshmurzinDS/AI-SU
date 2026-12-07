import { useEffect, useState } from 'react';
import { mapApi } from '../../api/map';
import { objectRelationQuery, presentObjectRelations, type ObjectRelationsResponse } from './objectRelations';

/** Identity-keyed child isolates async responses when selection changes. */
export function ObjectRelationsPanel({identity}: {identity:string}) {
  const [data, setData] = useState<ObjectRelationsResponse | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setData(null); setError(false);
    mapApi.objectRelations(objectRelationQuery(identity), controller.signal)
      .then(result => { if (!controller.signal.aborted) setData(result.data); })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [identity]);
  if (error) return <section role="status">Связи и соседние объекты сейчас недоступны.</section>;
  if (!data) return <section role="status">Загрузка связей и соседних объектов…</section>;
  const view = presentObjectRelations(data);
  return <>
    <section data-testid="confirmed-object-relations"><h3>Подтверждённые связи</h3>
      {view.relations.length ? <div className="topology-list">{view.relations.map(row => <article key={row.id}>
        <b>{row.label}</b><span>{row.source ? `${row.source} → ` : ''}{row.target}{row.via ? ` · общая река: ${row.via}` : ''}</span>
        {row.sourceUrls.map((url,index) => <a key={url} href={url} target="_blank" rel="noreferrer">Источник связи{row.sourceUrls.length > 1 ? ` ${index + 1}` : ''} ↗</a>)}
        {row.localSources.map(source => <details key={source.relationId}><summary>Локальный источник: {source.name}</summary>
          <small>Связь: {source.relationId}</small><small>Положение в источнике: {source.locator}</small>
          {source.documents.length ? source.documents.map((document,index)=><small key={index}>{String(document.original_filename ?? document.asset_id ?? 'Архивный документ')} · SHA-256: {String(document.sha256)}</small>)
            : <small>Хеш документа не опубликован в доступной записи; идентификатор связи и положение в источнике сохранены.</small>}
        </details>)}
      </article>)}</div> : <p className="inspector-empty">Подтверждённые именованные связи с доступным источником не найдены.</p>}
    </section>
    <section data-testid="spatial-object-neighbors"><h3>Соседние объекты</h3>
      <small>По геометрии; близость и пересечение не подтверждают направление стока или водоснабжение.</small>
      {view.neighbors.length ? <div className="topology-list">{view.neighbors.map(row => <article key={row.id}>
        <b>{row.label}</b><span>{row.distance}</span>
        {row.sourceUrl && <a href={row.sourceUrl} target="_blank" rel="noreferrer">Источник геометрии ↗</a>}
      </article>)}</div> : <p className="inspector-empty">Именованные соседи не найдены в доступной геометрии.</p>}
      {data.spatial_query?.radius_m != null && <small>Радиус поиска: {data.spatial_query.radius_m} м{data.spatial_query.truncated ? ' · показана часть результатов' : ''}.</small>}
      {!!data.blockers?.length && <small className="inspector-blocker">Ограничения: {data.blockers.join(', ')}</small>}
    </section>
  </>;
}
