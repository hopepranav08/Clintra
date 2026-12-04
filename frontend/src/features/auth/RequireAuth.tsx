import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";
import { Dots } from "../../components/pixel";
import { useAuth } from "./AuthProvider";

export function RequireAuth({ children, admin }: { children: ReactNode; admin?: boolean }) {
  const { status, user } = useAuth();
  const location = useLocation();
  if (status === "loading") {
    return (
      <div className="grid min-h-[60vh] place-items-center" aria-label="Loading">
        <Dots />
      </div>
    );
  }
  if (status === "out") {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  if (admin && user?.role !== "admin") return <Navigate to="/app" replace />;
  return <>{children}</>;
}
