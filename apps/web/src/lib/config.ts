export const config = {
  appName: process.env.NEXT_PUBLIC_APP_NAME || "RouteFlow",
  apiUrl: process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/v1",
  mapProvider: process.env.NEXT_PUBLIC_MAP_PROVIDER || "maplibre",
  mapApiKey: process.env.NEXT_PUBLIC_MAP_API_KEY || "",
  mapStyleUrl: process.env.NEXT_PUBLIC_MAP_STYLE_URL || "",
} as const;

export type Config = typeof config;