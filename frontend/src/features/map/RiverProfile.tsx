export function RiverProfile({ profile }: { profile: Record<string, unknown> }) {
  return (
    <div className="river-profile">
      <span>РЕЧНОЙ ОБЪЕКТ</span>
      <h2>{String(profile.canonical_name ?? profile.name ?? "Река")}</h2>
      <dl>
        {Object.entries(profile).slice(0, 10).map(([key, value]) => (
          <div key={key}><dt>{key}</dt><dd>{String(value ?? "—")}</dd></div>
        ))}
      </dl>
    </div>
  );
}
