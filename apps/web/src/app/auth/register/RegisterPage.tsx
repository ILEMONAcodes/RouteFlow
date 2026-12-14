"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button, Input } from "@/components/ui";
import { Phone, Envelope, User, Lock, Eye, EyeSlash } from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { useAuthStore } from "@/lib/store";
import { config } from "@/lib/config";

const registerSchema = z.object({
  phone: z.string().min(11, "Enter a valid Nigerian phone number"),
  full_name: z.string().min(2, "Full name is required"),
  email: z.string().email("Enter a valid email").optional().or(z.literal("")),
  password: z.string().min(6, "Password must be at least 6 characters"),
  confirmPassword: z.string(),
  role: z.enum(["rider", "driver"]),
}).refine((data) => data.password === data.confirmPassword, {
  message: "Passwords don't match",
  path: ["confirmPassword"],
});

type RegisterForm = z.infer<typeof registerSchema>;

export function RegisterPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const redirect = searchParams.get("redirect") || "/";
  const roleParam = searchParams.get("role") as "rider" | "driver" | null;
  const { setAuth } = useAuthStore();
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [otpSent, setOtpSent] = useState(false);

  const { register, handleSubmit, watch, formState: { errors }, setValue } = useForm<RegisterForm>({
    resolver: zodResolver(registerSchema),
    defaultValues: {
      role: roleParam || "rider",
    },
  });

  const selectedRole = watch("role");

  const onSubmit = async (data: RegisterForm) => {
    setLoading(true);
    setError("");

    try {
      if (!otpSent) {
        await api.post("/auth/otp/request", {
          phone: data.phone.startsWith("+") ? data.phone : `+234${data.phone.replace(/^0/, "")}`,
          role: data.role,
        });
        setOtpSent(true);
        setError("OTP sent! Enter the code as password.");
        setLoading(false);
        return;
      }

      const response = await api.post<{ access_token: string; user_id: string; role: string; is_new_user: boolean }>("/auth/otp/verify", {
        phone: data.phone.startsWith("+") ? data.phone : `+234${data.phone.replace(/^0/, "")}`,
        code: data.password,
        role: data.role,
      });

      api.setAccessToken(response.access_token);
      setAuth(response.user_id, response.role as "rider" | "driver" | "admin");

      if (response.is_new_user) {
        router.push("/onboarding");
      } else {
        router.push(redirect);
      }
    } catch (err: any) {
      setError(err.response?.data?.message || "Registration failed. Please try again.");
      if (err.response?.status === 400 && err.response?.data?.message?.includes("OTP")) {
        setOtpSent(false);
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface-light dark:bg-surface-dark flex items-center justify-center px-4 py-12">
      <div className="w-full max-w-md">
        <div className="text-center mb-8">
          <Link href="/" className="inline-block mb-6">
            <span className="text-3xl font-black tracking-tight text-accent-light dark:text-accent-dark">{config.appName}</span>
          </Link>
          <h1 className="text-2xl font-bold text-text-light dark:text-text-dark mb-2">Create account</h1>
          <p className="text-muted-light dark:text-muted-dark">Join as a {selectedRole === "driver" ? "driver" : "rider"}</p>
        </div>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div className="flex space-x-2 mb-4" role="radiogroup" aria-label="Select account type">
            {["rider", "driver"].map((role) => (
              <button
                key={role}
                type="button"
                onClick={() => setValue("role", role as "rider" | "driver")}
                className={`flex-1 px-4 py-2 rounded-[10px] text-sm font-medium transition ${
                  errors.role?.message ? "border-2 border-danger-light" : ""
                }`}
              >
                {role.charAt(0).toUpperCase() + role.slice(1)}
              </button>
            ))}
          </div>

          <Input
            {...register("full_name")}
            label="Full Name"
            placeholder="John Doe"
            leftIcon={<User size={20} weight="bold" />}
            error={errors.full_name?.message}
            autoComplete="name"
          />

          <Input
            {...register("phone")}
            label="Phone Number"
            placeholder="08012345678"
            type="tel"
            leftIcon={<Phone size={20} weight="bold" />}
            error={errors.phone?.message}
            autoComplete="tel"
            disabled={otpSent}
          />

          <Input
            {...register("email")}
            label="Email (optional)"
            placeholder="john@example.com"
            type="email"
            leftIcon={<Envelope size={20} weight="bold" />}
            error={errors.email?.message}
            autoComplete="email"
          />

          <Input
            {...register("password")}
            label={otpSent ? "Enter OTP" : "Password"}
            placeholder={otpSent ? "6-digit code" : "At least 6 characters"}
            type={showPassword ? "text" : otpSent ? "text" : "password"}
            leftIcon={<Lock size={20} weight="bold" />}
            rightIcon={
              !otpSent && (
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="text-muted-light dark:text-muted-dark"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeSlash size={20} weight="bold" /> : <Eye size={20} weight="bold" />}
                </button>
              )
            }
            error={errors.password?.message}
            autoComplete={otpSent ? "one-time-code" : "new-password"}
            inputMode={otpSent ? "numeric" : "text"}
          />

          <Input
            {...register("confirmPassword")}
            label="Confirm Password"
            placeholder={otpSent ? "Re-enter OTP" : "Confirm password"}
            type={showPassword ? "text" : "password"}
            leftIcon={<Lock size={20} weight="bold" />}
            rightIcon={
              !otpSent && (
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="text-muted-light dark:text-muted-dark"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeSlash size={20} weight="bold" /> : <Eye size={20} weight="bold" />}
                </button>
              )
            }
            error={errors.confirmPassword?.message}
            autoComplete={otpSent ? "one-time-code" : "new-password"}
            inputMode={otpSent ? "numeric" : "text"}
          />

          {error && (
            <div className="p-3 rounded-[10px] bg-danger-light/10 text-danger-light dark:bg-danger-dark/10 dark:text-danger-dark text-sm" role="alert">
              {error}
            </div>
          )}

          <Button type="submit" className="w-full" size="lg" loading={loading}>
            {otpSent ? "Verify & Create Account" : "Send OTP & Continue"}
          </Button>
        </form>

        <p className="mt-6 text-center text-sm text-muted-light dark:text-muted-dark">
          Already have an account?{" "}
          <Link href={`/auth/login?redirect=${encodeURIComponent(redirect)}`} className="text-accent-light dark:text-accent-dark font-medium hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}