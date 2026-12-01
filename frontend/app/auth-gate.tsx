"use client";

import { useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import type { Session } from "@supabase/supabase-js";
import { supabase } from "../lib/supabase";

const TOKEN_STORAGE_KEY = "toro-bravo-access-token";

export default function AuthGate({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [email, setEmail] = useState("");
  const [sending, setSending] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!supabase) {
      setReady(true);
      return;
    }

    let active = true;
    const syncSession = (next: Session | null) => {
      if (!active) return;
      setSession(next);
      if (next?.access_token) {
        window.localStorage.setItem(TOKEN_STORAGE_KEY, next.access_token);
      } else {
        window.localStorage.removeItem(TOKEN_STORAGE_KEY);
      }
    };

    void supabase.auth.getSession().then(({ data, error }) => {
      if (!active) return;
      if (error) setMessage("No se pudo recuperar la sesión. Inicia sesión de nuevo.");
      syncSession(data.session);
      setReady(true);
    });

    const { data } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      syncSession(nextSession);
      setReady(true);
    });

    return () => {
      active = false;
      data.subscription.unsubscribe();
    };
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!supabase) return;
    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail) {
      setMessage("Escribe el correo autorizado.");
      return;
    }

    setSending(true);
    setMessage("");
    const { error } = await supabase.auth.signInWithOtp({
      email: cleanEmail,
      options: {
        shouldCreateUser: false,
        emailRedirectTo: window.location.origin,
      },
    });
    setSending(false);
    setMessage(
      error
        ? "No se pudo enviar el enlace. Verifica que el usuario ya exista en Supabase Auth y que el correo esté permitido."
        : "Enlace enviado. Abre el correo autorizado en este mismo navegador para entrar a TORO BRAVO.",
    );
  }

  async function signOut() {
    if (supabase) await supabase.auth.signOut();
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    setSession(null);
  }

  if (!ready) {
    return (
      <main className="auth-shell">
        <section className="auth-card">
          <div className="auth-brand">TORO <b>BRAVO</b></div>
          <p>Comprobando sesión privada…</p>
        </section>
      </main>
    );
  }

  if (!supabase) {
    return (
      <main className="auth-shell">
        <section className="auth-card">
          <div className="auth-brand">TORO <b>BRAVO</b></div>
          <h1>Configuración pendiente</h1>
          <p>Faltan NEXT_PUBLIC_SUPABASE_URL y NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY en el servicio Static Site de Render.</p>
        </section>
      </main>
    );
  }

  if (!session) {
    return (
      <main className="auth-shell">
        <section className="auth-card">
          <div className="auth-brand">TORO <b>BRAVO</b></div>
          <div className="auth-eyebrow">INVESTMENT INTELLIGENCE · PRIVATE ACCESS</div>
          <h1>Acceso privado</h1>
          <p>Inicia sesión con el único correo autorizado. No se permiten registros desde esta aplicación.</p>
          <form onSubmit={signIn} className="auth-form">
            <label htmlFor="private-email">Correo autorizado</label>
            <input
              id="private-email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="tu-correo@ejemplo.com"
            />
            <button type="submit" disabled={sending}>
              {sending ? "Enviando enlace…" : "Enviar enlace de acceso"}
            </button>
          </form>
          {message && <p className="auth-message" role="status">{message}</p>}
          <small>Autenticación gestionada por Supabase Auth. El portafolio no está disponible sin sesión válida.</small>
        </section>
      </main>
    );
  }

  return (
    <>
      <div className="auth-toolbar">
        <span><b>SESIÓN PRIVADA</b> · {session.user.email}</span>
        <button type="button" onClick={signOut}>Cerrar sesión</button>
      </div>
      {children}
    </>
  );
}
