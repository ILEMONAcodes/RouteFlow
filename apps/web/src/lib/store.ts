import { create } from "zustand";
import { persist } from "zustand/middleware";

interface AuthState {
  userId: string | null;
  role: "rider" | "driver" | "admin" | null;
  isAuthenticated: boolean;
  setAuth: (userId: string, role: "rider" | "driver" | "admin") => void;
  clearAuth: () => void;
}

interface UIState {
  isOnline: boolean;
  setOnline: (online: boolean) => void;
  theme: "light" | "dark" | "system";
  setTheme: (theme: "light" | "dark" | "system") => void;
  sidebarOpen: boolean;
  toggleSidebar: () => void;
  bottomSheetOpen: boolean;
  bottomSheetContent: string | null;
  openBottomSheet: (content: string) => void;
  closeBottomSheet: () => void;
}

interface TripState {
  activeTripId: string | null;
  setActiveTrip: (tripId: string | null) => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      userId: null,
      role: null,
      isAuthenticated: false,
      setAuth: (userId, role) => set({ userId, role, isAuthenticated: true }),
      clearAuth: () => set({ userId: null, role: null, isAuthenticated: false }),
    }),
    { name: "routeflow-auth" }
  )
);

export const useUIStore = create<UIState>()(
  persist(
    (set) => ({
      isOnline: true,
      setOnline: (online) => set({ isOnline: online }),
      theme: "system",
      setTheme: (theme) => {
        set({ theme });
        if (theme === "dark" || (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches)) {
          document.documentElement.classList.add("dark");
        } else {
          document.documentElement.classList.remove("dark");
        }
      },
      sidebarOpen: false,
      toggleSidebar: () => set((state) => ({ sidebarOpen: !state.sidebarOpen })),
      bottomSheetOpen: false,
      bottomSheetContent: null,
      openBottomSheet: (content) => set({ bottomSheetOpen: true, bottomSheetContent: content }),
      closeBottomSheet: () => set({ bottomSheetOpen: false, bottomSheetContent: null }),
    }),
    { name: "routeflow-ui" }
  )
);

export const useTripStore = create<TripState>()(
  persist(
    (set) => ({
      activeTripId: null,
      setActiveTrip: (tripId) => set({ activeTripId: tripId }),
    }),
    { name: "routeflow-trip" }
  )
);