import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { Button, Icon, Modal, useToast } from "../../components/pixel";
import { api, ApiError } from "../../lib/api";
import type { ChatSession } from "../../lib/types";
import { useSessions } from "./queries";
import { useStream } from "./streamStore";

function SessionRow({ s, active }: { s: ChatSession; active: boolean }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { toast } = useToast();
  const stream = useStream(s.id);
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(s.title);
  const [confirm, setConfirm] = useState(false);

  async function rename(e: FormEvent) {
    e.preventDefault();
    const t = title.trim();
    setEditing(false);
    if (!t || t === s.title) return setTitle(s.title);
    try {
      await api(`/api/chat/sessions/${s.id}`, { method: "PATCH", json: { title: t.slice(0, 100) } });
      void qc.invalidateQueries({ queryKey: ["sessions"] });
    } catch (err) {
      setTitle(s.title);
      toast(err instanceof ApiError ? err.message : "Rename failed", "error");
    }
  }

  async function remove() {
    try {
      await api(`/api/chat/sessions/${s.id}`, { method: "DELETE" });
      setConfirm(false);
      qc.removeQueries({ queryKey: ["messages", s.id] });
      void qc.invalidateQueries({ queryKey: ["sessions"] });
      if (active) navigate("/app");
    } catch (err) {
      toast(err instanceof ApiError ? err.message : "Delete failed", "error");
    }
  }

  return (
    <li className={clsx("group flex items-center gap-1 border-[3px] border-transparent", active && "border-line bg-surface shadow-[var(--shadow-sm)]")}>
      {editing ? (
        <form onSubmit={rename} className="flex-1 p-1">
          <input
            className="px-input py-1 text-sm"
            value={title}
            autoFocus
            maxLength={100}
            aria-label="Chat title"
            onChange={(e) => setTitle(e.target.value)}
            onBlur={rename}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                setTitle(s.title);
                setEditing(false);
              }
            }}
          />
        </form>
      ) : (
        <Link to={`/app/c/${s.id}`} className="flex min-w-0 flex-1 items-center gap-2 px-2 py-2 text-sm no-underline">
          <Icon name={stream?.active ? "bolt" : "book"} size={12} className={clsx("flex-none", stream?.active && "text-amber")} />
          <span className="truncate">{s.title}</span>
        </Link>
      )}
      {!editing && (
        <span className="flex opacity-100 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100">
          <Button size="sm" variant="ghost" icon="edit" aria-label={`Rename ${s.title}`} onClick={() => setEditing(true)} />
          <Button size="sm" variant="ghost" icon="trash" aria-label={`Delete ${s.title}`} onClick={() => setConfirm(true)} />
        </span>
      )}
      <Modal
        open={confirm}
        title="Delete chat"
        icon="trash"
        onClose={() => setConfirm(false)}
        footer={
          <>
            <Button onClick={() => setConfirm(false)}>Cancel</Button>
            <Button variant="danger" icon="trash" onClick={remove}>
              Delete
            </Button>
          </>
        }
      >
        <p className="m-0">
          Delete <strong>{s.title}</strong> and its messages and uploaded files? This can't be undone.
        </p>
      </Modal>
    </li>
  );
}

function ImportButton() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { toast } = useToast();
  const ref = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  async function onFile(file: File) {
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const s = await api<ChatSession>("/api/chat/import", { method: "POST", body: form });
      void qc.invalidateQueries({ queryKey: ["sessions"] });
      toast("Chat imported", "success");
      navigate(`/app/c/${s.id}`);
    } catch (err) {
      toast(err instanceof ApiError ? err.message : "Import failed", "error");
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <input ref={ref} type="file" accept=".json,application/json" className="sr-only" tabIndex={-1}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) void onFile(f);
          e.target.value = "";
        }} />
      <Button size="sm" variant="ghost" icon="upload" busy={busy} className="w-full justify-start" onClick={() => ref.current?.click()}>
        Import chat (JSON)
      </Button>
    </>
  );
}

export function Sidebar({ activeId, onSearch }: { activeId?: string; onSearch: () => void }) {
  const sessions = useSessions();
  return (
    <aside className="flex h-full min-h-0 flex-col gap-3 border-r-[3px] border-line bg-bg-2 p-3" aria-label="Chats">
      <div className="flex gap-2">
        <Link to="/app" className="px-btn solid sm flex-1">
          <Icon name="plus" size={12} /> New chat
        </Link>
        <Button size="sm" icon="search" aria-label="Search chats (Ctrl+K)" title="Search chats (Ctrl+K)" onClick={onSearch} />
      </div>
      <p className="eyebrow m-0">Your chats</p>
      <ul className="m-0 min-h-0 flex-1 space-y-1 overflow-y-auto p-0 pr-1">
        {sessions.isPending &&
          Array.from({ length: 5 }, (_, i) => <li key={i} className="skeleton h-8 list-none" />)}
        {sessions.data?.length === 0 && <li className="muted list-none text-sm">No chats yet. Ask your first question.</li>}
        {sessions.data?.map((s) => <SessionRow key={s.id} s={s} active={s.id === activeId} />)}
      </ul>
      <ImportButton />
    </aside>
  );
}
