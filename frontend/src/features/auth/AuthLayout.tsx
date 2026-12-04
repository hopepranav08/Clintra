import type { ReactNode } from "react";
import { Link } from "react-router";
import { Logo } from "../../components/Logo";
import { ThemeToggle } from "../../components/ThemeToggle";
import { Mascot, Panel, type Mood } from "../../components/pixel";

export function AuthLayout({
  title,
  mood,
  children,
  footer,
}: {
  title: string;
  mood: Mood;
  children: ReactNode;
  footer: ReactNode;
}) {
  return (
    <div className="min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-4">
        <Link to="/" className="no-underline" aria-label="Clintra home">
          <Logo />
        </Link>
        <ThemeToggle />
      </header>
      <main id="main" className="page-enter mx-auto grid max-w-md gap-6 px-5 pb-16 pt-6">
        <div className="flex items-end gap-4">
          <Mascot mood={mood} size={72} />
          <h1 className="text-4xl">{title}</h1>
        </div>
        <Panel title={title} icon="lock" bodyClassName="space-y-4 p-5">
          {children}
        </Panel>
        <p className="text-center text-sm">{footer}</p>
      </main>
    </div>
  );
}
