import { clsx } from "clsx";

/**
 * RouteFlow Logo A: an R formed by a delivery route ending in a location
 * pin, with a mint parcel in the counter of the R.
 * tone: "color" on white, "white" on teal/photo, "tile" inside an app-icon tile.
 */
export function LogoMark({
  size = 40,
  tone = "color",
  className,
}: {
  size?: number;
  tone?: "color" | "white" | "tile";
  className?: string;
}) {
  const stroke = tone === "color" ? "#006B74" : "#FFFFFF";
  const parcelTop = tone === "color" ? "#D7ECEC" : "#D7ECEC";
  const parcelLeft = tone === "color" ? "#A8D3D3" : "#A8D3D3";
  const parcelRight = tone === "color" ? "#7FB8BA" : "#7FB8BA";
  const pinHole = tone === "color" ? "#FFFFFF" : "#006B74";

  const mark = (
    <>
      {/* R: stem, bowl, then the leg runs on as the route to the pin */}
      <path
        d="M19 52 V14 H32 a10 10 0 0 1 0 20 H19"
        fill="none"
        stroke={stroke}
        strokeWidth="6.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M30 34 L43.5 46.5"
        fill="none"
        stroke={stroke}
        strokeWidth="6.5"
        strokeLinecap="round"
      />
      {/* mint parcel in the counter */}
      <g>
        <polygon points="28,17.5 33.5,20.6 28,23.7 22.5,20.6" fill={parcelTop} />
        <polygon points="22.5,20.6 28,23.7 28,29.5 22.5,26.4" fill={parcelLeft} />
        <polygon points="33.5,20.6 28,23.7 28,29.5 33.5,26.4" fill={parcelRight} />
      </g>
      {/* location pin at the end of the route */}
      <path
        d="M49 39.5c-4.4 0-8 3.5-8 7.9 0 5.6 8 13.1 8 13.1s8-7.5 8-13.1c0-4.4-3.6-7.9-8-7.9Z"
        fill={stroke}
      />
      <circle cx="49" cy="47.4" r="3.1" fill={pinHole} />
    </>
  );

  if (tone === "tile") {
    return (
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        role="img"
        aria-label="RouteFlow logo"
        className={className}
      >
        <rect width="64" height="64" rx="14" fill="#006B74" />
        <g transform="translate(4.5 4.5) scale(0.86)">{mark}</g>
      </svg>
    );
  }

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      role="img"
      aria-label="RouteFlow logo"
      className={className}
    >
      {mark}
    </svg>
  );
}

export function Logo({
  size = 40,
  tone = "color",
  className,
  wordmarkClassName,
}: {
  size?: number;
  tone?: "color" | "white" | "tile";
  className?: string;
  wordmarkClassName?: string;
}) {
  const dark = tone === "color";
  return (
    <span className={clsx("inline-flex items-center gap-2.5", className)}>
      <LogoMark size={size} tone={tone === "tile" ? "tile" : tone} />
      <span
        className={clsx(
          "text-[22px] font-bold leading-none tracking-tight",
          dark ? "text-ink" : "text-white",
          wordmarkClassName
        )}
      >
        Route<span className={dark ? "text-teal" : "text-teal-mint"}>Flow</span>
      </span>
    </span>
  );
}
