"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";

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

interface StageSummary {
  id: string;
  code: string;
  name: string;
  min_level: number;
  max_level: number;
  sort_order?: number;
  next_stage_id?: string | null;
  status: string;
}

interface GuideResponse {
  stage: StageSummary;
  stages?: StageSummary[];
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

interface ProfileItem {
  id: string;
  server: string;
  name: string;
  class_id?: string | null;
  class_code?: string | null;
  created_at: string;
}

interface ProfilesResponse {
  profiles: ProfileItem[];
}

const API_BASE = "http://127.0.0.1:8000";
const DEFAULT_STAGE_CODE = "stage_01_10";
const DEFAULT_PROFILE_ID = "default";
const VARIANTS: Variant[] = ["eco", "f2p", "premium"];
const THEME_KEY = "sf_theme";
const PROFILE_KEY = "sf_profile_id";

export default function HomePage() {
  const [stageCode, setStageCode] = useState<string>(DEFAULT_STAGE_CODE);
  const [stages, setStages] = useState<StageSummary[]>([]);
  const [variant, setVariant] = useState<Variant>("eco");
  const [theme, setTheme] = useState<Theme>("dark");
  const [profileId, setProfileId] = useState<string>(DEFAULT_PROFILE_ID);
  const [profiles, setProfiles] = useState<ProfileItem[]>([]);
  const [newServer, setNewServer] = useState("");
  const [newName, setNewName] = useState("");
  const [newClass, setNewClass] = useState("");
  const [profileError, setProfileError] = useState<string | null>(null);
  const [profileBusy, setProfileBusy] = useState(false);

  const [data, setData] = useState<GuideResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [doneMap, setDoneMap] = useState<Record<string, boolean>>({});
  const [syncState, setSyncState] = useState<"idle" | "saving" | "offline">("idle");

  const storageKey = `sf_progress_${profileId}_${stageCode}_${variant}`;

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

    try {
      const savedProfile = localStorage.getItem(PROFILE_KEY);
      if (savedProfile && savedProfile.trim()) {
        setProfileId(savedProfile);
      }
    } catch {
      // ignoruj błędy storage
    }
  }, []);

  const loadProfiles = async () => {
    try {
      const res = await fetch(`${API_BASE}/profiles`);
      if (!res.ok) return;
      const json = (await res.json()) as ProfilesResponse;
      setProfiles(json.profiles ?? []);
    } catch {
      // offline fallback: zostaw bieżącą listę
    }
  };

  useEffect(() => {
    void loadProfiles();
  }, []);

  const selectProfile = (nextId: string) => {
    setProfileId(nextId);
    setProfileError(null);
    try {
      localStorage.setItem(PROFILE_KEY, nextId);
    } catch {
      // ignoruj błędy storage
    }
  };

  const handleCreateProfile = async (e: FormEvent) => {
    e.preventDefault();
    const server = newServer.trim();
    const name = newName.trim();
    const classCode = newClass.trim();
    if (!server || !name) {
      setProfileError("Podaj serwer i nazwę postaci.");
      return;
    }

    setProfileBusy(true);
    setProfileError(null);
    try {
      const res = await fetch(`${API_BASE}/profiles`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          server,
          name,
          class: classCode || null,
        }),
      });
      if (!res.ok) {
        const errBody = (await res.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(errBody?.detail ?? `HTTP ${res.status}`);
      }
      const created = (await res.json()) as ProfileItem;
      setProfiles((prev) => [...prev, created]);
      setNewServer("");
      setNewName("");
      setNewClass("");
      selectProfile(created.id);
    } catch (err) {
      setProfileError(err instanceof Error ? err.message : "Błąd tworzenia profilu.");
    } finally {
      setProfileBusy(false);
    }
  };

  const handleResetProgress = async () => {
    const confirmed = window.confirm(
      `Zresetować postęp profilu "${profileId}" dla wariantu ${variant.toUpperCase()}?`
    );
    if (!confirmed) return;

    setSyncState("saving");
    try {
      const res = await fetch(
        `${API_BASE}/progress?profile_id=${encodeURIComponent(profileId)}&variant=${variant}`,
        { method: "DELETE" }
      );
      if (res.status === 404) {
        // Profil nie istnieje jeszcze w bazie — wyczyść lokalnie
        setDoneMap({});
        try {
          localStorage.removeItem(storageKey);
        } catch {
          // ignoruj błędy storage
        }
        setSyncState("idle");
        return;
      }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setDoneMap({});
      try {
        localStorage.removeItem(storageKey);
      } catch {
        // ignoruj błędy storage
      }
      setSyncState("idle");
    } catch {
      setDoneMap({});
      try {
        localStorage.removeItem(storageKey);
      } catch {
        // ignoruj błędy storage
      }
      setSyncState("offline");
    }
  };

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
      fetch(
        `${API_BASE}/guides?stage=${encodeURIComponent(stageCode)}&variant=${variant}`
      ).then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<GuideResponse>;
      }),
      fetch(
        `${API_BASE}/progress?stage_code=${encodeURIComponent(stageCode)}&variant=${variant}&profile_id=${encodeURIComponent(profileId)}`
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
        if (guideJson.stages && guideJson.stages.length > 0) {
          setStages(guideJson.stages);
        }

        if (progressJson) {
          const merged: Record<string, boolean> = {};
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
  }, [stageCode, variant, profileId, storageKey]);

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
          profile_id: profileId,
          stage_code: stageCode,
          variant,
          task_code: taskCode,
          completed: nextValue,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSyncState("idle");
      void loadProfiles();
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

  const profileOptions = useMemo(() => {
    const hasCurrent = profiles.some((p) => p.id === profileId);
    if (hasCurrent) return profiles;
    return [
      {
        id: profileId,
        server: "local",
        name: profileId,
        created_at: "",
      },
      ...profiles,
    ];
  }, [profiles, profileId]);

  return (
    <main className="page">
      <header className="header">
        <div>
          <h1 style={{ margin: 0, fontSize: "24px" }}>
            {data?.stage.name ?? "S&F Progress Optimizer"}
          </h1>
          <p className="desc">
            Etap: {stageCode} · Ukończono: {completedCount}/{data?.tasks_count ?? 0} ·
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
          {stages.length > 0 && (
            <select
              aria-label="Wybierz etap"
              className="select"
              value={stageCode}
              onChange={(e) => setStageCode(e.target.value)}
            >
              {stages.map((st) => (
                <option key={st.code} value={st.code}>
                  {st.name}
                </option>
              ))}
            </select>
          )}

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

      <section className="profile-bar">
        <div className="profile-group">
          <label htmlFor="profile-select" className="desc">
            Profil:
          </label>
          <select
            id="profile-select"
            className="select"
            value={profileId}
            onChange={(e) => selectProfile(e.target.value)}
          >
            {profileOptions.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.server})
                {p.class_code ? ` · ${p.class_code}` : ""}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn danger"
            onClick={() => void handleResetProgress()}
          >
            Resetuj postęp
          </button>
        </div>

        <form className="profile-group" onSubmit={(e) => void handleCreateProfile(e)}>
          <input
            type="text"
            className="input"
            placeholder="Serwer (np. s1.sfgame.pl)"
            value={newServer}
            onChange={(e) => setNewServer(e.target.value)}
          />
          <input
            type="text"
            className="input"
            placeholder="Nazwa postaci"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
          />
          <input
            type="text"
            className="input"
            placeholder="Klasa (opcjonalnie)"
            value={newClass}
            onChange={(e) => setNewClass(e.target.value)}
          />
          <button type="submit" className="btn" disabled={profileBusy}>
            Dodaj profil
          </button>
        </form>
      </section>

      {profileError && (
        <div className="task-card error" style={{ marginBottom: "16px" }}>
          {profileError}
        </div>
      )}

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
