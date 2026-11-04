import type L from "leaflet";

export interface WindVector {
  lat: number;
  lon: number;
  u: number;
  v: number;
  speed: number;
  direction_degrees?: number;
}

interface Particle { x: number; y: number; age: number }

export function interpolateVector(field: WindVector[], lat: number, lon: number) {
  if (!field.length) return null;
  const ranked = field.map((vector) => ({
    vector,
    distance: Math.hypot(vector.lat - lat, vector.lon - lon),
  })).sort((left, right) => left.distance - right.distance).slice(0, 4);
  if (ranked[0].distance === 0) {
    const { u, v, speed } = ranked[0].vector;
    return { u, v, speed };
  }
  let weightSum = 0;
  let u = 0;
  let v = 0;
  let speed = 0;
  for (const candidate of ranked) {
    const weight = 1 / candidate.distance;
    weightSum += weight;
    u += candidate.vector.u * weight;
    v += candidate.vector.v * weight;
    speed += candidate.vector.speed * weight;
  }
  return { u: u / weightSum, v: v / weightSum, speed: speed / weightSum };
}

export function clipParticle(point: { x: number; y: number }, width: number, height: number) {
  return {
    x: point.x < 0 ? width : point.x > width ? 0 : point.x,
    y: point.y < 0 ? height : point.y > height ? 0 : point.y,
  };
}

export function shouldAnimateWind(reducedMotion: boolean, visibility: DocumentVisibilityState) {
  return !reducedMotion && visibility === "visible";
}

export class WindParticleLayer {
  private readonly map: L.Map;
  private readonly canvas = document.createElement("canvas");
  private readonly context: CanvasRenderingContext2D;
  private field: WindVector[] = [];
  private particles: Particle[] = [];
  private frame: number | null = null;
  private opacity = .72;
  private reducedMotion = false;

  constructor(map: L.Map) {
    this.map = map;
    const context = this.canvas.getContext("2d");
    if (!context) throw new Error("Canvas 2D is unavailable");
    this.context = context;
    this.canvas.className = "wind-particle-layer leaflet-zoom-hide";
    this.canvas.style.position = "absolute";
    this.canvas.style.pointerEvents = "none";
    map.getPanes().overlayPane.append(this.canvas);
    map.on("resize moveend zoomend", this.resize);
    document.addEventListener("visibilitychange", this.visibilityChanged);
    this.resize();
  }

  private resize = () => {
    const size = this.map.getSize();
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.round(size.x * ratio);
    this.canvas.height = Math.round(size.y * ratio);
    this.canvas.style.width = `${size.x}px`;
    this.canvas.style.height = `${size.y}px`;
    const origin = this.map.containerPointToLayerPoint([0, 0]);
    this.canvas.style.transform = `translate(${origin.x}px, ${origin.y}px)`;
    this.context.setTransform(ratio, 0, 0, ratio, 0, 0);
    this.particles = Array.from({ length: Math.min(360, Math.max(80, Math.round(size.x / 3))) }, () => ({
      x: Math.random() * size.x, y: Math.random() * size.y, age: Math.random() * 80,
    }));
  };

  private visibilityChanged = () => {
    if (shouldAnimateWind(this.reducedMotion, document.visibilityState)) this.start();
    else this.stop();
  };

  setField(field: WindVector[]) { this.field = field; }
  setOpacity(opacity: number) { this.opacity = Math.max(0, Math.min(1, opacity)); }
  setReducedMotion(reduced: boolean) { this.reducedMotion = reduced; this.visibilityChanged(); }

  private draw = () => {
    const size = this.map.getSize();
    this.context.globalCompositeOperation = "destination-in";
    this.context.fillStyle = "rgba(0,0,0,.9)";
    this.context.fillRect(0, 0, size.x, size.y);
    this.context.globalCompositeOperation = "source-over";
    this.context.strokeStyle = `rgba(236,254,255,${this.opacity})`;
    this.context.lineWidth = 2;
    this.context.lineCap = "round";
    this.context.shadowColor = "rgba(8,47,73,.6)";
    this.context.shadowBlur = 2;
    for (const particle of this.particles) {
      const latLng = this.map.containerPointToLatLng([particle.x, particle.y]);
      const wind = interpolateVector(this.field, latLng.lat, latLng.lng);
      if (!wind || particle.age > 95) {
        particle.x = Math.random() * size.x;
        particle.y = Math.random() * size.y;
        particle.age = 0;
        continue;
      }
      const next = { x: particle.x + wind.u * .55, y: particle.y - wind.v * .55 };
      if (next.x < 0 || next.x > size.x || next.y < 0 || next.y > size.y) {
        // Never connect an exiting particle to the opposite viewport edge.
        // That wrap produced horizontal/vertical lines spanning the whole map.
        particle.x = Math.random() * size.x;
        particle.y = Math.random() * size.y;
        particle.age = 0;
        continue;
      }
      this.context.beginPath();
      this.context.moveTo(particle.x, particle.y);
      this.context.lineTo(next.x, next.y);
      this.context.stroke();
      particle.x = next.x;
      particle.y = next.y;
      particle.age += 1;
    }
    this.frame = requestAnimationFrame(this.draw);
  };

  start() {
    if (this.frame !== null || !this.field.length || !shouldAnimateWind(this.reducedMotion, document.visibilityState)) return;
    this.frame = requestAnimationFrame(this.draw);
  }

  stop() {
    if (this.frame !== null) cancelAnimationFrame(this.frame);
    this.frame = null;
    this.context.clearRect(0, 0, this.canvas.width, this.canvas.height);
  }

  destroy() {
    this.stop();
    this.map.off("resize moveend zoomend", this.resize);
    document.removeEventListener("visibilitychange", this.visibilityChanged);
    this.canvas.remove();
  }
}
