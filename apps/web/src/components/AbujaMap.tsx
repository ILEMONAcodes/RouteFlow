"use client";

import { AREAS, findArea } from "@/lib/mock/dispatch";

/**
 * Stylized Abuja map. It stands in for real map tiles until a maps
 * provider is wired in. Live rider positions are projected onto it with
 * inverse-distance weighting from the known areas, so the marker is
 * exact at an area centre and smooth between them — approximate, like
 * the map itself, and labelled as live only when a real position exists.
 */
export function projectLatLng(lat: number, lng: number): { x: number; y: number } {
  let weightSum = 0;
  let x = 0;
  let y = 0;
  for (const area of AREAS) {
    // Scale longitude degrees to latitude degrees at Abuja's latitude.
    const dLat = lat - area.lat;
    const dLng = (lng - area.lng) * 0.988;
    const distanceSq = dLat * dLat + dLng * dLng;
    if (distanceSq < 1e-10) return { x: area.mapX, y: area.mapY };
    const weight = 1 / distanceSq;
    weightSum += weight;
    x += area.mapX * weight;
    y += area.mapY * weight;
  }
  return {
    x: Math.min(388, Math.max(12, x / weightSum)),
    y: Math.min(308, Math.max(12, y / weightSum)),
  };
}
export function AbujaMap({
  pickup,
  dropoff,
  showRoute = true,
  progress,
  riderLatLng,
  radar = false,
  nearbyRiders = true,
  className = "",
  label = "Map of Abuja showing the delivery route",
}: {
  pickup: string;
  dropoff: string;
  showRoute?: boolean;
  /**
   * 0..1 rider position along the route, for labelled example states
   * only. Real deliveries pass riderLatLng; omit both to hide the marker
   * rather than faking a position.
   */
  progress?: number;
  /** Real rider GPS position; takes precedence over progress. */
  riderLatLng?: { lat: number; lng: number } | null;
  radar?: boolean;
  nearbyRiders?: boolean;
  className?: string;
  label?: string;
}) {
  const a = findArea(pickup);
  const b = findArea(dropoff);
  const mx = (a.mapX + b.mapX) / 2;
  const my = (a.mapY + b.mapY) / 2 - 34;
  const route = `M ${a.mapX} ${a.mapY} Q ${mx} ${my} ${b.mapX} ${b.mapY}`;

  let rider: { x: number; y: number } | null = null;
  if (riderLatLng) {
    rider = projectLatLng(riderLatLng.lat, riderLatLng.lng);
  } else if (progress !== undefined) {
    const t = Math.min(1, Math.max(0, progress));
    const x = (1 - t) * (1 - t) * a.mapX + 2 * (1 - t) * t * mx + t * t * b.mapX;
    const y = (1 - t) * (1 - t) * a.mapY + 2 * (1 - t) * t * my + t * t * b.mapY;
    rider = { x, y };
  }

  const roads = [
    "M-10 250 C90 225 170 205 410 150",
    "M-10 120 C110 130 250 105 410 70",
    "M60 -10 C90 90 120 210 150 330",
    "M205 -10 C205 90 220 220 238 330",
    "M330 -10 C315 90 320 210 350 330",
    "M-10 300 C130 285 280 300 410 275",
    "M-10 45 C120 60 270 35 410 25",
  ];

  return (
    <svg
      viewBox="0 0 400 320"
      role="img"
      aria-label={label}
      className={className}
      preserveAspectRatio="xMidYMid slice"
    >
      <rect width="400" height="320" fill="#E9F0EA" />
      {/* park / green patches */}
      <ellipse cx="92" cy="185" rx="58" ry="34" fill="#D3E6D2" />
      <ellipse cx="305" cy="70" rx="66" ry="36" fill="#D3E6D2" />
      <ellipse cx="345" cy="250" rx="52" ry="30" fill="#DCEAD8" />
      <ellipse cx="55" cy="285" rx="48" ry="26" fill="#DCEAD8" />
      {/* city blocks */}
      {[
        [150, 60], [185, 88], [265, 150], [120, 205], [285, 205], [90, 130], [330, 120], [180, 255],
      ].map(([x, y], i) => (
        <rect key={i} x={x} y={y} width="34" height="22" rx="4" fill="#DFE8DF" />
      ))}
      {/* roads */}
      {roads.map((d, i) => (
        <path key={i} d={d} fill="none" stroke="#FFFFFF" strokeWidth={i < 2 ? 13 : 9} strokeLinecap="round" />
      ))}
      {roads.map((d, i) => (
        <path key={`c${i}`} d={d} fill="none" stroke="#CBD8CC" strokeWidth="1.4" strokeDasharray="7 8" />
      ))}
      {/* area labels */}
      {AREAS.map((area) => (
        <text
          key={area.name}
          x={area.mapX}
          y={area.mapY - 14}
          textAnchor="middle"
          fontSize="11"
          fontWeight="600"
          fill="#5C7263"
          style={{ fontFamily: "inherit" }}
        >
          {area.name}
        </text>
      ))}

      {nearbyRiders &&
        [
          [168, 118],
          [252, 178],
          [128, 168],
          [292, 132],
        ].map(([x, y], i) => (
          <g key={i}>
            <circle cx={x} cy={y} r="9" fill="#FFFFFF" stroke="#B9D6D6" strokeWidth="2" />
            <circle cx={x} cy={y} r="3.4" fill="#006B74" />
          </g>
        ))}

      {showRoute && (
        <>
          <path d={route} fill="none" stroke="#FFFFFF" strokeWidth="9" strokeLinecap="round" opacity="0.85" />
          <path
            d={route}
            fill="none"
            stroke="#006B74"
            strokeWidth="4.5"
            strokeLinecap="round"
            strokeDasharray="1 13"
            className="animate-route-dash"
          />
        </>
      )}

      {radar && (
        <>
          <circle cx={a.mapX} cy={a.mapY} r="46" fill="#006B74" opacity="0.14" className="origin-center animate-radar" style={{ transformOrigin: `${a.mapX}px ${a.mapY}px` }} />
          <circle cx={a.mapX} cy={a.mapY} r="46" fill="#006B74" opacity="0.14" className="animate-radar" style={{ transformOrigin: `${a.mapX}px ${a.mapY}px`, animationDelay: "0.9s" }} />
        </>
      )}

      {/* pickup pin */}
      <g>
        <circle cx={a.mapX} cy={a.mapY} r="11" fill="#FFFFFF" stroke="#006B74" strokeWidth="3" />
        <circle cx={a.mapX} cy={a.mapY} r="4" fill="#006B74" />
      </g>
      {/* drop-off pin */}
      <g transform={`translate(${b.mapX} ${b.mapY})`}>
        <path d="M0 4 C-9 -6 -11 -11 -11 -16 a11 11 0 1 1 22 0 C11 -11 9 -6 0 4Z" fill="#003F45" />
        <circle cx="0" cy="-16" r="4.2" fill="#FFFFFF" />
      </g>

      {rider && (
        <g
          style={{
            transform: `translate(${rider.x}px, ${rider.y}px)`,
            transition: "transform 0.9s cubic-bezier(0.22,1,0.36,1)",
          }}
        >
          <circle r="15" fill="#006B74" stroke="#FFFFFF" strokeWidth="3" />
          {/* simple motorbike glyph */}
          <g stroke="#FFFFFF" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round">
            <circle cx="-5.5" cy="4" r="3" />
            <circle cx="6" cy="4" r="3" />
            <path d="M-5.5 4 L-1 -2 H3 L6 4 M-1 -2 L-3.5 -5 H-6 M3 -2 L4.5 -5.5 H7" />
          </g>
        </g>
      )}
    </svg>
  );
}
