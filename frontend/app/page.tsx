"use client";

import { useEffect, useMemo, useState } from "react";

type Variant = "eco" | "f2p" | "premium";
type Theme = "light" | "dark";

interface FactItem {
  key: string;
  status: string;
  source_url?: string;
  verified_at?: string;
  derived_from?: string;
}

interface GuideTask {
  id: string;
  task_code: string;
  variant: Variant;
  category: string;
  name: string;
  description: string;
  priority: number;
  sort_order: number;
  rationale: string;
  spend: Record<string, unknown>;
  completion: Record<string, unknown>;
  facts: FactItem[];
}

interface GuideWarning {
  task_code: string;
  facts: string[];
  missing?: string[];
  unverified?: string[];
  outdated?: string[];
}

interface GuideResponse {
  stage: {
    code: string;
    name: string;
    min_level: number;
    max_level: number;
    status: string;
  };
  variant: Variant;
  tasks_count: number;
  warnings: GuideWarning[];
  warnings_summary?: {
    missing: number;
    unverified: number;
    outdated: number;
  };
  tasks: GuideTask[];
}

interface ProgressResponse {
  profile_id: string;
  stage_code: string;
  variant: Variant;
  items: Record<string, { completed: boolean; updated_at: string }>;
}

const API_BASE = "http://127.0.0.1:8000";
const STAGE_CODE = "stage_01_10";
const PROFILE_ID = "default";
const VARIANTS: Variant[] = ["eco", "f2p", "premium"];
const THEME_KEY = "sf_theme";

