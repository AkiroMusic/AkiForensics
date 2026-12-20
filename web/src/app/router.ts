import { useEffect, useState } from "react";

export type Route =
  | { name: "cases" }
  | { name: "case"; caseId: string }
  | { name: "review"; caseId: string; taskId: string }
  | { name: "settings" };

export function parseHash(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "case" && parts[1]) {
    if (parts[2] === "review" && parts[3]) {
      return { name: "review", caseId: parts[1], taskId: parts[3] };
    }
    return { name: "case", caseId: parts[1] };
  }
  if (parts[0] === "settings") return { name: "settings" };
  return { name: "cases" };
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}

export function navigate(to: string): void {
  window.location.hash = to;
}
