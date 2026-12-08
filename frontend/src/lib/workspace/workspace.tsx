"use client";

import * as React from "react";

const STORAGE_KEY = "threads_console_workspace_brand";

interface WorkspaceContextValue {
  activeBrandId: string;
  setActiveBrandId: (brandId: string) => void;
}

const WorkspaceContext = React.createContext<WorkspaceContextValue>({
  activeBrandId: "",
  setActiveBrandId: () => {},
});

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [activeBrandId, setActiveBrandIdState] = React.useState("");

  React.useEffect(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved) setActiveBrandIdState(saved);
    } catch {
      // ignore
    }
  }, []);

  const setActiveBrandId = React.useCallback((brandId: string) => {
    setActiveBrandIdState(brandId);
    try {
      window.localStorage.setItem(STORAGE_KEY, brandId);
    } catch {
      // ignore
    }
  }, []);

  const value = React.useMemo(
    () => ({ activeBrandId, setActiveBrandId }),
    [activeBrandId, setActiveBrandId],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace() {
  return React.useContext(WorkspaceContext);
}
