"use client";

import { useEffect, useState } from "react";
import { Button, Card, CardContent, CardHeader, Input } from "@/components/ui";
import { Users, Car, List, CurrencyDollar, Warning, MagnifyingGlass, Funnel, CaretDown, CaretUp, SignOut } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { formatKobo } from "@/lib/money";
import { useAuthStore } from "@/lib/store";
import { config } from "@/lib/config";

const tabs = [
  { id: "drivers", label: "Drivers", icon: Users },
  { id: "trips", label: "Live Trips", icon: Car },
  { id: "fares", label: "Fare Rules", icon: CurrencyDollar },
  { id: "payouts", label: "Payouts", icon: CurrencyDollar },
  { id: "sos", label: "SOS Alerts", icon: Warning },
];

export default function AdminPage() {
  const { clearAuth } = useAuthStore();
  const [activeTab, setActiveTab] = useState("drivers");
  const [drivers, setDrivers] = useState<any[]>([]);
  const [trips, setTrips] = useState<any[]>([]);
  const [fareRules, setFareRules] = useState<any[]>([]);
  const [sosAlerts, setSosAlerts] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  useEffect(() => {
    loadData(activeTab);
  }, [activeTab]);

  const loadData = async (tab: string) => {
    setLoading(true);
    try {
      if (tab === "drivers") {
        const res = await api.get<any[]>("/admin/drivers", { params: { status: statusFilter, limit: 50 } });
        setDrivers(res);
      } else if (tab === "trips") {
        const res = await api.get<any[]>("/admin/trips", { params: { status: statusFilter, limit: 50 } });
        setTrips(res);
      } else if (tab === "fares") {
        const res = await api.get<any[]>("/admin/fare-rules");
        setFareRules(res);
      } else if (tab === "sos") {
        const res = await api.get<any[]>("/admin/sos", { params: { status: statusFilter, limit: 50 } });
        setSosAlerts(res);
      }
    } catch (e) {
      console.error("Failed to load admin data", e);
    } finally {
      setLoading(false);
    }
  };

  const handleDocumentReview = async (documentId: string, action: "approve" | "reject") => {
    try {
      await api.put(`/admin/drivers/documents/${documentId}`, { action });
      loadData("drivers");
    } catch (e: any) {
      alert(e.response?.data?.message || "Failed to review document");
    }
  };

  const handleLogout = () => {
    clearAuth();
    window.location.href = "/";
  };

  const renderDrivers = () => (
    <div className="space-y-3">
      {drivers.map((driver) => (
        <Card key={driver.id} padding="sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-3">
              <div className="w-10 h-10 rounded-full bg-raised-light dark:bg-raised-dark flex items-center justify-center">
                <Users size={20} weight="bold" className="text-muted-light dark:text-muted-dark" />
              </div>
              <div>
                <p className="font-medium text-text-light dark:text-text-dark">{driver.full_name}</p>
                <p className="text-sm text-muted-light dark:text-muted-dark">{driver.phone}</p>
              </div>
            </div>
            <div className="flex items-center space-x-2">
              <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                driver.status === "approved" ? "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400" :
                driver.status === "pending" ? "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400" :
                "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400"
              }`}>
                {driver.status}
              </span>
              <Button variant="ghost" size="sm" onClick={() => {}}>
                <CaretDown size={16} weight="bold" />
              </Button>
            </div>
          </div>
        </Card>
      ))}
    </div>
  );

  const renderTrips = () => (
    <div className="space-y-3">
      {trips.map((trip) => (
        <Card key={trip.id} padding="sm">
          <div className="flex items-center justify-between">
            <div className="flex-1">
              <p className="font-medium text-text-light dark:text-text-dark">{trip.pickup_address} → {trip.dropoff_address}</p>
              <p className="text-sm text-muted-light dark:text-muted-dark">{trip.rider_name} • {trip.driver_name || "No driver"}</p>
            </div>
            <span className={`px-2 py-1 rounded-full text-xs font-medium ${
              trip.status === "in_progress" ? "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400" :
              trip.status === "requested" ? "bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400" :
              "bg-muted-light/20 text-muted-light dark:bg-muted-dark/20 dark:text-muted-dark"
            }`}>
              {trip.status}
            </span>
          </div>
        </Card>
      ))}
    </div>
  );

  const renderFares = () => (
    <div className="space-y-3">
      {fareRules.map((rule) => (
        <Card key={rule.id} padding="sm">
          <div className="flex items-center justify-between">
            <div>
              <p className="font-semibold text-text-light dark:text-text-dark capitalize">{rule.category}</p>
              <p className="text-sm text-muted-light dark:text-muted-dark">
                Base: {formatKobo(rule.base_kobo)} • Per km: {formatKobo(rule.per_km_kobo)} • Per min: {formatKobo(rule.per_min_kobo)}
              </p>
            </div>
            <div className="flex items-center space-x-2">
              <span className={`px-2 py-1 rounded-full text-xs font-medium ${rule.is_active ? "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400" : "bg-muted-light/20 text-muted-light dark:bg-muted-dark/20 dark:text-muted-dark"}`}>
                {rule.is_active ? "Active" : "Inactive"}
              </span>
              <Button variant="ghost" size="sm">Edit</Button>
            </div>
          </div>
        </Card>
      ))}
    </div>
  );

  const renderSOS = () => (
    <div className="space-y-3">
      {sosAlerts.map((alert) => (
        <Card key={alert.id} padding="sm" variant="outlined">
          <div className="flex items-start justify-between">
            <div className="flex-1">
              <div className="flex items-center space-x-2 mb-1">
                <span className="px-2 py-1 rounded-full text-xs font-medium bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400">
                  {alert.status.toUpperCase()}
                </span>
                <span className="text-sm text-muted-light dark:text-muted-dark">{new Date(alert.created_at).toLocaleString()}</span>
              </div>
              <p className="font-medium text-text-light dark:text-text-dark">{alert.user_name} ({alert.user_role})</p>
              <p className="text-sm text-muted-light dark:text-muted-dark">{alert.address || `Lat: ${alert.lat}, Lng: ${alert.lng}`}</p>
            </div>
            <Button variant="ghost" size="sm" onClick={() => {}}>View</Button>
          </div>
        </Card>
      ))}
    </div>
  );

  return (
    <div className="min-h-screen bg-surface-light dark:bg-surface-dark flex">
      {/* Sidebar */}
      <aside className="w-64 bg-raised-light dark:bg-raised-dark border-r border-muted-light/20 dark:border-muted-dark/20 flex flex-col h-screen fixed left-0 top-0 z-40">
        <div className="p-4 border-b border-muted-light/20 dark:border-muted-dark/20">
          <span className="text-xl font-black tracking-tight text-accent-light dark:text-accent-dark">{config.appName}</span>
          <p className="text-xs text-muted-light dark:text-muted-dark mt-1">Admin Panel</p>
        </div>
        <nav className="flex-1 p-4 space-y-1 overflow-y-auto">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`w-full flex items-center space-x-3 px-3 py-2.5 rounded-[10px] text-sm font-medium transition ${
                activeTab === tab.id
                  ? "bg-accent-light/10 text-accent-light dark:bg-accent-dark/10 dark:text-accent-dark"
                  : "text-muted-light hover:bg-raised-light dark:text-muted-dark dark:hover:bg-raised-dark"
              }`}
            >
              <tab.icon size={20} weight="bold" />
              <span>{tab.label}</span>
            </button>
          ))}
        </nav>
        <div className="p-4 border-t border-muted-light/20 dark:border-muted-dark/20">
          <Button variant="ghost" className="w-full justify-start" onClick={handleLogout}>
            <SignOut size={20} weight="bold" className="mr-2" />
            Sign Out
          </Button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 ml-64 p-6 space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-text-light dark:text-text-dark">{tabs.find(t => t.id === activeTab)?.label}</h1>
            <p className="text-muted-light dark:text-muted-dark">Manage your {tabs.find(t => t.id === activeTab)?.label.toLowerCase()}</p>
          </div>
          <div className="flex items-center space-x-2">
            <Input
              placeholder="Search..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-64"
              leftIcon={<MagnifyingGlass size={20} weight="bold" />}
            />
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-3 py-2 rounded-[10px] bg-raised-light dark:bg-raised-dark border border-muted-light/20 dark:border-muted-dark/20 text-sm"
            >
              <option value="">All Status</option>
              <option value="pending">Pending</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
              <option value="active">Active</option>
              <option value="completed">Completed</option>
            </select>
            <Button onClick={() => loadData(activeTab)} loading={loading}>
              <Funnel size={20} weight="bold" />
            </Button>
          </div>
        </div>

        <Card>
          <CardContent className="pt-0">
            {loading ? (
              <div className="flex items-center justify-center py-12">
                <div className="animate-spin rounded-full h-8 w-8 border-4 border-accent-light border-t-transparent" />
              </div>
            ) : (
              <>
                {activeTab === "drivers" && renderDrivers()}
                {activeTab === "trips" && renderTrips()}
                {activeTab === "fares" && renderFares()}
                {activeTab === "sos" && renderSOS()}
                {activeTab === "payouts" && (
                  <div className="text-center py-12 text-muted-light dark:text-muted-dark">
                    Payouts management coming soon
                  </div>
                )}
              </>
            )}
          </CardContent>
        </Card>
      </main>
    </div>
  );
}