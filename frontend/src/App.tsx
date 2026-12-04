import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router";
import { AppShell } from "./components/AppShell";
import { OfflineBanner } from "./components/OfflineBanner";
import { useTheme } from "./components/ThemeToggle";
import { Dots } from "./components/pixel";
import { AuthProvider, useAuth } from "./features/auth/AuthProvider";
import { RequireAuth } from "./features/auth/RequireAuth";

const Landing = lazy(() => import("./features/landing/Landing"));
const About = lazy(() => import("./features/landing/About"));
const Login = lazy(() => import("./features/auth/Login"));
const Signup = lazy(() => import("./features/auth/Signup"));
const Settings = lazy(() => import("./features/settings/Settings"));
const ChatPage = lazy(() => import("./features/chat/ChatPage"));
const NotFound = lazy(() => import("./features/NotFound"));
const MoleculesPage = lazy(() => import("./features/molecules/MoleculesPage"));
const LibraryPage = lazy(() => import("./features/library/LibraryPage"));
const WorkspacesPage = lazy(() => import("./features/workspaces/WorkspacesPage"));
const AdminPage = lazy(() => import("./features/admin/AdminPage"));
const KitPage = lazy(() => import("./features/KitPage"));

function Loading() {
  return (
    <div className="grid min-h-[60vh] place-items-center" aria-label="Loading">
      <Dots />
    </div>
  );
}

/** Logged-in users skip the login/signup pages. */
function GuestOnly({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  if (status === "loading") return <Loading />;
  return status === "in" ? <Navigate to="/app" replace /> : <>{children}</>;
}

export default function App() {
  useTheme();
  return (
    <AuthProvider>
      <a href="#main" className="skip-link px-btn sun">
        Skip to content
      </a>
      <OfflineBanner />
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/about" element={<About />} />
          <Route path="/login" element={<GuestOnly><Login /></GuestOnly>} />
          <Route path="/signup" element={<GuestOnly><Signup /></GuestOnly>} />
          {import.meta.env.DEV && <Route path="/kit" element={<KitPage />} />}
          <Route element={<RequireAuth><AppShell /></RequireAuth>}>
            <Route path="/app" element={<ChatPage />} />
            <Route path="/app/c/:sessionId" element={<ChatPage />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/molecules" element={<MoleculesPage />} />
            <Route path="/molecules/:source/:id" element={<MoleculesPage />} />
            <Route path="/library" element={<LibraryPage />} />
            <Route path="/workspaces" element={<WorkspacesPage />} />
            <Route path="/workspaces/:workspaceId" element={<WorkspacesPage />} />
            <Route path="/admin" element={<RequireAuth admin><AdminPage /></RequireAuth>} />
          </Route>
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </AuthProvider>
  );
}
