import axios, { AxiosError, AxiosInstance, InternalAxiosRequestConfig } from "axios";
import { config } from "./config";

class ApiClient {
  private client: AxiosInstance;
  private refreshTokenPromise: Promise<string> | null = null;

  constructor() {
    this.client = axios.create({
      baseURL: config.apiUrl,
      headers: { "Content-Type": "application/json" },
      withCredentials: true,
    });

    this.client.interceptors.request.use(
      (config: InternalAxiosRequestConfig) => {
        const accessToken = typeof window !== "undefined" ? localStorage.getItem("access_token") : null;
        if (accessToken && config.headers) {
          config.headers.Authorization = `Bearer ${accessToken}`;
        }
        return config;
      },
      (error) => Promise.reject(error)
    );

    this.client.interceptors.response.use(
      (response) => response,
      async (error: AxiosError) => {
        const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean };

        if (error.response?.status === 401 && !originalRequest._retry) {
          originalRequest._retry = true;

          try {
            const newToken = await this.refreshAccessToken();
            if (originalRequest.headers) {
              originalRequest.headers.Authorization = `Bearer ${newToken}`;
            }
            return this.client(originalRequest);
          } catch {
            this.clearAuth();
            if (typeof window !== "undefined") {
              window.location.href = "/auth/login";
            }
            return Promise.reject(error);
          }
        }

        return Promise.reject(error);
      }
    );
  }

  private async refreshAccessToken(): Promise<string> {
    if (this.refreshTokenPromise) {
      return this.refreshTokenPromise;
    }

    this.refreshTokenPromise = (async () => {
      const response = await axios.post(
        `${config.apiUrl}/auth/refresh`,
        {},
        { withCredentials: true }
      );
      const { access_token } = response.data;
      if (typeof window !== "undefined") {
        localStorage.setItem("access_token", access_token);
      }
      return access_token;
    })();

    try {
      return await this.refreshTokenPromise;
    } finally {
      this.refreshTokenPromise = null;
    }
  }

  clearAuth(): void {
    if (typeof window !== "undefined") {
      localStorage.removeItem("access_token");
    }
  }

  setAccessToken(token: string): void {
    if (typeof window !== "undefined") {
      localStorage.setItem("access_token", token);
    }
  }

  getAccessToken(): string | null {
    if (typeof window !== "undefined") {
      return localStorage.getItem("access_token");
    }
    return null;
  }

  async request<T>(method: string, url: string, data?: unknown, options?: { idempotencyKey?: string }): Promise<T> {
    const headers: Record<string, string> = {};
    if (options?.idempotencyKey) {
      headers["Idempotency-Key"] = options.idempotencyKey;
    }
    const response = await this.client.request<T>({ method, url, data, headers });
    return response.data;
  }

  get<T>(url: string, params?: Record<string, unknown>): Promise<T> {
    return this.client.get<T>(url, { params }).then((r) => r.data);
  }

  post<T>(url: string, data?: unknown, options?: { idempotencyKey?: string }): Promise<T> {
    return this.request<T>("POST", url, data, options);
  }

  put<T>(url: string, data?: unknown): Promise<T> {
    return this.request<T>("PUT", url, data);
  }

  patch<T>(url: string, data?: unknown): Promise<T> {
    return this.request<T>("PATCH", url, data);
  }

  delete<T>(url: string): Promise<T> {
    return this.request<T>("DELETE", url);
  }
}

export const api = new ApiClient();