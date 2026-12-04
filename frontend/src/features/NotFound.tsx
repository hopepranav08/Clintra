import { useEffect, useState } from "react";
import { Link } from "react-router";
import { Mascot } from "../components/pixel";

export default function NotFound() {
  const [count, setCount] = useState(9);
  useEffect(() => {
    if (count <= 0) return;
    const t = window.setTimeout(() => setCount((c) => c - 1), 1000);
    return () => window.clearTimeout(t);
  }, [count]);

  return (
    <main id="main" className="page-enter grid min-h-screen place-items-center p-6 text-center">
      <div className="space-y-6">
        <Mascot mood="error" size={120} className="mx-auto" />
        <h1 className="text-[clamp(56px,12vw,140px)] font-bold leading-none">GAME OVER</h1>
        <p className="font-display m-0 text-2xl">
          This page doesn't exist. Continue? <span className="font-mono text-4xl">{count}</span>
        </p>
        <Link to="/" className="px-btn sun lg">
          Press start
        </Link>
      </div>
    </main>
  );
}
