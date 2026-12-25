import type { Metadata } from "next";
import Dashboard from "@/features/dispatch/Dashboard";

export const metadata: Metadata = {
  title: "RouteFlow Dashboard — Dispatch operations in Abuja",
  description: "Live dispatch jobs, riders, and cash on delivery for Abuja shops.",
};

export default function DashboardPage() {
  return <Dashboard />;
}
