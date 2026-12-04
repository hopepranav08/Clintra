import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useMemo, type ReactNode } from "react";
import { api, ApiError } from "../../lib/api";
import type { User } from "../../lib/types";

type Status = "loading" | "in" | "out";
type SignupData = { email: string; username: string; password: string; full_name?: string };

type AuthCtx = {
  user: User | null;
  status: Status;
  login: (identifier: string, password: string) => Promise<User>;
  signup: (data: SignupData) => Promise<User>;
  logout: () => Promise<void>;
  setUser: (u: User | null) => void;
};

const Ctx = createContext<AuthCtx | null>(null);

async function fetchMe(): Promise<User | null> {
  try {
    return await api<User>("/api/auth/me");
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null;
    throw e;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe, staleTime: 5 * 60_000, retry: false });

  const setUser = useCallback((u: User | null) => qc.setQueryData(["me"], u), [qc]);

  const login = useCallback(
    async (identifier: string, password: string) => {
      const user = await api<User>("/api/auth/login", { method: "POST", json: { identifier, password } });
      setUser(user);
      return user;
    },
    [setUser],
  );

  const signup = useCallback(
    async (data: SignupData) => {
      const user = await api<User>("/api/auth/register", { method: "POST", json: data });
      setUser(user);
      return user;
    },
    [setUser],
  );

  const logout = useCallback(async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } finally {
      qc.clear();
      setUser(null);
    }
  }, [qc, setUser]);

  const value = useMemo<AuthCtx>(() => {
    const status: Status = me.isPending ? "loading" : me.data ? "in" : "out";
    return { user: me.data ?? null, status, login, signup, logout, setUser };
  }, [me.isPending, me.data, login, signup, logout, setUser]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthCtx {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
