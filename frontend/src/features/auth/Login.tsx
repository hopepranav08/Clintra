import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { Button, Field } from "../../components/pixel";
import { ApiError } from "../../lib/api";
import { useAuth } from "./AuthProvider";
import { AuthLayout } from "./AuthLayout";

export function safeNext(next: string | null): string {
  // Only same-site paths: never redirect to another origin.
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/app";
}

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(identifier.trim(), password);
      navigate(safeNext(params.get("next")), { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't reach Clintra. Try again.");
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title="Log in"
      mood={error ? "error" : "idle"}
      footer={
        <>
          New here? <Link to="/signup">Create an account</Link>
        </>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <Field
          label="Email or username"
          autoComplete="username"
          value={identifier}
          onChange={(e) => setIdentifier(e.target.value)}
          required
          autoFocus
        />
        <Field
          label="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        {error && (
          <p role="alert" className="px-panel tone-red flat m-0 p-3 text-sm">
            {error}
          </p>
        )}
        <Button type="submit" variant="sun" size="lg" className="w-full" busy={busy} icon="chevronRight">
          Log in
        </Button>
      </form>
    </AuthLayout>
  );
}
