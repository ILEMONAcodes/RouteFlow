"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE_URL, ensureAccessToken, refreshSession } from "@/lib/api/auth";
import { sendCourierLocation, type CourierLocation } from "@/lib/api/deliveries";

/**
 * Live delivery updates over WebSocket, with polling as the safety net.
 *
 * Protocol: connect, send {type:"auth", access_token} first (never in
 * the URL — URLs get logged), then subscribe to one delivery. Status
 * and rider-location events arrive as hints; on reconnect the caller
 * refetches the delivery over REST because the server is the truth.
 */

export type LiveConnectionState =
  | "connecting"
  | "connected"
  | "reconnecting"
  | "offline";

export interface DeliveryStatusEvent {
  type: "delivery_status";
  delivery_id: string;
  status: string;
  event?: string;
  snapshot?: boolean;
  at: string;
}

export interface CourierLocationEvent {
  type: "courier_location";
  delivery_id: string;
  lat: number;
  lng: number;
  heading: number | null;
  accuracy: number | null;
  at: string;
}

function websocketUrl(): string {
  return `${API_BASE_URL.replace(/^http/, "ws")}/v1/ws`;
}

export interface UseDeliveryLiveOptions {
  deliveryId: string | null;
  enabled: boolean;
  onStatus?: (event: DeliveryStatusEvent) => void;
  onLocation?: (event: CourierLocationEvent) => void;
  /** Called after a reconnect (not the first connect): refetch via REST. */
  onReconnect?: () => void;
}

export function useDeliveryLive({
  deliveryId,
  enabled,
  onStatus,
  onLocation,
  onReconnect,
}: UseDeliveryLiveOptions): {
  state: LiveConnectionState;
  sendLocation: (position: {
    lat: number;
    lng: number;
    heading?: number | null;
    accuracy?: number | null;
  }) => boolean;
} {
  const [state, setState] = useState<LiveConnectionState>("offline");
  const socketRef = useRef<WebSocket | null>(null);
  const authedRef = useRef(false);
  const subscribedRef = useRef<string | null>(null);
  const deliveryIdRef = useRef(deliveryId);
  deliveryIdRef.current = deliveryId;
  const callbacksRef = useRef({ onStatus, onLocation, onReconnect });
  callbacksRef.current = { onStatus, onLocation, onReconnect };

  const sendLocation = useCallback(
    (position: {
      lat: number;
      lng: number;
      heading?: number | null;
      accuracy?: number | null;
    }): boolean => {
      const socket = socketRef.current;
      if (!socket || socket.readyState !== WebSocket.OPEN || !authedRef.current) {
        return false;
      }
      try {
        socket.send(JSON.stringify({ type: "location", ...position }));
        return true;
      } catch {
        return false;
      }
    },
    []
  );

  // Subscribe/unsubscribe when the watched delivery changes on an
  // already-open socket (for example a rider accepting a job).
  useEffect(() => {
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN || !authedRef.current) return;
    if (subscribedRef.current === deliveryId) return;
    if (subscribedRef.current) {
      socket.send(
        JSON.stringify({
          type: "unsubscribe_delivery",
          delivery_id: subscribedRef.current,
        })
      );
    }
    subscribedRef.current = deliveryId;
    if (deliveryId) {
      socket.send(
        JSON.stringify({ type: "subscribe_delivery", delivery_id: deliveryId })
      );
    }
  }, [deliveryId, state]);

  useEffect(() => {
    if (!enabled) {
      setState("offline");
      return;
    }
    let closed = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let attempt = 0;
    let hasConnected = false;
    let authRetried = false;

    const scheduleReconnect = () => {
      if (closed) return;
      setState(hasConnected ? "reconnecting" : "offline");
      const backoff = Math.min(30000, 1000 * 2 ** attempt);
      const jitter = Math.random() * 500;
      attempt += 1;
      reconnectTimer = setTimeout(() => void connect(), backoff + jitter);
    };

    const connect = async () => {
      if (closed) return;
      setState(hasConnected ? "reconnecting" : "connecting");
      const token = await ensureAccessToken().catch(() => null);
      if (closed) return;
      if (!token) {
        scheduleReconnect();
        return;
      }
      let socket: WebSocket;
      try {
        socket = new WebSocket(websocketUrl());
      } catch {
        scheduleReconnect();
        return;
      }
      socketRef.current = socket;
      authedRef.current = false;

      socket.onopen = () => {
        socket.send(JSON.stringify({ type: "auth", access_token: token }));
      };

      socket.onmessage = (raw) => {
        let message: Record<string, unknown>;
        try {
          message = JSON.parse(String(raw.data)) as Record<string, unknown>;
        } catch {
          return;
        }
        if (message.type === "auth_ok") {
          const reconnected = hasConnected;
          hasConnected = true;
          authRetried = false;
          attempt = 0;
          authedRef.current = true;
          setState("connected");
          const currentDeliveryId = deliveryIdRef.current;
          subscribedRef.current = currentDeliveryId;
          if (currentDeliveryId) {
            socket.send(
              JSON.stringify({
                type: "subscribe_delivery",
                delivery_id: currentDeliveryId,
              })
            );
          }
          if (pingTimer) clearInterval(pingTimer);
          pingTimer = setInterval(() => {
            if (socket.readyState === WebSocket.OPEN) {
              socket.send(JSON.stringify({ type: "ping" }));
            }
          }, 25000);
          if (reconnected) callbacksRef.current.onReconnect?.();
          return;
        }
        if (message.type === "delivery_status") {
          callbacksRef.current.onStatus?.(message as unknown as DeliveryStatusEvent);
          return;
        }
        if (message.type === "courier_location") {
          callbacksRef.current.onLocation?.(
            message as unknown as CourierLocationEvent
          );
          return;
        }
        if (message.type === "error" && message.code === "unauthorized") {
          // Access token expired between connect and auth: refresh once
          // and let the close handler reconnect with the fresh token.
          if (!authRetried) {
            authRetried = true;
            void refreshSession().catch(() => null);
          }
        }
      };

      socket.onclose = () => {
        if (pingTimer) clearInterval(pingTimer);
        pingTimer = null;
        authedRef.current = false;
        subscribedRef.current = null;
        if (socketRef.current === socket) socketRef.current = null;
        scheduleReconnect();
      };
      socket.onerror = () => {
        // onclose follows and handles reconnect; nothing honest to show
        // beyond the reconnecting state.
        try {
          socket.close();
        } catch {
          // already closing
        }
      };
    };

    void connect();
    return () => {
      closed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (pingTimer) clearInterval(pingTimer);
      const socket = socketRef.current;
      socketRef.current = null;
      authedRef.current = false;
      subscribedRef.current = null;
      if (socket) {
        socket.onclose = null;
        try {
          socket.close();
        } catch {
          // already closed
        }
      }
      setState("offline");
    };
  }, [enabled]);

  return { state, sendLocation };
}

