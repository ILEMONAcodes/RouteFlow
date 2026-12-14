"use client";

import { useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { Button } from "@/components/ui";
import { Phone, MapPin, Shield, CreditCard, Car, Clock, List, X } from "@phosphor-icons/react";

export default function LandingPage() {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const features = [
    { icon: MapPin, title: "FCT Coverage", description: "Operating across all of Abuja (FCT) - Wuse, Maitama, Garki, Asokoro, and beyond." },
    { icon: Clock, title: "Quick Pickups", description: "Drivers arrive in minutes. Real-time tracking from request to drop-off." },
    { icon: Shield, title: "Safety First", description: "Trip PIN verification, SOS alerts, share trip with contacts, driver ratings." },
    { icon: CreditCard, title: "Flexible Payment", description: "Pay with cash or card (Paystack). Transparent upfront pricing, no surprises." },
    { icon: Car, title: "Ride Categories", description: "Economy, Comfort, and Premium options. Choose what fits your budget." },
    { icon: Phone, title: "Offer Your Fare", description: "Name your price. Drivers accept or counter. You pick the best offer." },
  ];

  return (
    <div className="min-h-screen bg-surface-light text-text-light dark:bg-surface-dark dark:text-text-dark flex flex-col">
      {/* Header */}
      <header className="sticky top-0 z-50 backdrop-blur-md bg-surface-light/90 dark:bg-surface-dark/90 border-b border-muted-light/20 dark:border-muted-dark/20 px-6 sm:px-8 py-4 flex items-center justify-between max-w-7xl mx-auto w-full">
        <div className="flex items-center space-x-2">
          <span className="text-xl font-black tracking-tight text-accent-light dark:text-accent-dark">{config.appName}</span>
        </div>

        <nav className="hidden md:flex items-center space-x-8">
          <Link href="/auth/login?redirect=/rider" className="text-sm font-medium text-muted-light hover:text-text-light dark:text-muted-dark dark:hover:text-text-dark transition">
            Rider Login
          </Link>
          <Link href="/auth/login?redirect=/driver" className="text-sm font-medium text-muted-light hover:text-text-light dark:text-muted-dark dark:hover:text-text-dark transition">
            Driver Login
          </Link>
          <Link href="/auth/login?redirect=/admin" className="text-sm font-medium text-muted-light hover:text-text-light dark:text-muted-dark dark:hover:text-text-dark transition">
            Admin
          </Link>
        </nav>

        <div className="hidden sm:flex items-center space-x-4">
          <Link href="/auth/login?redirect=/rider">
            <Button variant="ghost" size="md">Sign In</Button>
          </Link>
          <Link href="/auth/register?role=rider">
            <Button size="md">Get Started</Button>
          </Link>
        </div>

        <div className="md:hidden flex items-center">
          <button
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            className="text-text-light dark:text-text-dark p-2 rounded-lg hover:bg-raised-light dark:hover:bg-raised-dark transition"
            aria-label="Toggle Menu"
          >
            {mobileMenuOpen ? <X size={24} weight="bold" /> : <List size={24} weight="bold" />}
          </button>
        </div>
      </header>

      {mobileMenuOpen && (
        <div className="md:hidden fixed top-[72px] left-0 w-full bg-surface-light dark:bg-surface-dark border-b border-muted-light/20 dark:border-muted-dark/20 shadow-xl px-6 py-6 flex flex-col space-y-4 z-40 animate-in fade-in slide-in-from-top-2 duration-200">
          <Link href="/auth/login?redirect=/rider" className="text-center text-base font-medium text-text-light dark:text-text-dark py-2">Rider Login</Link>
          <Link href="/auth/login?redirect=/driver" className="text-center text-base font-medium text-text-light dark:text-text-dark py-2">Driver Login</Link>
          <Link href="/auth/login?redirect=/admin" className="text-center text-base font-medium text-text-light dark:text-text-dark py-2">Admin</Link>
          <Link href="/auth/login?redirect=/rider" className="text-center text-base font-medium text-muted-light dark:text-muted-dark py-2">Sign In</Link>
          <Link href="/auth/register?role=rider" className="w-full">
            <Button className="w-full">Get Started</Button>
          </Link>
        </div>
      )}

      {/* Hero Section */}
      <main className="flex-1 flex flex-col">
        <section className="max-w-7xl mx-auto px-6 sm:px-8 py-16 sm:py-24 text-center">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-accent-light/10 text-accent-light dark:bg-accent-dark/10 dark:text-accent-dark mb-6">
            Now serving Abuja (FCT)
          </span>
          <h1 className="text-4xl sm:text-6xl lg:text-7xl font-black tracking-tight leading-tight mb-6">
            Smart ride-hailing <br /> engineered for Abuja.
          </h1>
          <p className="text-lg sm:text-xl text-muted-light dark:text-muted-dark max-w-3xl mx-auto mb-10 leading-relaxed">
            Fast, reliable trips across the Federal Capital Territory. Transparent pricing, safety features built-in, and drivers who know the city.
          </p>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
            <Link href="/auth/register?role=rider">
              <Button size="lg" className="w-full sm:w-auto px-8">
                Request a Ride
              </Button>
            </Link>
            <Link href="/auth/register?role=driver">
              <Button variant="secondary" size="lg" className="w-full sm:w-auto px-8">
                Drive with Us
              </Button>
            </Link>
          </div>
        </section>

        {/* Hero Image Section */}
        <section className="max-w-7xl mx-auto px-6 sm:px-8 pb-16">
          <div className="relative rounded-3xl overflow-hidden aspect-[21/9] w-full bg-slate-100 dark:bg-slate-900 shadow-xl border border-slate-200/60 dark:border-slate-700/60">
            <Image
              src="/images/hero-city.svg"
              alt="Abuja Urban Map View - RouteFlow"
              fill
              className="object-cover"
              priority
              sizes="(max-width: 768px) 100vw, (max-width: 1200px) 90vw, 80vw"
            />
          </div>
        </section>

        {/* Features */}
        <section className="max-w-7xl mx-auto px-6 sm:px-8 py-16 sm:py-24">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6 lg:gap-8">
            {features.map((feature, index) => (
              <article key={index} className="card p-6 hover:shadow-lg transition-shadow">
                <div className="w-12 h-12 rounded-xl bg-accent-light/10 dark:bg-accent-dark/10 flex items-center justify-center mb-4">
                  <feature.icon size={24} weight="bold" className="text-accent-light dark:text-accent-dark" />
                </div>
                <h3 className="text-lg font-semibold text-text-light dark:text-text-dark mb-2">{feature.title}</h3>
                <p className="text-muted-light dark:text-muted-dark leading-relaxed">{feature.description}</p>
              </article>
            ))}
          </div>
        </section>

        {/* Booking & Ride Service Section */}
        <section className="max-w-7xl mx-auto px-6 sm:px-8 py-16 sm:py-24 w-full grid grid-cols-1 lg:grid-cols-2 gap-12 lg:gap-16 items-center">
          <div className="space-y-6">
            <h2 className="text-3xl sm:text-5xl font-black tracking-tight text-text-light dark:text-text-dark leading-tight">
              Book rides across Abuja instantly
            </h2>
            <p className="text-muted-light dark:text-muted-dark text-base sm:text-lg leading-relaxed max-w-xl">
              From Banex to Berger, Area 1 to Maitama. Set pickup and destination, see upfront pricing, and ride with verified drivers.
            </p>
            <div className="space-y-4 pt-4 max-w-md">
              <div className="bg-accent-light/10 dark:bg-accent-dark/10 px-4 py-2 rounded-xl text-xs font-bold text-accent-light dark:text-accent-dark w-fit">
                Available now
              </div>
              <div className="space-y-3">
                <div className="relative flex items-center bg-raised-light dark:bg-raised-dark rounded-2xl px-4 py-3.5 border border-muted-light/20 dark:border-muted-dark/20">
                  <span className="w-2.5 h-2.5 rounded-full bg-text-light dark:bg-text-dark mr-3 shrink-0"></span>
                  <input
                    type="text"
                    placeholder="Enter pickup (e.g., Wuse 2)"
                    className="bg-transparent text-sm w-full outline-none text-text-light dark:text-text-dark font-medium placeholder-slate-400"
                    readOnly
                  />
                </div>
                <div className="relative flex items-center bg-raised-light dark:bg-raised-dark rounded-2xl px-4 py-3.5 border border-muted-light/20 dark:border-muted-dark/20">
                  <span className="w-2.5 h-2.5 bg-accent-light mr-3 shrink-0"></span>
                  <input
                    type="text"
                    placeholder="Enter dropoff (e.g., Maitama)"
                    className="bg-transparent text-sm w-full outline-none text-text-light dark:text-text-dark font-medium placeholder-slate-400"
                    readOnly
                  />
                </div>
              </div>
              <div className="pt-2">
                <Link href="/auth/register?role=rider">
                  <Button className="w-full sm:w-auto" size="lg">
                    Get the App
                  </Button>
                </Link>
              </div>
            </div>
          </div>
          <div className="relative rounded-3xl overflow-hidden aspect-[4/3] bg-slate-100 dark:bg-slate-900 border border-slate-200/80 dark:border-slate-700/80 flex items-center justify-center">
            <Image
              src="/images/ride-service.svg"
              alt="RouteFlow Ride Service - Abuja"
              fill
              className="object-cover"
              sizes="(max-width: 1024px) 100vw, 50vw"
            />
          </div>
        </section>

        {/* How it works */}
        <section className="max-w-7xl mx-auto px-6 sm:px-8 py-16 sm:py-24 bg-raised-light dark:bg-raised-dark">
          <div className="text-center mb-12">
            <h2 className="text-3xl sm:text-4xl font-black tracking-tight text-text-light dark:text-text-dark mb-4">
              How it works
            </h2>
            <p className="text-muted-light dark:text-muted-dark max-w-2xl mx-auto">
              Three simple steps from request to destination
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
            {[
              { step: "01", title: "Enter destination", description: "Open the app, set your pickup and drop-off. See the fare upfront." },
              { step: "02", title: "Match with a driver", description: "Nearby drivers get your request. Track their arrival in real time." },
              { step: "03", title: "Ride & arrive", description: "Verify with trip PIN, share your trip, rate your experience." },
            ].map((item, index) => (
              <div key={index} className="text-center relative">
                <div className="w-16 h-16 rounded-full bg-accent-light text-white flex items-center justify-center mx-auto mb-4 font-black text-2xl">
                  {item.step}
                </div>
                <h3 className="text-lg font-semibold text-text-light dark:text-text-dark mb-2">{item.title}</h3>
                <p className="text-muted-light dark:text-muted-dark">{item.description}</p>
              </div>
            ))}
          </div>
        </section>

        {/* CTA */}
        <section className="max-w-7xl mx-auto px-6 sm:px-8 py-16 sm:py-24 text-center">
          <h2 className="text-3xl sm:text-4xl font-black tracking-tight text-text-light dark:text-text-dark mb-4">
            Ready to ride?
          </h2>
          <p className="text-muted-light dark:text-muted-dark max-w-2xl mx-auto mb-8">
            Download the app or book from your browser. Your first ride is just a tap away.
          </p>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
            <Link href="/auth/register?role=rider">
              <Button size="lg" className="w-full sm:w-auto px-8">
                Create Rider Account
              </Button>
            </Link>
            <Link href="/auth/register?role=driver">
              <Button variant="secondary" size="lg" className="w-full sm:w-auto px-8">
                Register as Driver
              </Button>
            </Link>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="bg-surface-light dark:bg-surface-dark border-t border-muted-light/20 dark:border-muted-dark/20 py-12 px-6 sm:px-8">
        <div className="max-w-7xl mx-auto flex flex-col md:flex-row justify-between items-center text-sm text-muted-light dark:text-muted-dark space-y-4 md:space-y-0">
          <p>© 2026 RouteFlow Abuja Technologies. All rights reserved.</p>
          <div className="flex space-x-6 sm:space-x-8 font-medium">
            <Link href="/privacy" className="hover:text-text-light dark:hover:text-text-dark transition">Privacy Policy</Link>
            <Link href="/terms" className="hover:text-text-light dark:hover:text-text-dark transition">Terms of Service</Link>
            <Link href="/driver-terms" className="hover:text-text-light dark:hover:text-text-dark transition">Driver Terms</Link>
            <Link href="/contact" className="hover:text-text-light dark:hover:text-text-dark transition">Contact</Link>
          </div>
        </div>
      </footer>
    </div>
  );
}

import { config } from "@/lib/config";