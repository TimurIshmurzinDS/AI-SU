import { weatherSymbols, type WeatherFrame } from "./weatherStyle";

const ICONS = { cloud: "☁", rain: "╱", lightning: "ϟ", "convective-potential": "△", "cyclone-candidate": "↻" };

export function WeatherSymbols({ frame }: { frame: WeatherFrame }) {
  const symbols = weatherSymbols(frame);
  if (!symbols.length) return null;
  return (
    <div className="weather-symbols" aria-label="Погодные обозначения">
      {symbols.map((symbol) => (
        <span key={symbol.kind} data-kind={symbol.kind} title={symbol.label}>
          <i aria-hidden="true">{ICONS[symbol.kind]}</i>{symbol.label}
        </span>
      ))}
    </div>
  );
}
