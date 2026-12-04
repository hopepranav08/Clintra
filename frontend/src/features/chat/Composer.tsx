import { useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Button, Tabs } from "../../components/pixel";
import type { Mode } from "../../lib/types";

export const MAX_CHARS = 2000;
const ACCEPT = ".pdf,.docx,.txt,.md,.csv,image/png,image/jpeg,image/webp";

const PLACEHOLDER: Record<Mode, string> = {
  research: "Ask a research question… e.g. Does metformin lower colorectal cancer risk?",
  hypothesis: "What should we hypothesise about? e.g. Why might GLP-1 agonists reduce alcohol use?",
  data: "Name a drug, compound or protein… e.g. imatinib and ABL1",
};

export function Composer({
  mode,
  onModeChange,
  onSend,
  onUpload,
  disabled,
  uploading,
  draft,
  onDraftChange,
}: {
  mode: Mode;
  onModeChange: (m: Mode) => void;
  onSend: (text: string) => void;
  onUpload: (file: File) => void;
  disabled?: boolean;
  uploading?: boolean;
  draft: string;
  onDraftChange: (s: string) => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [touched, setTouched] = useState(false);
  const text = draft;
  const over = text.length > MAX_CHARS;
  const empty = !text.trim();

  function submit(e?: FormEvent) {
    e?.preventDefault();
    setTouched(true);
    if (empty || over || disabled) return;
    onSend(text.trim());
    onDraftChange("");
    setTouched(false);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <form onSubmit={submit} className="px-panel p-3" aria-label="Ask Clintra">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Tabs<Mode>
          label="Mode"
          value={mode}
          onChange={onModeChange}
          items={[
            { value: "research", label: "Research", icon: "book" },
            { value: "hypothesis", label: "Hypothesis", icon: "spark" },
            { value: "data", label: "Data", icon: "molecule" },
          ]}
        />
        <span className={`font-mono ml-auto text-base ${over ? "text-red" : "muted"}`} aria-live="polite">
          {text.length}/{MAX_CHARS}
        </span>
      </div>
      <label htmlFor="composer" className="sr-only">
        Your question
      </label>
      <textarea
        id="composer"
        className="px-textarea min-h-[76px] resize-y"
        placeholder={PLACEHOLDER[mode]}
        value={text}
        onChange={(e) => onDraftChange(e.target.value)}
        onKeyDown={onKeyDown}
        rows={3}
        aria-invalid={(touched && empty) || over || undefined}
      />
      {over && <p className="px-field-error">Questions can be at most {MAX_CHARS} characters.</p>}
      <div className="mt-2 flex items-center gap-2">
        <input
          ref={fileRef}
          type="file"
          accept={ACCEPT}
          className="sr-only"
          tabIndex={-1}
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) onUpload(f);
            e.target.value = "";
          }}
        />
        <Button size="sm" icon="upload" busy={uploading} disabled={disabled} onClick={() => fileRef.current?.click()}>
          Upload file
        </Button>
        <span className="muted hidden text-xs sm:inline">PDF, Word, text or image · 10 MB</span>
        <Button type="submit" variant="sun" icon="send" className="ml-auto" disabled={disabled || empty || over}>
          Ask
        </Button>
      </div>
    </form>
  );
}
