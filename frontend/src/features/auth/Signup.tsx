import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { Button, Field } from "../../components/pixel";
import { ApiError } from "../../lib/api";
import { useAuth } from "./AuthProvider";
import { AuthLayout } from "./AuthLayout";

type Errors = Partial<Record<"email" | "username" | "password" | "form", string>>;

function validate(email: string, username: string, password: string): Errors {
  const errs: Errors = {};
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) errs.email = "Enter a valid email.";
  if (!/^[A-Za-z0-9_]{3,30}$/.test(username))
    errs.username = "3–30 letters, numbers or underscores.";
  if (password.length < 10) errs.password = "Use at least 10 characters.";
  else if (password.length > 128) errs.password = "Use at most 128 characters.";
  return errs;
}

export default function Signup() {
  const { signup } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<Errors>({});
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const errs = validate(email.trim(), username.trim(), password);
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    try {
      await signup({
        email: email.trim(),
        username: username.trim(),
        password,
        full_name: fullName.trim() || undefined,
      });
      navigate("/app", { replace: true });
    } catch (err) {
      setBusy(false);
      if (err instanceof ApiError) {
        if (err.code === "email_taken") setErrors({ email: err.message });
        else if (err.code === "username_taken") setErrors({ username: err.message });
        else setErrors({ form: err.message });
      } else setErrors({ form: "Couldn't reach Clintra. Try again." });
    }
  }

  return (
    <AuthLayout
      title="Sign up"
      mood={Object.keys(errors).length ? "error" : "found"}
      footer={
        <>
          Already have an account? <Link to="/login">Log in</Link>
        </>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <Field label="Email" type="email" autoComplete="email" value={email}
          onChange={(e) => setEmail(e.target.value)} error={errors.email} autoFocus />
        <Field label="Username" autoComplete="username" value={username}
          onChange={(e) => setUsername(e.target.value)} error={errors.username} />
        <Field label="Name (optional)" autoComplete="name" value={fullName}
          onChange={(e) => setFullName(e.target.value)} maxLength={100} />
        <Field label="Password" type="password" autoComplete="new-password" value={password}
          onChange={(e) => setPassword(e.target.value)} error={errors.password}
          hint="At least 10 characters. A short phrase works well." />
        {errors.form && (
          <p role="alert" className="px-panel tone-red flat m-0 p-3 text-sm">
            {errors.form}
          </p>
        )}
        <Button type="submit" variant="sun" size="lg" className="w-full" busy={busy} icon="spark">
          Create account
        </Button>
        <p className="muted m-0 text-xs">
          Clintra summarises published research. It is not medical advice.
        </p>
      </form>
    </AuthLayout>
  );
}
