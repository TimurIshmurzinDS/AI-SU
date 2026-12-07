import { useMemo, useState } from 'react';
import { Brush, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { formatMonthsCount } from '../../utils/formatters';
import { riverSeries, displayRiverUnit } from './model';
import './river-statistics.css';
const number = (x: number | null) => x === null ? 'Нет данных' : x.toLocaleString('ru-RU', { maximumFractionDigits: 3 });
export function RiverStatisticsAttachment({ content }: { content: unknown }) {
  const groups = useMemo(() => riverSeries(content), [content]);
  const [selected, setSelected] = useState('');
  const group = groups.find(x => x.key === selected) ?? groups[0];
  if (!group) return null;
  const metric = group.parameter === 'discharge' ? 'Расход воды' : 'Уровень воды';
  const unit = displayRiverUnit(group.unit);
  return <section className="river-statistics" data-testid="river-statistics" aria-label="Графики водных показателей">
    <h3>Динамика по гидропостам</h3>
    <label>Гидропост и показатель<select data-testid="river-series-select" value={group.key} onChange={e => setSelected(e.target.value)}>
      {groups.map(g => <option key={g.key} value={g.key}>{g.station_name} — {g.parameter === 'discharge' ? 'Расход' : 'Уровень'}, {displayRiverUnit(g.unit)}</option>)}
    </select></label>
    <p>{metric}, {unit}. Средние по доступным непротиворечивым суточным значениям; неполные месяцы могут быть смещены. Пропуски не соединяются и не заменяются нулём.</p>
    {group.parameter === 'water_level' && <p>Уровень относительно местного нуля этого поста; абсолютные отметки разных постов не сопоставляются.</p>}
    <div className="river-statistics-chart" role="img" aria-label={`${group.station_name}: ${metric}, ${group.rows[0].month_label} — ${group.rows.at(-1)!.month_label}`}>
      <ResponsiveContainer width="100%" height={300}><LineChart data={group.rows} margin={{ top: 10, right: 20, left: 10, bottom: 10 }}>
        <CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="month_label" minTickGap={50} /><YAxis width={65} domain={['auto','auto']} />
        <Tooltip formatter={value => [number(typeof value === 'number' ? value : null), `${metric}, ${unit}`]} />
        <Line type="linear" dataKey="average_value" stroke="var(--hydro-accent, #168bc3)" dot={false} connectNulls={false} isAnimationActive={false} />
        <Brush dataKey="month_label" height={22} />
      </LineChart></ResponsiveContainer>
    </div>
    <details><summary>Месячная таблица: {formatMonthsCount(group.rows.length, 'ru')}</summary>
      <div className="river-statistics-table"><table><caption>{group.station_name} — {metric}, {unit}</caption>
        <thead><tr><th>Месяц</th><th>Среднее</th><th>Минимум</th><th>Максимум</th><th>Дней / календарных</th><th>Конфликтных дней</th><th>Даты исходных записей</th></tr></thead>
        <tbody>{group.rows.map(r => <tr key={r.month_label}><td>{r.month_label}</td><td>{number(r.average_value)}</td><td>{number(r.minimum_value)}</td><td>{number(r.maximum_value)}</td><td>{r.valid_days} / {r.expected_days}</td><td>{r.conflicting_days}</td><td>{r.period_start ?? '—'} — {r.period_end ?? '—'}</td></tr>)}</tbody>
      </table></div>
    </details>
  </section>;
}
