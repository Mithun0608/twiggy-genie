"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { api, saveToken, type Diet } from "./lib/api";

export function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState<Diet>("veg");
  const [allergens, setAllergens] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = mode === "login"
        ? await api<{ access_token: string }>("/api/auth/login", null, { method: "POST", body: JSON.stringify({ email, password }) })
        : await api<{ access_token: string }>("/api/auth/signup", null, { method: "POST", body: JSON.stringify({
            email,
            password,
            profile: { diet, city, allergens: allergens.split(",").map((item) => item.trim()).filter(Boolean), default_food_budget: 500 },
          }) });
      saveToken(result.access_token);
      router.replace("/");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "We couldn't complete that request.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-page">
      <Link className="brand auth-brand" href="/"><span className="brand-mark">t</span><span>Twiggy<span className="brand-light">Genie</span></span></Link>
      <section className="auth-card">
        <div className="auth-art">
          <div className="auth-art-copy"><span className="eyebrow">GOOD FOOD, EASY DAYS</span><h1>Your cravings,<br />handled thoughtfully.</h1><p>Real menus, clear totals, and your call before every order.</p></div>
          <div className="auth-food-shot" aria-hidden="true">🥗</div>
        </div>
        <div className="auth-form-wrap">
          <div className="mobile-brand"><span className="brand-mark">t</span></div>
          <span className="eyebrow">WELCOME TO THE TABLE</span>
          <h2>{mode === "login" ? "Welcome back" : "Create your account"}</h2>
          <p className="muted">{mode === "login" ? "Sign in to pick up where you left off." : "A few details help Genie find the right food."}</p>
          <form onSubmit={submit} className="auth-form">
            <label>Email address<input autoComplete="email" type="email" required value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@example.com" /></label>
            <label>Password<input autoComplete={mode === "login" ? "current-password" : "new-password"} type="password" minLength={mode === "signup" ? 8 : 1} required value={password} onChange={(event) => setPassword(event.target.value)} placeholder="At least 8 characters" /></label>
            {mode === "signup" && <>
              <label>Your city<input required value={city} onChange={(event) => setCity(event.target.value)} /></label>
              <label>Food preference<select value={diet} onChange={(event) => setDiet(event.target.value as Diet)}><option value="veg">Vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option><option value="nonveg">Non vegetarian</option></select></label>
              <label>Allergies or ingredients to avoid<input value={allergens} onChange={(event) => setAllergens(event.target.value)} placeholder="Peanuts, shellfish…" /><small>Separate multiple items with commas.</small></label>
            </>}
            {error && <div role="alert" className="inline-error">{error}</div>}
            <button className="button button-primary auth-submit" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}<span>↗</span></button>
          </form>
          <p className="auth-switch">{mode === "login" ? "New to Twiggy Genie?" : "Already have an account?"} <Link href={mode === "login" ? "/signup" : "/login"}>{mode === "login" ? "Create an account" : "Sign in"}</Link></p>
          <p className="auth-safe">🔒 Your dietary needs stay tied to your account.</p>
        </div>
      </section>
    </main>
  );
}
