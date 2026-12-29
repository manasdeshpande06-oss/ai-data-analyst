"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { getCurrentUser, loginDemoAccount, loginUser } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [checkingSession, setCheckingSession] = useState(true);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [demoSubmitting, setDemoSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getCurrentUser()
      .then((user) => {
        if (!active) return;
        if (user) {
          router.replace("/");
        } else {
          setCheckingSession(false);
        }
      })
      .catch(() => {
        if (active) setCheckingSession(false);
      });
    return () => {
      active = false;
    };
  }, [router]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    if (!email.trim() || !password) {
      setError("Please enter your email address and password.");
      return;
    }

    setSubmitting(true);
    try {
      await loginUser({
        email: email.trim(),
        password,
      });
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to sign in.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDemoLogin() {
    if (submitting || demoSubmitting) return;
    setError(null);
    setDemoSubmitting(true);
    try {
      await loginDemoAccount();
      router.replace("/");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to start interactive demo session."
      );
    } finally {
      setDemoSubmitting(false);
    }
  }

  if (checkingSession) {
    return (
      <div className="auth-loading-shell">
        Checking session...
      </div>
    );
  }

  return (
    <main className="auth-page">
      <section className="auth-card">
        <div className="auth-brand">
          <span className="auth-brand-mark">D</span>
          <div>
            <div style={{ fontWeight: 600, fontSize: "14px" }}>Datrix</div>
            <div style={{ fontSize: "12px", color: "var(--muted)" }}>
              AI-Powered Data Analytics Platform
            </div>
          </div>
        </div>

        <h1 className="auth-title">Sign in</h1>
        <p className="auth-subtitle">
          Access your private CSV datasets, interactive dashboards, and Datrix analytics.
        </p>

        <form className="auth-form" onSubmit={handleSubmit}>
          {error ? <div className="auth-error">{error}</div> : null}

          <div className="auth-field">
            <label className="auth-label" htmlFor="login-email">
              Email address
            </label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              required
              className="auth-input"
              placeholder="you@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>

          <div className="auth-field">
            <label className="auth-label" htmlFor="login-password">
              Password
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              className="auth-input"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          <button
            type="submit"
            className="auth-submit"
            disabled={submitting || demoSubmitting}
          >
            {submitting ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <div
          style={{
            marginTop: 14,
            paddingTop: 14,
            borderTop: "1px solid var(--border)",
            display: "flex",
            flexDirection: "column",
            gap: 8,
          }}
        >
          <button
            type="button"
            className="button"
            onClick={handleDemoLogin}
            disabled={submitting || demoSubmitting}
            style={{
              width: "100%",
              justifyContent: "center",
              minHeight: 42,
              fontWeight: 600,
              borderColor: "var(--forest)",
              color: "var(--forest)",
              background: "#f4f8f5",
            }}
          >
            {demoSubmitting ? "Opening Demo Workspace..." : "Try Interactive Demo"}
          </button>
          <div style={{ fontSize: 12, color: "var(--muted)", textAlign: "center" }}>
            One-click recruiter preview using the live E-Commerce dataset — no signup needed.
          </div>
        </div>

        <div className="auth-footer">
          Don&apos;t have an account?{" "}
          <Link href="/register" className="auth-link">
            Create an account
          </Link>
        </div>
      </section>
    </main>
  );
}