export default function HomePage() {
  const [variant, setVariant] = useState<Variant>("eco");
  const [theme, setTheme] = useState<Theme>("dark");
  const [data, setData] = useState<GuideResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [doneMap, setDoneMap] = useState<Record<string, boolean>>({});
  const [syncState, setSyncState] = useState<"idle" | "saving" | "offline">("idle");

  const storageKey = `sf_progress_${PROFILE_ID}_${STAGE_CODE}_${variant}`;

  useEffect(() => {
    try {
      const savedTheme = localStorage.getItem(THEME_KEY) as Theme | null;
      const initial: Theme =
        savedTheme === "light" || savedTheme === "dark" ? savedTheme : "dark";
      setTheme(initial);
      document.documentElement.setAttribute("data-theme", initial);
    } catch {
      document.documentElement.setAttribute("data-theme", "dark");
    }
  }, []);

  const toggleTheme = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch {
      // ignoruj błędy storage
    }
  };

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);

    let localFallback: Record<string, boolean> = {};
    try {
      const raw = localStorage.getItem(storageKey);
      if (raw) localFallback = JSON.parse(raw) as Record<string, boolean>;
    } catch {
      localFallback = {};
    }

    Promise.all([
      fetch(`${API_BASE}/guides/${STAGE_CODE}?variant=${variant}`).then(
        async (res) => {
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          return res.json() as Promise<GuideResponse>;
        }
      ),
      fetch(
        `${API_BASE}/progress?stage_code=${STAGE_CODE}&variant=${variant}&profile_id=${PROFILE_ID}`
      )
        .then(async (res) => {
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          return res.json() as Promise<ProgressResponse>;
        })
        .catch(() => null),
    ])
      .then(([guideJson, progressJson]) => {
        if (!active) return;
        setData(guideJson);

        if (progressJson) {
          const merged: Record<string, boolean> = { ...localFallback };
          for (const [code, info] of Object.entries(progressJson.items ?? {})) {
            merged[code] = Boolean((info as { completed?: boolean }).completed);
          }
          setDoneMap(merged);
          try {
            localStorage.setItem(storageKey, JSON.stringify(merged));
          } catch {
            // ignoruj błędy storage
          }
          setSyncState("idle");
        } else {
          setDoneMap(localFallback);
          setSyncState("offline");
        }
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [variant, storageKey]);

  const toggleTask = async (taskCode: string) => {
    const nextValue = !Boolean(doneMap[taskCode]);
    const nextMap = { ...doneMap, [taskCode]: nextValue };
    setDoneMap(nextMap);

    try {
      localStorage.setItem(storageKey, JSON.stringify(nextMap));
    } catch {
      // ignoruj błędy storage
    }

    setSyncState("saving");
    try {
      const res = await fetch(`${API_BASE}/progress`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          profile_id: PROFILE_ID,
          stage_code: STAGE_CODE,
          variant,
          task_code: taskCode,
          completed: nextValue,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSyncState("idle");
    } catch {
      setSyncState("offline");
    }
  };

  const warningsByTask = useMemo(() => {
    const map = new Map<string, GuideWarning>();
    for (const w of data?.warnings ?? []) {
      map.set(w.task_code, w);
    }
    return map;
  }, [data]);

  const missingSummary = useMemo(
    () =>
      data?.warnings_summary?.missing ??
      (data?.warnings ?? []).reduce((sum, w) => sum + (w.missing?.length ?? 0), 0),
    [data]
  );

  const unverifiedSummary = useMemo(
    () =>
      data?.warnings_summary?.unverified ??
      (data?.warnings ?? []).reduce(
        (sum, w) => sum + (w.unverified?.length ?? 0),
        0
      ),
    [data]
  );

  const completedCount = useMemo(
    () => (data?.tasks ?? []).filter((t) => doneMap[t.task_code]).length,
    [data, doneMap]
  );

  return (
    <main className="page">
      <header className="header">
        <div>
          <h1 style={{ margin: 0, fontSize: "24px" }}>
            {data?.stage.name ?? "S&F Progress Optimizer"}
          </h1>
          <p className="desc">
            Etap: {STAGE_CODE} · Ukończono: {completedCount}/{data?.tasks_count ?? 0} ·
            Brakujące fakty: {missingSummary} · Niezweryfikowane: {unverifiedSummary} ·
            Sync:{" "}
            {syncState === "saving"
              ? "zapisywanie..."
              : syncState === "offline"
              ? "lokalnie"
              : "SQLite"}
          </p>
        </div>

        <div className="controls">
          <div className="variants">
            {VARIANTS.map((v) => (
              <button
                key={v}
                type="button"
                onClick={() => setVariant(v)}
                className={variant === v ? "btn active" : "btn"}
              >
                {v.toUpperCase()}
              </button>
            ))}
          </div>

          <button type="button" onClick={toggleTheme} className="btn">
            {theme === "dark" ? "Jasny" : "Ciemny"}
          </button>
        </div>
      </header>

      {loading && <p className="desc">Ładowanie zadań...</p>}
      {error && (
        <div className="task-card error">Błąd pobierania API: {error}</div>
      )}

      <ul className="task-list">
        {(data?.tasks ?? []).map((task) => {
          const checked = Boolean(doneMap[task.task_code]);
          const warning = warningsByTask.get(task.task_code);
          const missingFacts = task.facts.filter((f) => f.status === "missing");
          const unverifiedFacts = task.facts.filter(
            (f) => f.status !== "confirmed" && f.status !== "missing"
          );

          return (
            <li
              key={task.id}
              className={checked ? "task-card done" : "task-card"}
            >
              <div className="task-row">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => void toggleTask(task.task_code)}
                  style={{
                    marginTop: "4px",
                    width: "16px",
                    height: "16px",
                    cursor: "pointer",
                  }}
                />
                <div style={{ flex: 1 }}>
                  <div className="task-meta">
                    <span style={{ fontWeight: 600 }}>{task.name}</span>
                    <span className="badge">{task.category}</span>
                    <span className="badge">P{task.priority}</span>
                    {warning && missingFacts.length > 0 && (
                      <span className="badge missing">
                        {missingFacts.length} brakując(e) fakt(y)
                      </span>
                    )}
                    {warning && unverifiedFacts.length > 0 && (
                      <span className="badge warn">
                        {unverifiedFacts.length} niezweryfikowan(e)
                      </span>
                    )}
                  </div>

                  <p className="desc">{task.description}</p>
                  <p className="rationale">{task.rationale}</p>

                  {missingFacts.length > 0 && (
                    <div className="facts missing">
                      Brakujące fakty: {missingFacts.map((f) => f.key).join(", ")}
                    </div>
                  )}
                  {unverifiedFacts.length > 0 && (
                    <div className="facts">
                      Niezweryfikowane:{" "}
                      {unverifiedFacts.map((f) => `${f.key} (${f.status})`).join(", ")}
                    </div>
                  )}
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </main>
  );
}