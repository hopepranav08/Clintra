import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router";
import { OfflineBanner } from "./components/OfflineBanner";
import { useTheme } from "./components/ThemeToggle";
import { Dots } from "./components/pixel";

const KitPage = lazy(() => import("./features/KitPage"));

function Loading() {
  return (
    <div className="grid min-h-[60vh] place-items-center" aria-label="Loading">
      <Dots />
    </div>
  );
}

export default function App() {
  useTheme();
  return (
    <>
      <a href="#main" className="skip-link px-btn sun">
        Skip to content
      </a>
      <OfflineBanner />
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="*" element={<KitPage />} />
        </Routes>
      </Suspense>
    </>
  );
}
