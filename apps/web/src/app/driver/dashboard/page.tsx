"use client";

import { useEffect, useState } from "react";
import { Button, Card, CardContent, CardHeader } from "@/components/ui";
import { MapPin, Wallet, CreditCard, Gear, SignOut, Car, CheckCircle, XCircle, CaretDown } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { formatKobo } from "@/lib/money";
import { useAuthStore, useUIStore } from "@/lib/store";
import { config } from "@/lib/config";

export default function DriverHomePage() {
  const { userId, clearAuth } = useAuthStore();
  const { isOnline, setOnline } = useUIStore();
  const [earnings, setEarnings] = useState({ today_kobo: 0, this_week_kobo: 0, this_month_kobo: 0, pending_payout_kobo: 0, debt_kobo: 0 });
  const [profile, setProfile] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadData();
  }, []);

  const loadData = async () => {
    try {
      const [earningsRes, profileRes] = await Promise.all([
        api.get<{ today_kobo: number; this_week_kobo: number; this_month_kobo: number; pending_payout_kobo: number; debt_kobo: number }>("/drivers/earnings"),
        api.get<any>("/drivers/me"),
      ]);
      setEarnings(earningsRes);
      setProfile(profileRes);
    } catch (e) {
      console.error("Failed to load driver data", e);
    } finally {
      setLoading(false);
    }
  };

  const toggleOnline = async () => {
    try {
      await api.put("/drivers/availability", { is_online: !isOnline, lat: 9.0579, lng: 7.3986 });
      setOnline(!isOnline);
    } catch (e: any) {
      alert(e.response?.data?.message || "Failed to update status");
    }
  };

  const handleLogout = () => {
    clearAuth();
    api.clearAuth();
    window.location.href = "/";
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-surface-light dark:bg-surface-dark flex items-center justify-center">
        <div className="animate-spin rounded-full h-8 w-8 border-4 border-accent-light border-t-transparent" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-surface-light dark:bg-surface-dark">
      {/* Header */}
      <header className="sticky top-0 z-50 backdrop-blur-md bg-surface-light/90 dark:bg-surface-dark/90 border-b border-muted-light/20 dark:border-muted-dark/20 px-4 py-4 flex items-center justify-between">
        <div className="flex items-center space-x-3">
          <span className="text-xl font-black tracking-tight text-accent-light dark:text-accent-dark">{config.appName}</span>
          <span className="text-sm text-muted-light dark:text-muted-dark">Driver</span>
        </div>
        <div className="flex items-center space-x-4">
          <Button variant="ghost" size="sm" onClick={handleLogout}>
            <SignOut size={20} weight="bold" />
          </Button>
        </div>
      </header>

      <main className="p-4 space-y-4 max-w-xl mx-auto">
        {/* Online Toggle */}
        <Card>
          <CardContent className="pt-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-3">
                <div className={`w-12 h-12 rounded-full flex items-center justify-center ${isOnline ? "bg-green-100 dark:bg-green-900/30" : "bg-raised-light dark:bg-raised-dark"}`}>
                  <Car size={24} weight="bold" className={isOnline ? "text-green-600 dark:text-green-400" : "text-muted-light dark:text-muted-dark"} />
                </div>
                <div>
                  <p className="font-semibold text-text-light dark:text-text-dark">Driver Status</p>
                  <p className="text-sm text-muted-light dark:text-muted-dark">{isOnline ? "Online - Receiving requests" : "Offline"}</p>
                </div>
              </div>
              <Button
                onClick={toggleOnline}
                variant={isOnline ? "secondary" : "primary"}
                className="w-32"
              >
                {isOnline ? "Go Offline" : "Go Online"}
              </Button>
            </div>
          </CardContent>
        </Card>

        {/* Earnings */}
        <Card>
          <CardHeader title="Earnings" subtitle="Today's performance" />
          <CardContent className="pt-0">
            <div className="grid grid-cols-2 gap-4 mb-4">
              <div className="p-4 rounded-[10px] bg-raised-light dark:bg-raised-dark">
                <p className="text-sm text-muted-light dark:text-muted-dark">Today</p>
                <p className="text-2xl font-bold text-text-light dark:text-text-dark">{formatKobo(earnings.today_kobo)}</p>
              </div>
              <div className="p-4 rounded-[10px] bg-raised-light dark:bg-raised-dark">
                <p className="text-sm text-muted-light dark:text-muted-dark">This Week</p>
                <p className="text-2xl font-bold text-text-light dark:text-text-dark">{formatKobo(earnings.this_week_kobo)}</p>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div className="p-4 rounded-[10px] bg-raised-light dark:bg-raised-dark">
                <p className="text-sm text-muted-light dark:text-muted-dark">This Month</p>
                <p className="text-2xl font-bold text-text-light dark:text-text-dark">{formatKobo(earnings.this_month_kobo)}</p>
              </div>
              <div className="p-4 rounded-[10px] bg-raised-light dark:bg-raised-dark">
                <p className="text-sm text-muted-light dark:text-muted-dark">Pending Payout</p>
                <p className="text-2xl font-bold text-accent-light dark:text-accent-dark">{formatKobo(earnings.pending_payout_kobo)}</p>
              </div>
            </div>
            {earnings.debt_kobo > 0 && (
              <div className="mt-4 p-3 rounded-[10px] bg-danger-light/10 text-danger-light dark:bg-danger-dark/10 dark:text-danger-dark flex items-center justify-between">
                <span className="font-medium">Commission Debt: {formatKobo(earnings.debt_kobo)}</span>
                <span className="text-sm">Pay to go online</span>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Quick Actions */}
        <Card>
          <CardHeader title="Quick Actions" />
          <CardContent className="pt-0 space-y-2">
            <Link href="/driver/earnings" className="flex items-center space-x-3 p-3 rounded-[10px] hover:bg-raised-light dark:hover:bg-raised-dark transition">
              <div className="w-10 h-10 rounded-xl bg-accent-light/10 dark:bg-accent-dark/10 flex items-center justify-center">
                <Wallet size={20} weight="bold" className="text-accent-light dark:text-accent-dark" />
              </div>
              <div className="flex-1">
                <p className="font-medium text-text-light dark:text-text-dark">Earnings & Wallet</p>
                <p className="text-sm text-muted-light dark:text-muted-dark">View detailed breakdown</p>
              </div>
              <CaretDown size={20} weight="bold" className="text-muted-light dark:text-muted-dark" />
            </Link>
            <Link href="/driver/trips" className="flex items-center space-x-3 p-3 rounded-[10px] hover:bg-raised-light dark:hover:bg-raised-dark transition">
              <div className="w-10 h-10 rounded-xl bg-green-100 dark:bg-green-900/30 flex items-center justify-center">
                <CheckCircle size={20} weight="bold" className="text-green-600 dark:text-green-400" />
              </div>
              <div className="flex-1">
                <p className="font-medium text-text-light dark:text-text-dark">Trip History</p>
                <p className="text-sm text-muted-light dark:text-muted-dark">View completed trips</p>
              </div>
              <CaretDown size={20} weight="bold" className="text-muted-light dark:text-muted-dark" />
            </Link>
            <Link href="/driver/documents" className="flex items-center space-x-3 p-3 rounded-[10px] hover:bg-raised-light dark:hover:bg-raised-dark transition">
              <div className="w-10 h-10 rounded-xl bg-amber-100 dark:bg-amber-900/30 flex items-center justify-center">
                <CreditCard size={20} weight="bold" className="text-amber-600 dark:text-amber-400" />
              </div>
              <div className="flex-1">
                <p className="font-medium text-text-light dark:text-text-dark">Documents</p>
                <p className="text-sm text-muted-light dark:text-muted-dark">Manage your documents</p>
              </div>
              <CaretDown size={20} weight="bold" className="text-muted-light dark:text-muted-dark" />
            </Link>
            <Link href="/driver/settings" className="flex items-center space-x-3 p-3 rounded-[10px] hover:bg-raised-light dark:hover:bg-raised-dark transition">
              <div className="w-10 h-10 rounded-xl bg-muted-light/20 dark:bg-muted-dark/20 flex items-center justify-center">
                <Gear size={20} weight="bold" className="text-muted-light dark:text-muted-dark" />
              </div>
              <div className="flex-1">
                <p className="font-medium text-text-light dark:text-text-dark">Settings</p>
                <p className="text-sm text-muted-light dark:text-muted-dark">App preferences</p>
              </div>
              <CaretDown size={20} weight="bold" className="text-muted-light dark:text-muted-dark" />
            </Link>
          </CardContent>
        </Card>

        {/* Profile Info */}
        {profile && (
          <Card>
            <CardHeader title="Profile" subtitle={profile.status} />
            <CardContent className="pt-0 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-muted-light dark:text-muted-dark">Rating</span>
                <span className="font-semibold text-text-light dark:text-text-dark">{profile.rating} ⭐</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-light dark:text-muted-dark">Total Trips</span>
                <span className="font-semibold text-text-light dark:text-text-dark">{profile.total_trips}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-light dark:text-muted-dark">Acceptance Rate</span>
                <span className="font-semibold text-text-light dark:text-text-dark">{profile.acceptance_rate}%</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-light dark:text-muted-dark">Cancellation Rate</span>
                <span className="font-semibold text-text-light dark:text-text-dark">{profile.cancellation_rate}%</span>
              </div>
            </CardContent>
          </Card>
        )}
      </main>
    </div>
  );
}

import Link from "next/link";