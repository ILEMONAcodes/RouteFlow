"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  CalendarBlank,
  Check,
  Clock,
  House,
  MagnifyingGlass,
  Motorcycle,
  Package,
  Pause,
  Phone,
  Play,
  Plus,
  ShareNetwork,
  User,
  Users,
  Wallet,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { Logo } from "@/components/Logo";
import { AbujaMap } from "@/components/AbujaMap";
import { formatKobo } from "@/lib/money";
import { useLiveQuote } from "@/lib/api/useLiveQuote";
import {
  DASHBOARD_JOBS,
  DASHBOARD_RIDERS,
  ITEM_TYPES,
  LANDMARKS,
  STATUS_LABEL,
  VEHICLES,
  WALLET_LEDGER,
  type DashboardJob,
  type JobStatus,
  type VehicleType,
} from "@/lib/mock/dispatch";

type Filter = "all" | "attention" | "in-transit" | "delivered";
type View = "overview" | "riders" | "wallet";

const ATTENTION: JobStatus[] = ["needs-rider", "delayed", "failed"];
const IN_TRANSIT: JobStatus[] = ["assigned", "picked-up", "on-the-way", "delayed"];

function useCountUp(value: number) {
  const [shown, setShown] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    const startValue = from.current;
    const start = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / 700);
      setShown(Math.round(startValue + (value - startValue) * (1 - Math.pow(1 - t, 3))));
      if (t < 1) raf = requestAnimationFrame(tick);
      else from.current = value;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value]);
  return shown;
}

function Kpi({ label, value, note, alert = false }: { label: string; value: number; note: string; alert?: boolean }) {
  const shown = useCountUp(value);
  return (
    <div className={`rounded-3xl p-5 ${alert ? "bg-cream" : "bg-white shadow-card"}`}>
      <p className={`text-sm font-semibold ${alert ? "text-cream-text" : "text-muted-light"}`}>{label}</p>
      <p className="tnum mt-1.5 text-[30px] font-bold leading-none">{shown.toLocaleString()}</p>
      <p className="mt-2 text-xs text-muted-light">{note}</p>
    </div>
  );
}

