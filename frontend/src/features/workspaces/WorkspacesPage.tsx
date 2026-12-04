import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Markdown } from "../../components/Markdown";
import { Badge, Button, Dots, Field, Modal, Panel, useToast } from "../../components/pixel";
import { api, ApiError } from "../../lib/api";
import type { Comment, Member, SharedItem, Workspace } from "../../lib/types";
import { useAuth } from "../auth/AuthProvider";
import { SourceCard } from "../chat/SourceCard";

const err = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

export function useWorkspaces() {
  return useQuery({ queryKey: ["workspaces"], queryFn: () => api<Workspace[]>("/api/workspaces") });
}

/** Share an assistant answer into a workspace (used from chat). */
export function ShareDialog({ messageId, open, onClose }: { messageId: string; open: boolean; onClose: () => void }) {
  const ws = useWorkspaces();
  const { toast } = useToast();
  const [target, setTarget] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  async function share() {
    if (!target) return;
    setBusy(true);
    try {
      await api(`/api/workspaces/${target}/items`, { method: "POST", json: { message_id: messageId, note: note || undefined } });
      toast("Shared to workspace", "success");
      onClose();
    } catch (e) {
      toast(err(e, "Share failed"), "error");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal open={open} title="Share answer" icon="share" onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="sun" icon="share" busy={busy} disabled={!target} onClick={share}>Share</Button></>}>
      {ws.data?.length === 0 ? (
        <p className="m-0">You're not in any workspace yet. <Link to="/workspaces">Create one</Link> first.</p>
      ) : (
        <div className="space-y-3">
          <label className="px-label" htmlFor="ws-pick">Workspace</label>
          <select id="ws-pick" className="px-select" value={target ?? ""} onChange={(e) => setTarget(Number(e.target.value) || null)}>
            <option value="">Choose…</option>
            {ws.data?.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </select>
          <Field label="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} />
        </div>
      )}
    </Modal>
  );
}

function Comments({ wid, item, myId, isOwner }: { wid: number; item: SharedItem; myId: number; isOwner: boolean }) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const key = ["comments", item.id];
  const q = useQuery({ queryKey: key, queryFn: () => api<Comment[]>(`/api/workspaces/${wid}/items/${item.id}/comments`) });
  const [text, setText] = useState("");
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: key });
  async function add(e: FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    try {
      await api(`/api/workspaces/${wid}/items/${item.id}/comments`, { method: "POST", json: { content: text.trim() } });
      setText("");
      refresh();
    } catch (e2) { toast(err(e2, "Comment failed"), "error"); }
  }
  return (
    <div className="space-y-2 border-t-[3px] border-line p-3">
      {q.data?.map((c) => (
        <div key={c.id} className="px-panel flat p-2 text-sm">
          <div className="flex items-center gap-2">
            <span className="font-label text-xs uppercase">{c.author}</span>
            <span className="muted text-xs">{new Date(c.created_at).toLocaleString()}</span>
            <span className="ml-auto flex gap-1">
              {c.author_id === myId && <Button size="sm" variant="ghost" icon="edit" aria-label="Edit comment" onClick={() => setEditing({ id: c.id, text: c.content })} />}
              {(c.author_id === myId || isOwner) && (
                <Button size="sm" variant="ghost" icon="trash" aria-label="Delete comment" onClick={async () => {
                  try { await api(`/api/comments/${c.id}`, { method: "DELETE" }); refresh(); } catch (e2) { toast(err(e2, "Delete failed"), "error"); }
                }} />
              )}
            </span>
          </div>
          {editing?.id === c.id ? (
            <form className="mt-1 flex gap-2" onSubmit={async (e) => {
              e.preventDefault();
              try { await api(`/api/comments/${c.id}`, { method: "PATCH", json: { content: editing.text } }); setEditing(null); refresh(); }
              catch (e2) { toast(err(e2, "Edit failed"), "error"); }
            }}>
              <input className="px-input py-1" value={editing.text} onChange={(e) => setEditing({ id: c.id, text: e.target.value })} aria-label="Edit comment" maxLength={2000} />
              <Button size="sm" type="submit">Save</Button>
            </form>
          ) : <p className="m-0 mt-1 whitespace-pre-wrap">{c.content}</p>}
        </div>
      ))}
      <form onSubmit={add} className="flex gap-2">
        <input className="px-input py-1" placeholder="Add a comment" value={text} onChange={(e) => setText(e.target.value)} aria-label="New comment" maxLength={2000} />
        <Button size="sm" type="submit" variant="sun" disabled={!text.trim()}>Post</Button>
      </form>
    </div>
  );
}

