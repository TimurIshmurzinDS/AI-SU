import { presentRiverProfile } from "./inspector";

export function RiverProfile({ profile }: { profile: Record<string, unknown> }) {
  const fields = presentRiverProfile(profile);
  return (
    <div className="river-profile">
      <span>ВЫБРАННЫЙ ВОДНЫЙ ОБЪЕКТ</span>
      <h2>{String(profile.canonical_name ?? profile.name ?? "Водный объект")}</h2>
      <dl>
        {fields.map((field) => (
          <div key={field.key}><dt>{field.label}</dt><dd>{field.value}</dd></div>
        ))}
      </dl>
    </div>
  );
}