function StatusPill({ status }: { status: JobStatus }) {
  const styles: Record<JobStatus, string> = {
    "needs-rider": "bg-cream text-cream-text",
    delayed: "bg-cream text-cream-text",
    failed: "bg-red-50 text-danger-light",
    assigned: "bg-teal-soft text-teal-deep",
    "picked-up": "bg-teal-mint text-teal-deep",
    "on-the-way": "bg-teal text-white",
    delivered: "bg-teal-input text-muted-light",
  };
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-bold ${styles[status]}`}>
      {ATTENTION.includes(status) ? (
        <WarningCircle size={14} weight="bold" aria-hidden />
      ) : status === "delivered" ? (
        <Check size={14} weight="bold" aria-hidden />
      ) : (
        <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
      )}
      {STATUS_LABEL[status]}
    </span>
  );
}

const NEXT_STATUS: Partial<Record<JobStatus, JobStatus>> = {
  assigned: "picked-up",
  "picked-up": "on-the-way",
  "on-the-way": "delivered",
};

export default function Dashboard() {
  const [view, setView] = useState<View>("overview");
  const [jobs, setJobs] = useState<DashboardJob[]>(DASHBOARD_JOBS);
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState("RF-1042");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [simulating, setSimulating] = useState(true);
  const [toast, setToast] = useState<string | null>(null);
  const [highlightId, setHighlightId] = useState<string | null>(null);

  const [form, setForm] = useState({
    pickup: "Wuse Market",
    dropoff: "Gwarimpa Estate gate",
    item: "Pharmacy items",
    receiver: "",
    phone: "",
    vehicle: "bike" as VehicleType,
    cod: "",
  });
  const [formErrors, setFormErrors] = useState<Record<string, string>>({});
  const liveQuote = useLiveQuote({
    pickup: form.pickup,
    dropoff: form.dropoff,
    vehicle: form.vehicle,
    speed: "standard",
    enabled: drawerOpen,
  });
  const formQuote = liveQuote.quote;

  const selected = jobs.find((j) => j.id === selectedId) ?? jobs[0];

  const visible = jobs.filter((job) => {
    if (filter === "attention" && !ATTENTION.includes(job.status)) return false;
    if (filter === "in-transit" && !IN_TRANSIT.includes(job.status)) return false;
    if (filter === "delivered" && job.status !== "delivered") return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return [job.id, job.pickup, job.dropoff, job.receiver, job.rider ?? ""]
      .join(" ")
      .toLowerCase()
      .includes(q);
  });

  const attentionCount = jobs.filter((j) => ATTENTION.includes(j.status)).length;
  const inTransitCount = jobs.filter((j) => IN_TRANSIT.includes(j.status)).length;
  const codKobo = jobs
    .filter((j) => j.status !== "delivered")
    .reduce((sum, j) => sum + j.codKobo, 0);

  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(null), 3600);
    return () => clearTimeout(id);
  }, [toast]);

  // Prototype live simulation: advance one in-transit job at a time.
  // Replaced by WebSocket job events when the API is wired.
  useEffect(() => {
    if (!simulating || view !== "overview") return;
    const id = setInterval(() => {
      setJobs((list) => {
        const candidate = list.find((j) => NEXT_STATUS[j.status]);
        if (!candidate) return list;
        const next = NEXT_STATUS[candidate.status]!;
        setHighlightId(candidate.id);
        setToast(`${candidate.id} is now ${STATUS_LABEL[next].toLowerCase()} · ${candidate.pickup} to ${candidate.dropoff}`);
        return list.map((j) =>
          j.id === candidate.id
            ? { ...j, status: next, eta: next === "delivered" ? "Delivered just now" : j.eta }
            : j
        );
      });
    }, 16000);
    return () => clearInterval(id);
  }, [simulating, view]);

  const createJob = () => {
    const errors: Record<string, string> = {};
    if (!form.pickup.trim()) errors.pickup = "Add the pickup place.";
    if (!form.dropoff.trim()) errors.dropoff = "Add where it is going.";
    if (form.receiver.trim().length < 2) errors.receiver = "Add the receiver name.";
    if (form.phone.replace(/\D/g, "").length < 10) errors.phone = "Add a valid receiver phone number.";
    if (liveQuote.isOutsideFct) errors.dropoff = "We only operate within Abuja (FCT).";
    setFormErrors(errors);
    if (Object.keys(errors).length > 0) return;

    const id = `RF-${1049 + jobs.filter((j) => Number(j.id.slice(3)) >= 1049).length}`;
    const job: DashboardJob = {
      id,
      pickup: form.pickup,
      dropoff: form.dropoff,
      item: form.item,
      receiver: form.receiver,
      status: "needs-rider",
      reason: "No rider yet · just created",
      priceKobo: formQuote.totalKobo,
      codKobo: Math.round((Number(form.cod.replace(/[^\d.]/g, "")) || 0) * 100),
      eta: "Waiting for rider",
      vehicle: form.vehicle,
    };
    setJobs((list) => [job, ...list]);
    setSelectedId(id);
    setFilter("all");
    setDrawerOpen(false);
    setHighlightId(id);
    setToast(`Delivery ${id} created. We are finding a rider near ${form.pickup}.`);
    setForm((f) => ({ ...f, receiver: "", phone: "", cod: "" }));
  };

  const nav: { id: View; label: string; icon: typeof House }[] = [
    { id: "overview", label: "Overview", icon: House },
    { id: "riders", label: "Riders", icon: Users },
    { id: "wallet", label: "Wallet & COD", icon: Wallet },
  ];

  return (
    <div className="min-h-dvh bg-teal-soft text-ink lg:flex">
      {/* Sidebar */}
      <aside className="hidden w-[260px] shrink-0 flex-col bg-teal-deep p-6 text-white lg:flex">
        <Logo size={40} tone="white" />
        <p className="mt-2 text-sm text-teal-mint">Dispatch dashboard · Abuja (FCT)</p>
        <nav aria-label="Dashboard" className="mt-9 space-y-1.5">
          {nav.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              aria-current={view === id ? "page" : undefined}
              onClick={() => setView(id)}
              className={`flex min-h-[52px] w-full items-center gap-3 rounded-2xl px-4 text-sm font-semibold transition active:scale-[0.98] ${
                view === id ? "bg-teal text-white" : "text-teal-mint hover:bg-white/10"
              }`}
            >
              <Icon size={22} weight={view === id ? "fill" : "regular"} aria-hidden />
              {label}
              {id === "overview" && attentionCount > 0 && (
                <span className="ml-auto rounded-full bg-cream px-2 py-0.5 text-xs font-bold text-cream-text">
                  {attentionCount}
                </span>
              )}
            </button>
          ))}
          <Link
            href="/"
            className="flex min-h-[52px] items-center gap-3 rounded-2xl px-4 text-sm font-semibold text-teal-mint transition hover:bg-white/10"
          >
            <Motorcycle size={22} aria-hidden /> Customer & rider app
          </Link>
        </nav>
        <div className="mt-auto rounded-3xl bg-white/10 p-4">
          <p className="text-sm font-bold">Adaeze Pharmacy</p>
          <p className="mt-1 text-xs leading-relaxed text-teal-mint">
            Wuse shop account · Online, accepting deliveries
          </p>
          <span className="mt-3 flex items-center gap-2 text-xs font-bold">
            <span aria-hidden className="h-2.5 w-2.5 rounded-full bg-emerald-300" /> Shop open
          </span>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        {/* Top bar */}
        <header className="sticky top-0 z-30 flex flex-wrap items-center gap-3 border-b border-teal-mint bg-white/95 px-5 py-4 backdrop-blur lg:px-8">
          <span className="lg:hidden">
            <Logo size={32} />
          </span>
          <div className="min-w-0">
            <h1 className="truncate text-lg font-bold leading-tight">
              {view === "overview" ? "Today in Abuja" : view === "riders" ? "Riders" : "Wallet & cash on delivery"}
            </h1>
            <p className="text-xs text-muted-light">Example data for the phase 1 prototype</p>
          </div>
          <label className="relative order-3 w-full sm:order-none sm:ml-auto sm:w-[300px]">
            <span className="sr-only">Search by delivery ID, place, receiver, or rider</span>
            <MagnifyingGlass size={20} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted-light" aria-hidden />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search ID, place, receiver, rider"
              className="input-field min-h-[48px] pl-11 text-sm"
            />
          </label>
          <button
            type="button"
            onClick={() => setSimulating((v) => !v)}
            aria-pressed={simulating}
            className="flex min-h-[48px] items-center gap-2 rounded-full bg-teal-input px-4 text-sm font-semibold transition hover:bg-teal-mint active:scale-95"
          >
            {simulating ? <Pause size={18} weight="bold" aria-hidden /> : <Play size={18} weight="bold" aria-hidden />}
            {simulating ? "Live updates on" : "Live updates off"}
          </button>
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="flex min-h-[48px] items-center gap-2 rounded-full bg-teal px-5 text-sm font-bold text-white transition hover:bg-teal-dark active:scale-95"
          >
            <Plus size={19} weight="bold" aria-hidden /> New delivery
          </button>
        </header>

        <main className="px-5 py-6 lg:px-8">
          {view === "overview" && (
            <>
              <section aria-label="Today summary" className="grid grid-cols-2 gap-3 xl:grid-cols-4">
                <Kpi label="Deliveries today" value={42} note="Across Wuse, Maitama, Jabi and Gwarimpa" />
                <Kpi label="In transit now" value={inTransitCount} note="Riders currently carrying parcels" />
                <Kpi label="Needs attention" value={attentionCount} note="No rider, delayed, or receiver unreachable" alert={attentionCount > 0} />
                <div className="rounded-3xl bg-white p-5 shadow-card">
                  <p className="text-sm font-semibold text-muted-light">Cash to remit</p>
                  <p className="tnum mt-1.5 text-[30px] font-bold leading-none">{formatKobo(codKobo)}</p>
                  <p className="mt-2 text-xs text-muted-light">Collected on delivery, paid out Friday</p>
                </div>
              </section>

              <section className="mt-5 grid gap-4 xl:grid-cols-[380px_minmax(0,1fr)_360px]">
                {/* Jobs queue */}
                <div className="rounded-3xl bg-white p-4 shadow-card">
                  <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter deliveries">
                    {(
                      [
                        ["all", "All"],
                        ["attention", `Needs attention (${attentionCount})`],
                        ["in-transit", "In transit"],
                        ["delivered", "Delivered"],
                      ] as [Filter, string][]
                    ).map(([value, label]) => (
                      <button
                        key={value}
                        type="button"
                        aria-pressed={filter === value}
                        onClick={() => setFilter(value)}
                        className={`min-h-[42px] rounded-full px-3.5 text-sm font-semibold transition active:scale-95 ${
                          filter === value ? "bg-teal text-white" : "bg-teal-input text-ink hover:bg-teal-mint"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>

                  {visible.length === 0 ? (
                    <div className="px-4 py-12 text-center">
                      <Package size={42} className="mx-auto text-teal" aria-hidden />
                      <p className="mt-3 font-bold">No deliveries match</p>
                      <p className="mt-1 text-sm leading-relaxed text-muted-light">
                        Try a different search, or create a new delivery.
                      </p>
                      <button
                        type="button"
                        className="btn-secondary mt-5"
                        onClick={() => {
                          setSearch("");
                          setFilter("all");
                        }}
                      >
                        Clear search and filters
                      </button>
                    </div>
                  ) : (
                    <ul className="mt-3 space-y-2.5">
                      {visible.map((job) => (
                        <li key={job.id}>
                          <button
                            type="button"
                            aria-pressed={selected?.id === job.id}
                            onClick={() => setSelectedId(job.id)}
                            className={`w-full rounded-3xl p-4 text-left transition duration-200 active:scale-[0.99] ${
                              selected?.id === job.id
                                ? "bg-teal-mint ring-2 ring-teal"
                                : highlightId === job.id
                                  ? "bg-cream"
                                  : "bg-teal-soft hover:bg-teal-mint/70"
                            }`}
                          >
                            <span className="flex items-center justify-between gap-2">
                              <span className="tnum text-sm font-bold">{job.id}</span>
                              <StatusPill status={job.status} />
                            </span>
                            <span className="mt-2 block font-bold leading-snug">
                              {job.pickup} to {job.dropoff}
                            </span>
                            <span className="mt-1 block text-sm text-muted-light">
                              {job.item} · {job.receiver}
                            </span>
                            {job.reason && (
                              <span className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-cream-text">
                                <WarningCircle size={17} weight="bold" aria-hidden /> {job.reason}
                              </span>
                            )}
                            <span className="mt-2.5 flex items-center justify-between text-sm">
                              <span className="flex items-center gap-1.5 text-muted-light">
                                <Clock size={16} aria-hidden /> {job.eta}
                              </span>
                              <span className="tnum font-bold">{formatKobo(job.priceKobo)}</span>
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                {/* Map */}
                <div className="relative min-h-[420px] overflow-hidden rounded-3xl bg-white shadow-card">
                  {selected && (
                    <AbujaMap
                      key={selected.id}
                      pickup={selected.pickup}
                      dropoff={selected.dropoff}
                      progress={
                        selected.status === "delivered"
                          ? 1
                          : selected.status === "on-the-way" || selected.status === "delayed"
                            ? 0.58
                            : selected.status === "picked-up"
                              ? 0.3
                              : selected.status === "assigned"
                                ? 0.06
                                : undefined
                      }
                      radar={selected.status === "needs-rider"}
                      className="absolute inset-0 h-full w-full animate-fade-up"
                      label={`Map showing delivery ${selected.id} from ${selected.pickup} to ${selected.dropoff}`}
                    />
                  )}
                  {selected && (
                    <div className="absolute bottom-4 left-4 right-4 flex flex-wrap items-center gap-3 rounded-3xl bg-white p-4 shadow-card sm:right-auto">
                      <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-teal text-white">
                        <Motorcycle size={24} aria-hidden />
                      </span>
                      <span>
                        <span className="block text-sm font-bold">
                          {selected.rider ?? "Finding a rider"} {selected.plate ? `· ${selected.plate}` : ""}
                        </span>
                        <span className="block text-xs text-muted-light">
                          {selected.id} · {selected.pickup} to {selected.dropoff} · {selected.eta}
                        </span>
                      </span>
                    </div>
                  )}
                </div>

                {/* Detail panel */}
                {selected && (
                  <article className="rounded-3xl bg-white p-5 shadow-card" aria-label={`Delivery ${selected.id} details`}>
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <h2 className="tnum text-lg font-bold">{selected.id}</h2>
                        <p className="text-sm text-muted-light">{selected.item} · {selected.vehicle}</p>
                      </div>
                      <StatusPill status={selected.status} />
                    </div>
                    {selected.reason && (
                      <p className="mt-4 flex gap-2 rounded-2xl bg-cream p-3.5 text-sm font-semibold text-cream-text">
                        <WarningCircle size={20} weight="bold" className="shrink-0" aria-hidden />
                        {selected.reason}
                      </p>
                    )}
                    <dl className="mt-5 space-y-3 text-sm">
                      {[
                        ["Pickup", selected.pickup],
                        ["Delivery to", selected.dropoff],
                        ["Receiver", selected.receiver],
                        ["Rider", selected.rider ? `${selected.rider} · ${selected.plate}` : "Not assigned yet"],
                        ["ETA", selected.eta],
                        ["Delivery fee", formatKobo(selected.priceKobo)],
                        ["Cash to collect", selected.codKobo > 0 ? formatKobo(selected.codKobo) : "None"],
                      ].map(([label, value]) => (
                        <div key={label} className="flex justify-between gap-4 border-b border-teal-input pb-2.5 last:border-0">
                          <dt className="shrink-0 font-semibold text-muted-light">{label}</dt>
                          <dd className="text-right font-bold">{value}</dd>
                        </div>
                      ))}
                    </dl>

                    <ol className="mt-5 space-y-3" aria-label="Delivery timeline">
                      {["Requested", "Rider assigned", "Picked up", "On the way", "Delivered"].map((label, i) => {
                        const stageIndex =
                          selected.status === "needs-rider" || selected.status === "failed"
                            ? 0
                            : selected.status === "assigned"
                              ? 1
                              : selected.status === "picked-up"
                                ? 2
                                : selected.status === "delivered"
                                  ? 4
                                  : 3;
                        const done = i <= stageIndex;
                        return (
                          <li key={label} className="flex items-center gap-3 text-sm">
                            <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${done ? "bg-teal text-white" : "bg-teal-input text-muted-light"}`}>
                              {done ? <Check size={13} weight="bold" aria-hidden /> : <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />}
                            </span>
                            <span className={done ? "font-bold" : "text-muted-light"}>{label}</span>
                          </li>
                        );
                      })}
                    </ol>

                    <div className="mt-6 grid grid-cols-2 gap-2.5">
                      {selected.status === "needs-rider" ? (
                        <button
                          type="button"
                          className="btn-primary col-span-2"
                          onClick={() => {
                            setJobs((list) =>
                              list.map((j) =>
                                j.id === selected.id
                                  ? { ...j, status: "assigned", rider: "Yusuf Danladi", plate: "RBC-309AA", reason: undefined, eta: "Pickup in 7-10 min" }
                                  : j
                              )
                            );
                            setToast(`Yusuf Danladi assigned to ${selected.id}.`);
                          }}
                        >
                          Assign nearest rider
                        </button>
                      ) : (
                        <>
                          <a href="tel:+2348035550142" className="btn-secondary">
                            <Phone size={19} weight="bold" aria-hidden /> Call rider
                          </a>
                          <button
                            type="button"
                            className="btn-secondary"
                            onClick={() => setToast(`Tracking link for ${selected.id} copied. Send it to ${selected.receiver}.`)}
                          >
                            <ShareNetwork size={19} weight="bold" aria-hidden /> Share tracking
                          </button>
                        </>
                      )}
                      {selected.status !== "delivered" && (
                        <button
                          type="button"
                          className="col-span-2 min-h-[48px] text-sm font-semibold text-danger-light underline underline-offset-4"
                          onClick={() => {
                            if (window.confirm(`Cancel delivery ${selected.id}? The receiver will be told.`)) {
                              setJobs((list) => list.filter((j) => j.id !== selected.id));
                              setToast(`Delivery ${selected.id} cancelled.`);
                            }
                          }}
                        >
                          Cancel this delivery
                        </button>
                      )}
                    </div>
                  </article>
                )}
              </section>
            </>
          )}

          {view === "riders" && (
            <section className="animate-fade-up rounded-3xl bg-white p-5 shadow-card">
              <h2 className="text-lg font-bold">Riders today</h2>
              <p className="mt-1 text-sm text-muted-light">Who is online, what they are carrying, and what they have earned.</p>
              <ul className="mt-5 divide-y divide-teal-input">
                {DASHBOARD_RIDERS.map((rider) => (
                  <li key={rider.plate} className="flex flex-wrap items-center gap-4 py-4">
                    <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-teal-mint text-sm font-bold text-teal-deep">
                      {rider.name.split(" ").map((n) => n[0]).join("")}
                    </span>
                    <span className="min-w-[180px] flex-1">
                      <span className="block font-bold">{rider.name}</span>
                      <span className="tnum block text-sm text-muted-light">{rider.plate} · ★ {rider.rating.toFixed(1)}</span>
                    </span>
                    <span className={`rounded-full px-3 py-1.5 text-xs font-bold ${rider.status === "Needs help" ? "bg-cream text-cream-text" : rider.status === "Offline" ? "bg-teal-input text-muted-light" : "bg-teal-soft text-teal-deep"}`}>
                      {rider.status}
                    </span>
                    <span className="text-sm text-muted-light">{rider.jobsToday} jobs</span>
                    <span className="tnum min-w-[90px] text-right font-bold">{formatKobo(rider.earningsKobo)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {view === "wallet" && (
            <section className="grid animate-fade-up gap-4 xl:grid-cols-[1fr_420px]">
              <div className="rounded-3xl bg-teal p-6 text-white">
                <p className="text-sm text-teal-mint">Cash on delivery to remit</p>
                <p className="tnum mt-2 text-[38px] font-bold leading-none">{formatKobo(codKobo + 3650000)}</p>
                <p className="mt-3 max-w-md text-sm leading-relaxed text-white/85">
                  Cash riders collected for your shop, minus delivery fees. Paid to your bank every Friday.
                  Real balances will come from the append-only payments ledger.
                </p>
              </div>
              <div className="rounded-3xl bg-white p-5 shadow-card">
                <h2 className="font-bold">Recent activity</h2>
                <ul className="mt-3 divide-y divide-teal-input">
                  {WALLET_LEDGER.map((row) => (
                    <li key={row.id} className="flex items-center justify-between gap-3 py-3.5">
                      <span>
                        <span className="block text-sm font-bold">{row.label}</span>
                        <span className="block text-xs text-muted-light">{row.id} · {row.when}</span>
                      </span>
                      <span className="tnum text-sm font-bold text-teal">{formatKobo(row.amountKobo)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </section>
          )}

          <nav aria-label="Dashboard mobile" className="mt-6 grid grid-cols-3 gap-2 lg:hidden">
            {nav.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                aria-current={view === id ? "page" : undefined}
                onClick={() => setView(id)}
                className={`flex min-h-[56px] flex-col items-center justify-center gap-1 rounded-2xl text-xs font-semibold ${view === id ? "bg-teal text-white" : "bg-white text-muted-light"}`}
              >
                <Icon size={22} aria-hidden /> {label}
              </button>
            ))}
          </nav>
          <p className="mt-6 flex items-center gap-2 text-xs text-muted-light">
            <CalendarBlank size={16} aria-hidden />
            Prototype: jobs and riders are example data; create-delivery pricing uses the live quote API when it is running. Live updates simulate WebSocket events.
            <User size={16} aria-hidden className="ml-2" /> Signed in as Adaeze Pharmacy.
          </p>
        </main>
      </div>

      {/* Create delivery drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Create a new delivery">
          <button
            type="button"
            aria-label="Close create delivery"
            className="absolute inset-0 bg-teal-deep/45"
            onClick={() => setDrawerOpen(false)}
          />
          <aside className="absolute bottom-0 right-0 top-0 flex w-full max-w-[460px] animate-sheet-up flex-col bg-white shadow-phone sm:animate-fade-up">
            <div className="flex items-center justify-between border-b border-teal-input px-6 py-5">
              <div>
                <h2 className="text-lg font-bold">New delivery</h2>
                <p className="text-sm text-muted-light">Price updates as you type. No hidden charges.</p>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setDrawerOpen(false)}
                className="flex h-12 w-12 items-center justify-center rounded-full bg-teal-input transition hover:bg-teal-mint active:scale-95"
              >
                <X size={22} weight="bold" aria-hidden />
              </button>
            </div>
            <form
              className="scrollbar-hide flex-1 overflow-y-auto px-6 py-5"
              onSubmit={(e) => {
                e.preventDefault();
                createJob();
              }}
            >
              <fieldset>
                <legend className="label">Pickup</legend>
                <input
                  value={form.pickup}
                  onChange={(e) => setForm({ ...form, pickup: e.target.value })}
                  className="input-field"
                  placeholder="Shop, street, or landmark"
                  aria-invalid={Boolean(formErrors.pickup)}
                />
                {formErrors.pickup && <p role="alert" className="field-error">{formErrors.pickup}</p>}
              </fieldset>
              <fieldset className="mt-5">
                <legend className="label">Delivery to</legend>
                <input
                  value={form.dropoff}
                  onChange={(e) => setForm({ ...form, dropoff: e.target.value })}
                  className="input-field"
                  placeholder="Area, estate, street, or landmark"
                  list="landmarks"
                  aria-invalid={Boolean(formErrors.dropoff)}
                />
                <datalist id="landmarks">
                  {LANDMARKS.map((place) => (
                    <option key={place} value={place} />
                  ))}
                </datalist>
                {formErrors.dropoff && <p role="alert" className="field-error">{formErrors.dropoff}</p>}
              </fieldset>
              <fieldset className="mt-5">
                <legend className="label">Package</legend>
                <select
                  value={form.item}
                  onChange={(e) => setForm({ ...form, item: e.target.value })}
                  className="input-field appearance-none"
                  aria-label="What are you sending"
                >
                  {ITEM_TYPES.map((type) => (
                    <option key={type} value={type}>{type}</option>
                  ))}
                </select>
                <div className="mt-3 grid grid-cols-3 gap-2" role="group" aria-label="Vehicle type">
                  {VEHICLES.map((v) => (
                    <button
                      key={v.id}
                      type="button"
                      aria-pressed={form.vehicle === v.id}
                      onClick={() => setForm({ ...form, vehicle: v.id })}
                      className={`min-h-[52px] rounded-2xl text-sm font-bold capitalize transition active:scale-95 ${
                        form.vehicle === v.id ? "bg-teal-mint text-teal-deep ring-2 ring-teal" : "bg-teal-input hover:bg-teal-soft"
                      }`}
                    >
                      {v.label}
                    </button>
                  ))}
                </div>
              </fieldset>
              <fieldset className="mt-5">
                <legend className="label">Receiver</legend>
                <input
                  value={form.receiver}
                  onChange={(e) => setForm({ ...form, receiver: e.target.value })}
                  className="input-field"
                  placeholder="Receiver full name"
                  aria-invalid={Boolean(formErrors.receiver)}
                />
                {formErrors.receiver && <p role="alert" className="field-error">{formErrors.receiver}</p>}
                <input
                  value={form.phone}
                  onChange={(e) => setForm({ ...form, phone: e.target.value })}
                  className="input-field mt-2.5"
                  placeholder="Receiver phone · 0803 555 0142"
                  inputMode="tel"
                  aria-invalid={Boolean(formErrors.phone)}
                />
                {formErrors.phone && <p role="alert" className="field-error">{formErrors.phone}</p>}
              </fieldset>
              <fieldset className="mt-5">
                <legend className="label">Payment</legend>
                <label className="block text-sm font-semibold" htmlFor="cod-amount">
                  Cash to collect from receiver <span className="font-normal text-muted-light">(optional, ₦)</span>
                </label>
                <input
                  id="cod-amount"
                  value={form.cod}
                  onChange={(e) => setForm({ ...form, cod: e.target.value })}
                  className="input-field tnum mt-1.5"
                  placeholder="Example: 15000"
                  inputMode="numeric"
                />
                <p className="helper">Leave empty if the receiver has already paid you.</p>
              </fieldset>

              <div className="mt-6 rounded-3xl bg-teal-soft p-5">
                <dl className="space-y-2 text-sm">
                  <div className="flex justify-between"><dt className="text-muted-light">Distance</dt><dd className="tnum font-semibold">{formQuote.distanceKm.toFixed(1)} km · about {formQuote.etaMins[0]}-{formQuote.etaMins[1]} mins</dd></div>
                  <div className="flex justify-between"><dt className="text-muted-light">Base + distance + service</dt><dd className="tnum font-semibold">{formatKobo(formQuote.baseKobo + formQuote.distanceKobo + formQuote.timeKobo + formQuote.minimumAdjustmentKobo + formQuote.serviceKobo + formQuote.roundingAdjustmentKobo)}</dd></div>
                  <div className="flex justify-between border-t border-teal-mint pt-2.5 text-base font-bold"><dt>Total delivery fee</dt><dd className="tnum">{formatKobo(formQuote.totalKobo)}</dd></div>
                </dl>
              </div>
              <button type="submit" className="btn-primary mt-5" disabled={liveQuote.isOutsideFct}>
                {liveQuote.isOutsideFct
                  ? "We only operate within Abuja (FCT)."
                  : `Create delivery · ${formatKobo(formQuote.totalKobo)}`}
              </button>
              <p className="helper mt-3 text-center" aria-live="polite">
                {liveQuote.isOutsideFct
                  ? "We only operate within Abuja (FCT)."
                  : liveQuote.isUpdating
                    ? "Updating price…"
                    : (liveQuote.note ??
                      (liveQuote.source === "live"
                        ? "Live price from the quote API. Rates are placeholder examples until real rates are set."
                        : "Example pricing."))}
              </p>
            </form>
          </aside>
        </div>
      )}

      {toast && (
        <div role="status" className="fixed bottom-6 left-1/2 z-[60] flex w-[calc(100%-40px)] max-w-[520px] -translate-x-1/2 animate-toast-in items-start gap-3 rounded-3xl bg-ink p-4 text-sm font-semibold text-white shadow-phone">
          <Check size={20} weight="bold" className="mt-0.5 shrink-0 text-teal-mint" aria-hidden />
          <span className="flex-1 leading-relaxed">{toast}</span>
          <button type="button" aria-label="Dismiss message" onClick={() => setToast(null)} className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full hover:bg-white/10">
            <X size={18} weight="bold" aria-hidden />
          </button>
        </div>
      )}
    </div>
  );
}