export function CommentThread(props: { wid: number; item: SharedItem; myId: number; isOwner: boolean }) {
  return <Comments {...props} />;
}

function WorkspaceDetail({ id }: { id: number }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const navigate = useNavigate();
  const { toast } = useToast();
  const ws = useQuery({ queryKey: ["workspace", id], queryFn: () => api<Workspace>(`/api/workspaces/${id}`) });
  const members = useQuery({ queryKey: ["members", id], queryFn: () => api<Member[]>(`/api/workspaces/${id}/members`) });
  const items = useQuery({ queryKey: ["items", id], queryFn: () => api<SharedItem[]>(`/api/workspaces/${id}/items`) });
  const [email, setEmail] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  if (ws.isError) return <p className="p-6">Workspace not found. <Link to="/workspaces">Back</Link></p>;
  if (!ws.data || !user) return <div className="p-10"><Dots /></div>;
  const isOwner = ws.data.role === "owner";
  const refresh = () => { void qc.invalidateQueries({ queryKey: ["members", id] }); void qc.invalidateQueries({ queryKey: ["items", id] }); void qc.invalidateQueries({ queryKey: ["workspaces"] }); };

  return (
    <div className="page-enter mx-auto w-full max-w-6xl space-y-6 p-5 pb-16">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <Link to="/workspaces" className="eyebrow">← Workspaces</Link>
          <h1 className="mt-2 text-5xl">{ws.data.name}</h1>
          {ws.data.description && <p className="muted m-0 mt-1">{ws.data.description}</p>}
        </div>
        <span className="ml-auto">
          {isOwner ? (
            <Button variant="danger" size="sm" icon="trash" onClick={async () => {
              if (!window.confirm("Delete this workspace, its shared answers and comments?")) return;
              await api(`/api/workspaces/${id}`, { method: "DELETE" }); refresh(); navigate("/workspaces");
            }}>Delete</Button>
          ) : (
            <Button size="sm" icon="logout" onClick={async () => { await api(`/api/workspaces/${id}/members/${user.id}`, { method: "DELETE" }); refresh(); navigate("/workspaces"); }}>Leave</Button>
          )}
        </span>
      </div>
      <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
        <section className="space-y-4">
          <h2 className="text-2xl">Shared answers</h2>
          {items.data?.length === 0 && <p className="muted">Nothing shared yet. Use “Share” under any answer in chat.</p>}
          {items.data?.map((it) => (
            <Panel key={it.id} title={`${it.shared_by} shared · ${new Date(it.created_at).toLocaleDateString()}`} icon="share"
              actions={(it.shared_by_id === user.id || isOwner) ? <Button size="sm" variant="ghost" icon="trash" aria-label="Remove" onClick={async () => { await api(`/api/workspaces/${id}/items/${it.id}`, { method: "DELETE" }); refresh(); }} /> : undefined}>
              <div className="space-y-3 p-4">
                {it.note && <p className="px-panel flat tone-sun m-0 p-2 text-sm">“{it.note}”</p>}
                <p className="font-display m-0 text-xl">{it.snapshot.question}</p>
                <Markdown text={it.snapshot.answer} />
                {it.snapshot.sources.length > 0 && (
                  <details>
                    <summary className="cursor-pointer font-label text-xs uppercase">{it.snapshot.sources.length} sources</summary>
                    <ol className="m-0 mt-2 grid gap-2 p-0">{it.snapshot.sources.map((s) => <SourceCard key={`${s.kind}-${s.id}`} source={s} />)}</ol>
                  </details>
                )}
              </div>
              <Button size="sm" variant="ghost" className="m-2" onClick={() => setOpen(open === it.id ? null : it.id)}>
                {open === it.id ? "Hide comments" : `Comments (${it.comment_count})`}
              </Button>
              {open === it.id && <Comments wid={id} item={it} myId={user.id} isOwner={isOwner} />}
            </Panel>
          ))}
        </section>
        <aside className="space-y-4">
          <Panel title="Members" icon="users" bodyClassName="space-y-2 p-3">
            {members.data?.map((m) => (
              <div key={m.user_id} className="flex items-center gap-2 text-sm">
                <span className="truncate">{m.full_name || m.username}</span>
                <Badge tone={m.role === "owner" ? "sun" : undefined}>{m.role}</Badge>
                {isOwner && m.role !== "owner" && (
                  <Button size="sm" variant="ghost" icon="close" aria-label={`Remove ${m.username}`} className="ml-auto"
                    onClick={async () => { await api(`/api/workspaces/${id}/members/${m.user_id}`, { method: "DELETE" }); refresh(); }} />
                )}
              </div>
            ))}
            {isOwner && (
              <form className="space-y-2 border-t-2 border-dashed border-line pt-2" onSubmit={async (e) => {
                e.preventDefault();
                try { await api(`/api/workspaces/${id}/members`, { method: "POST", json: { email } }); setEmail(""); refresh(); toast("Member added", "success"); }
                catch (e2) { toast(err(e2, "Invite failed"), "error"); }
              }}>
                <Field label="Invite by email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} hint="They need a Clintra account." />
                <Button size="sm" type="submit" icon="plus" disabled={!email}>Invite</Button>
              </form>
            )}
          </Panel>
        </aside>
      </div>
    </div>
  );
}