function distanceMetres(
  a: { lat: number; lng: number },
  b: { lat: number; lng: number }
): number {
  const radius = 6371000;
  const dLat = ((b.lat - a.lat) * Math.PI) / 180;
  const dLng = ((b.lng - a.lng) * Math.PI) / 180;
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos((a.lat * Math.PI) / 180) *
      Math.cos((b.lat * Math.PI) / 180) *
      Math.sin(dLng / 2) ** 2;
  return radius * 2 * Math.atan2(Math.sqrt(h), Math.sqrt(1 - h));
}

export const LOCATION_PERMISSION_MESSAGE =
  "Turn on location so the customer can see you coming. " +
  "Keep the app open while delivering — location pauses when the screen is off.";

/**
 * Send the rider's GPS position while online: at most every 5 seconds
 * or 25 metres of movement, over the socket when it is up and the REST
 * fallback when it is not. Stops when disabled/unmounted.
 */
export function useRiderLocationSender({
  enabled,
  sendLocation,
}: {
  enabled: boolean;
  sendLocation: (position: {
    lat: number;
    lng: number;
    heading?: number | null;
    accuracy?: number | null;
  }) => boolean;
}): { locationError: string; ownLocation: CourierLocation | null } {
  const [locationError, setLocationError] = useState("");
  const [ownLocation, setOwnLocation] = useState<CourierLocation | null>(null);
  const sendRef = useRef(sendLocation);
  sendRef.current = sendLocation;

  useEffect(() => {
    if (!enabled) {
      setLocationError("");
      return;
    }
    if (!("geolocation" in navigator)) {
      setLocationError(LOCATION_PERMISSION_MESSAGE);
      return;
    }
    let lastSentAt = 0;
    let lastSent: { lat: number; lng: number } | null = null;
    let restFailed = false;

    const watchId = navigator.geolocation.watchPosition(
      (position) => {
        const current = {
          lat: position.coords.latitude,
          lng: position.coords.longitude,
          heading: position.coords.heading,
          accuracy: position.coords.accuracy,
        };
        setOwnLocation({ ...current, updated_at: new Date().toISOString() });
        const now = Date.now();
        const moved = lastSent ? distanceMetres(lastSent, current) : Infinity;
        if (now - lastSentAt < 5000 && moved < 25) return;
        lastSentAt = now;
        lastSent = current;
        if (sendRef.current(current)) {
          setLocationError("");
          restFailed = false;
          return;
        }
        // Socket down: REST fallback on the same throttle.
        sendCourierLocation(current)
          .then(() => {
            setLocationError("");
            restFailed = false;
          })
          .catch((error: unknown) => {
            if (!restFailed) {
              restFailed = true;
              setLocationError(
                error instanceof Error
                  ? error.message
                  : "Your location is not reaching RouteFlow. Check your network."
              );
            }
          });
      },
      () => setLocationError(LOCATION_PERMISSION_MESSAGE),
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 20000 }
    );
    return () => navigator.geolocation.clearWatch(watchId);
  }, [enabled]);

  return { locationError, ownLocation };
}
