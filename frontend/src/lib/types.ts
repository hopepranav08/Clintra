/** Mirrors the backend's response shapes. */

export type Role = "user" | "admin";
export type Mode = "research" | "hypothesis" | "data";

export interface User {
  id: number;
  email: string;
  username: string;
  full_name: string | null;
  role: Role;
  created_at: string;
}

export interface Usage {
  used: number;
  limit: number | null;
  global_remaining_pct: number;
  resets_at: string;
}

export interface ChatSession {
  id: string;
  title: string;
  mode: Mode;
  created_at: string;
  updated_at: string;
}

export type SourceKind = "paper" | "trial" | "file" | "compound" | "protein";

export interface SourceRef {
  n: number;
  kind: SourceKind;
  id: string;
  title: string;
  url: string | null;
  year: number | null;
  venue: string | null;
  snippet: string;
  authors: string[];
}

export interface Plan {
  intent: Mode | "smalltalk";
  corrected_query: string;
  pubmed_query: string;
  trials_query: string;
}

export interface Hypothesis {
  title: string;
  rationale: string;
  citations: number[];
  confidence: "low" | "medium" | "high";
  confidence_reason: string;
  experiment: string;
}

export interface CompoundCard {
  cid: number;
  name: string;
  iupac_name: string | null;
  formula: string | null;
  molecular_weight: number | null;
  smiles: string | null;
  inchikey: string | null;
  xlogp: number | null;
  tpsa: number | null;
  hbd: number | null;
  hba: number | null;
  synonyms: string[];
  image_url: string;
  pubchem_url: string;
  downloads: Record<string, string>;
}

export interface Structure {
  pdb_id: string;
  title: string;
  method: string | null;
  resolution: number | null;
  organism: string | null;
  release_year: number | null;
  url: string;
  download_pdb: string;
  download_cif: string;
}

export interface ProteinCard {
  query: string;
  uniprot: string | null;
  protein_name: string | null;
  gene: string | null;
  organism: string | null;
  structures: Structure[];
  alphafold: { entry_id: string; pdb_url: string; cif_url: string; plddt: number | null } | null;
}

export interface Cards {
  compounds: CompoundCard[];
  proteins: ProteinCard[];
}

export interface MessageMeta {
  plan?: Plan & Record<string, unknown>;
  failures?: string[];
  hypotheses?: Hypothesis[];
  cards?: Cards;
  file_id?: string;
  imported?: boolean;
  timings_ms?: Record<string, number>;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode: Mode;
  sources: SourceRef[];
  meta: MessageMeta;
  created_at: string;
}

export interface UploadedFile {
  id: string;
  title: string;
  kind: "pdf" | "docx" | "text" | "image";
  pages: number | null;
  chunks: number;
  truncated: boolean;
  created_at: string;
}

export interface SearchHit {
  session_id: string;
  session_title: string;
  message_id: string;
  role: "user" | "assistant";
  snippet: string;
  created_at: string;
}

export interface LibraryHit {
  kind: "paper" | "trial" | "file";
  id: string;
  title: string;
  url: string | null;
  year: number | null;
  venue: string | null;
  snippet: string;
  score: number;
  session_id?: string;
}

export interface Workspace {
  id: number;
  name: string;
  description: string | null;
  role: "owner" | "member";
  member_count: number;
  item_count: number;
  created_at: string;
}

export interface Member {
  user_id: number;
  username: string;
  full_name: string | null;
  role: "owner" | "member";
  joined_at: string;
}

export interface SharedItem {
  id: number;
  snapshot: {
    question: string;
    answer: string;
    sources: SourceRef[];
    mode: Mode;
    hypotheses?: Hypothesis[] | null;
    cards?: Cards | null;
  };
  note: string | null;
  shared_by: string;
  shared_by_id: number;
  comment_count: number;
  created_at: string;
}

export interface Comment {
  id: number;
  content: string;
  author: string;
  author_id: number;
  created_at: string;
  updated_at: string;
}

export interface Trend {
  query: string;
  years: { year: number; count: number }[];
  partial_year: number;
}

export interface GraphNode {
  id: string;
  label: string;
  type: "Gene" | "Chemical" | "Disease" | "Variant" | "Species";
  count: number;
  pmids: string[];
}

export interface GraphData {
  nodes: GraphNode[];
  edges: { source: string; target: string; weight: number; pmids: string[] }[];
}

export interface AdminStats {
  documents_by_source: Record<string, number>;
  uploads: number;
  embedded: number;
  users: number;
  sessions: number;
  messages_24h: number;
  ai_used_today: number;
  global_limit: number;
  admin_reserved: number;
  recent_runs: {
    id: number;
    topic: string;
    trigger: string;
    status: string;
    started_at: string;
    finished_at: string | null;
    stats: Record<string, unknown>;
  }[];
}

export type StreamStage = "planning" | "searching" | "ranking" | "writing" | "saving";