export default function WorkspacesPage() {
  const { workspaceId } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { toast } = useToast();
  const list = useWorkspaces();
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  if (workspaceId) return <WorkspaceDetail id={Number(workspaceId)} />;
  return (
    <div className="page-enter mx-auto w-full max-w-5xl space-y-6 p-5 pb-16">
      <div className="flex items-end gap-3">
        <div>
          <p className="eyebrow">Teams</p>
          <h1 className="mt-2 text-5xl">Workspaces</h1>
        </div>
        <Button variant="sun" icon="plus" className="ml-auto" onClick={() => setCreating(true)}>New workspace</Button>
      </div>
      {list.isPending && <Dots />}
      {list.data?.length === 0 && <p className="muted">No workspaces yet. Create one and invite your lab.</p>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {list.data?.map((w) => (
          <Link key={w.id} to={`/workspaces/${w.id}`} className="no-underline">
            <Panel title={w.name} icon="users" className="wiggle h-full" bodyClassName="space-y-2 p-4">
              <p className="m-0 text-sm">{w.description || "—"}</p>
              <p className="m-0 flex gap-2"><Badge tone={w.role === "owner" ? "sun" : undefined}>{w.role}</Badge><Badge>{w.member_count} members</Badge><Badge>{w.item_count} shared</Badge></p>
            </Panel>
          </Link>
        ))}
      </div>
      <Modal open={creating} title="New workspace" icon="users" onClose={() => setCreating(false)}
        footer={<><Button onClick={() => setCreating(false)}>Cancel</Button><Button variant="sun" disabled={!name.trim()} onClick={async () => {
          try {
            const w = await api<Workspace>("/api/workspaces", { method: "POST", json: { name: name.trim(), description: desc.trim() || undefined } });
            void qc.invalidateQueries({ queryKey: ["workspaces"] }); setCreating(false); navigate(`/workspaces/${w.id}`);
          } catch (e) { toast(err(e, "Create failed"), "error"); }
        }}>Create</Button></>}>
        <div className="space-y-3">
          <Field label="Name" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
          <Field label="Description (optional)" value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={500} />
        </div>
      </Modal>
    </div>
  );
}
