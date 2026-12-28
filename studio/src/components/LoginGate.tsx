/**
 * @file Tela de autenticação do operador para o Studio Web (`studio/`).
 *
 * Envia o `INTERNAL-TOKEN` para `POST /studio/auth/login`, que emite um cookie
 * `HttpOnly; SameSite=Strict` sem armazenar nenhum segredo no navegador.
 */

import { useState } from "react";
import type { FormEvent } from "react";
import { Lock } from "lucide-react";

import { loginStudio, StudioApiError } from "../api/client";
import styles from "./LoginGate.module.css";

/** Props esperadas pelo componente `LoginGate`. */
export type LoginGateProps = {
  /** Callback acionado após o servidor validar o token e emitir o cookie. */
  onAuthenticated: () => void;
};

/** Formulário mínimo e seguro para iniciar sessão no Studio Web. */
export function LoginGate({ onAuthenticated }: LoginGateProps) {
  const [token, setToken] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!token.trim()) {
      setError("Paste your INTERNAL_TOKEN to sign in.");
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      await loginStudio(token.trim());
      setToken("");
      onAuthenticated();
    } catch (err) {
      if (err instanceof StudioApiError) {
        setError(err.status === 403 ? "Invalid token." : err.message);
      } else {
        setError("Could not reach the Control Plane API.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className={styles.wrapper}>
      <form className={styles.card} onSubmit={handleSubmit}>
        <div className={`brand ${styles.brandRow}`}>
          <Lock size={22} color="#38bdf8" />
          <div>
            <h1>ASE Studio</h1>
            <p className="brand-sub">Signed HttpOnly session (12h)</p>
          </div>
        </div>

        <label htmlFor="studio-token" className={styles.label}>
          INTERNAL_TOKEN
        </label>
        <input
          id="studio-token"
          type="password"
          className={styles.fieldInput}
          autoComplete="current-password"
          placeholder="Paste server INTERNAL_TOKEN"
          value={token}
          onChange={(e) => setToken(e.target.value)}
          disabled={submitting}
        />

        {error && <div className="alert-error">{error}</div>}

        <button
          type="submit"
          className={`btn btn-primary ${styles.submitBtn}`}
          disabled={submitting}
        >
          {submitting ? "Signing in..." : "Sign in securely"}
        </button>
      </form>
    </div>
  );
}
