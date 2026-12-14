import { config } from "./config";

type MessageHandler = (data: any) => void;

export interface TripStatusMessage {
  type: "trip_status";
  trip_id: string;
  status: string;
  timestamp: string;
  data?: Record<string, unknown>;
}

export interface OfferMessage {
  type: "offer";
  trip_id: string;
  offer_id: string;
  driver_id: string;
  amount_kobo: number;
  expires_at: string;
}

export interface DriverPositionMessage {
  type: "driver_position";
  trip_id: string;
  driver_id: string;
  lat: number;
  lng: number;
  heading?: number;
  speed_kmh?: number;
}

export type WSMessage = TripStatusMessage | OfferMessage | DriverPositionMessage;

class SocketManager {
  private ws: WebSocket | null = null;
  private url: string;
  private reconnectAttempts = 0;
  private maxReconnectAttempts = 10;
  private reconnectDelay = 1000;
  private handlers: Map<string, Set<MessageHandler>> = new Map();
  private isConnecting = false;
  private shouldReconnect = true;

  constructor() {
    this.url = config.apiUrl.replace(/^http/, "ws") + "/ws";
  }

  connect(token: string): void {
    if (this.ws?.readyState === WebSocket.OPEN || this.isConnecting) return;

    this.isConnecting = true;
    this.shouldReconnect = true;

    this.ws = new WebSocket(`${this.url}?token=${token}`);

    this.ws.onopen = () => {
      this.isConnecting = false;
      this.reconnectAttempts = 0;
      this.reconnectDelay = 1000;
      this.emit("open", {});
    };

    this.ws.onmessage = (event) => {
      try {
        const message: WSMessage = JSON.parse(event.data);
        this.emit(message.type, message);
      } catch {
        console.error("Failed to parse WS message", event.data);
      }
    };

    this.ws.onclose = () => {
      this.isConnecting = false;
      this.emit("close", {});
      if (this.shouldReconnect && this.reconnectAttempts < this.maxReconnectAttempts) {
        setTimeout(() => this.connect(token), this.reconnectDelay);
        this.reconnectAttempts++;
        this.reconnectDelay = Math.min(this.reconnectDelay * 1.5, 30000);
      }
    };

    this.ws.onerror = (error) => {
      this.emit("error", error);
    };
  }

  disconnect(): void {
    this.shouldReconnect = false;
    this.ws?.close();
    this.ws = null;
  }

  on(event: string, handler: MessageHandler): () => void {
    if (!this.handlers.has(event)) {
      this.handlers.set(event, new Set());
    }
    this.handlers.get(event)!.add(handler);
    return () => this.off(event, handler);
  }

  off(event: string, handler: MessageHandler): void {
    this.handlers.get(event)?.delete(handler);
  }

  private emit(event: string, data: any): void {
    this.handlers.get(event)?.forEach((handler) => handler(data));
  }

  send(message: unknown): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message));
    }
  }
}

export const socket = new SocketManager();