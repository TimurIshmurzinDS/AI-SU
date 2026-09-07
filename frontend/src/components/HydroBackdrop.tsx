import "./HydroBackdrop.css";

export default function HydroBackdrop() {
  return (
    <div className="hydro-backdrop" aria-hidden="true">
      <div className="hydro-river">
        <span className="hydro-current hydro-current-1" />
        <span className="hydro-current hydro-current-2" />
        <span className="hydro-current hydro-current-3" />
      </div>

      <div className="hydro-turbine">
        <div className="hydro-wheel">
          <i className="hydro-spoke s1" />
          <i className="hydro-spoke s2" />
          <i className="hydro-spoke s3" />
          <i className="hydro-spoke s4" />
          <i className="hydro-spoke s5" />
          <i className="hydro-spoke s6" />
          <i className="hydro-spoke s7" />
          <i className="hydro-spoke s8" />
          <i className="hydro-hub" />
        </div>
        <div className="hydro-turbine-base" />
      </div>

      <div className="hydro-energy-line">
        <i className="hydro-pulse p1" />
        <i className="hydro-pulse p2" />
        <i className="hydro-pulse p3" />
      </div>

      <i className="hydro-mark m1" />
      <i className="hydro-mark m2" />
      <i className="hydro-mark m3" />
    </div>
  );
}
