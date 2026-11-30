import { useEffect, useState } from "react";
import { Q_STATUS } from "./api/operations";
import type { SystemStatus } from "./api/types";
import { Rail, type Page } from "./components/Rail";
import { useQuery } from "./hooks/useQuery";
import { KnowledgePage } from "./pages/KnowledgePage";
import { LivePage } from "./pages/LivePage";
import { SettingsPage } from "./pages/SettingsPage";
import { WakePage } from "./pages/WakePage";

const PAGES: Page[] = ["live", "knowledge", "wake", "settings"];

function pageFromHash(): Page {
  const hash = window.location.hash.replace("#", "") as Page;
  return PAGES.includes(hash) ? hash : "live";
}

export default function App() {
  const [page, setPage] = useState<Page>(pageFromHash);
  const status = useQuery<{ status: SystemStatus }>(Q_STATUS);

  useEffect(() => {
    const onHash = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const reloadStatus = status.reload;
  useEffect(() => {
    const timer = window.setInterval(() => void reloadStatus(), 15000);
    return () => window.clearInterval(timer);
  }, [reloadStatus]);

  const go = (p: Page) => {
    window.location.hash = p;
    setPage(p);
  };

  return (
    <div className="shell">
      <Rail page={page} onNavigate={go} status={status.data?.status ?? null} />
      <main className="main">
        {page === "live" && <LivePage status={status.data?.status ?? null} />}
        {page === "knowledge" && <KnowledgePage />}
        {page === "wake" && <WakePage />}
        {page === "settings" && <SettingsPage />}
      </main>
    </div>
  );
}
