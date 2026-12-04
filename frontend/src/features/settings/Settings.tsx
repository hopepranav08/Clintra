import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { useUsage } from "../../components/AppShell";
import { useTheme } from "../../components/ThemeToggle";
import { Badge, Button, Field, Modal, Panel, Tabs, useToast } from "../../components/pixel";
import { api, ApiError } from "../../lib/api";
import { useAuth } from "../auth/AuthProvider";

function UsagePanel() {
  const { data } = useUsage();
  if (!data) return <div className="skeleton h-24" />;
  const limit = data.limit;
  return (
    <Panel title="Today's coins" icon="bolt" bodyClassName="space-y-3 p-5">
      {limit === null ? (
        <p className="m-0">Admins have no personal limit.</p>
      ) : (
        <>
          <div className="flex flex-wrap gap-1" aria-label={`${data.used} of ${limit} used`}>
            {Array.from({ length: limit }, (_, i) => (
              <span
                key={i}
                className="h-5 w-5 border-[3px] border-line"
                style={{ background: i < limit - data.used ? "var(--sun)" : "transparent" }}
              />
            ))}
          </div>
          <p className="m-0 text-sm">
            {limit - data.used} of {limit} AI requests left. Each question, file summary or image
            description uses one coin.
          </p>
        </>
      )}
      <p className="muted m-0 text-sm">
        Resets at {new Date(data.resets_at).toLocaleString([], { hour: "2-digit", minute: "2-digit", weekday: "short" })}.
        Shared capacity left today: {data.global_remaining_pct}%.
      </p>
    </Panel>
  );
}

function PasswordPanel() {
  const { toast } = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (next.length < 10) return setError("Use at least 10 characters.");
    setBusy(true);
    setError(null);
    try {
      await api("/api/auth/change-password", {
        method: "POST",
        json: { current_password: current, new_password: next },
      });
      setCurrent("");
      setNext("");
      toast("Password changed. Other devices were signed out.", "success");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't change the password.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Change password" icon="lock" bodyClassName="p-5">
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <Field label="Current password" type="password" autoComplete="current-password"
          value={current} onChange={(e) => setCurrent(e.target.value)} />
        <Field label="New password" type="password" autoComplete="new-password" value={next}
          onChange={(e) => setNext(e.target.value)} error={error ?? undefined} />
        <Button type="submit" busy={busy} icon="check" disabled={!current || !next}>
          Update password
        </Button>
      </form>
    </Panel>
  );
}

function DangerPanel() {
  const { setUser } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onDelete() {
    setBusy(true);
    setError(null);
    try {
      await api("/api/auth/me", { method: "DELETE", json: { password } });
      setUser(null);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't delete the account.");
      setBusy(false);
    }
  }

  return (
    <Panel title="Danger zone" icon="alert" tone="red" bodyClassName="space-y-3 p-5">
      <p className="m-0">
        Deleting your account removes your chats, uploaded files, workspaces you own and your
        comments. This can't be undone.
      </p>
      <Button variant="danger" icon="trash" onClick={() => setOpen(true)}>
        Delete account
      </Button>
      <Modal
        open={open}
        title="Delete account"
        icon="alert"
        onClose={() => setOpen(false)}
        footer={
          <>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="danger" icon="trash" busy={busy}
              disabled={confirm !== "DELETE" || !password} onClick={onDelete}>
              Delete forever
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Password" type="password" value={password}
            onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          <Field label='Type "DELETE" to confirm' value={confirm}
            onChange={(e) => setConfirm(e.target.value)} error={error ?? undefined} />
        </div>
      </Modal>
    </Panel>
  );
}

export default function Settings() {
  const { user } = useAuth();
  const { theme, setTheme } = useTheme();
  if (!user) return null;
  return (
    <div className="page-enter mx-auto w-full max-w-3xl space-y-6 p-5 pb-16">
      <div>
        <p className="eyebrow">Account</p>
        <h1 className="mt-2 text-5xl">Settings</h1>
      </div>
      <Panel title="Profile" icon="user" bodyClassName="grid gap-3 p-5 sm:grid-cols-2">
        <div>
          <div className="eyebrow">Username</div>
          <div className="font-display text-2xl">{user.username}</div>
        </div>
        <div>
          <div className="eyebrow">Email</div>
          <div>{user.email}</div>
        </div>
        <div>
          <div className="eyebrow">Name</div>
          <div>{user.full_name || "—"}</div>
        </div>
        <div>
          <div className="eyebrow">Role</div>
          <Badge tone={user.role === "admin" ? "sun" : undefined}>{user.role}</Badge>
        </div>
      </Panel>
      <UsagePanel />
      <Panel title="Appearance" icon={theme === "dark" ? "moon" : "sun"} bodyClassName="p-5">
        <Tabs
          label="Theme"
          value={theme}
          onChange={(v) => setTheme(v)}
          items={[
            { value: "light", label: "Paper", icon: "sun" },
            { value: "dark", label: "Night arcade", icon: "moon" },
          ]}
        />
      </Panel>
      <PasswordPanel />
      <DangerPanel />
    </div>
  );
}
