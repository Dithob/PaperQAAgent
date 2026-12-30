import { useEffect, useEffectEvent, useRef, useState } from "react";
import { addDocuments, createProject, listDocuments, listProjects, uploadPaper } from "./api";
import type { PaperDetail, ProjectDocument, ResearchProject } from "./types";

const KEY = "purper.activeProject";

export function useProjects(onError: (message: string, tone: "error") => void, resetReader: () => void) {
  const [projects, setProjects] = useState<ResearchProject[]>([]);
  const [project, setProject] = useState<ResearchProject | null>(null);
  const [documents, setDocuments] = useState<ProjectDocument[]>([]);
  const [library, setLibrary] = useState<ProjectDocument[]>([]);
  const [ids, setIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const sequence = useRef(0);
  const files = useRef(new Map<string, File>());

  function report(error: unknown) {
    onError(error instanceof Error ? error.message : String(error), "error");
  }

  async function open(next: ResearchProject | null) {
    const ticket = ++sequence.current;
    setBusy(true);
    try {
      const [members, all] = next ? await Promise.all([listDocuments(next.id), listDocuments()]) : [[], []];
      if (ticket !== sequence.current) return;
      resetReader();
      setDocuments(members);
      setLibrary(all);
      setIds(members.filter(d => d.parse_status === "ready").slice(0, 12).map(d => d.id));
      setProject(next);
      try {
        if (next) window.sessionStorage.removeItem("purper.paper");
        window.sessionStorage.setItem(KEY, next?.id || "");
        window.localStorage.setItem(KEY, next?.id || "");
      } catch { /* optional preference */ }
    } catch (error) {
      if (ticket === sequence.current) report(error);
    } finally {
      if (ticket === sequence.current) setBusy(false);
    }
  }

  const restore = useEffectEvent((items: ResearchProject[]) => {
    setProjects(items);
    let saved = "";
    try { saved = window.sessionStorage.getItem(KEY) ?? window.localStorage.getItem(KEY) ?? ""; } catch { return; }
    const active = items.find(p => p.id === saved);
    if (active) void open(active);
  });

  const reportInitialFailure = useEffectEvent(report);
  useEffect(() => {
    let disposed = false;
    const ticket = ++sequence.current;
    listProjects().then((items) => {
      if (!disposed && ticket === sequence.current) restore(items);
    }).catch(error => {
      if (!disposed) reportInitialFailure(error);
    });
    return () => { disposed = true; };
  }, []);

  async function create(name: string) {
    if (!name.trim() || busy) return;
    setBusy(true);
    try {
      const next = await createProject(name.trim());
      setProjects(old => [next, ...old]);
      await open(next);
    } catch (error) {
      setBusy(false);
      report(error);
    }
  }

  async function include(doc: ProjectDocument | PaperDetail) {
    if (!project || busy) return;
    const ticket = sequence.current;
    setBusy(true);
    try {
      const updated = await addDocuments(project.id, [doc.id]);
      if (ticket !== sequence.current) return;
      setDocuments(updated);
      if (doc.parse_status === "ready") {
        setIds(old => old.includes(doc.id) || old.length >= 12 ? old : [...old, doc.id]);
      }
    } catch (error) {
      report(error);
    } finally {
      if (ticket === sequence.current) setBusy(false);
    }
  }

  async function uploadBatch(batch: File[], zh: boolean) {
    if (!project || busy || !batch.length) return;
    const ticket = sequence.current;
    const uploaded: string[] = [];
    const failed: string[] = [];
    setBusy(true);
    try {
      for (const file of batch) {
        const form = new FormData();
        form.set("file", file);
        form.set("parse_immediately", "true");
        try {
          const doc = await uploadPaper(form);
          if (ticket !== sequence.current) return;
          files.current.set(doc.id, file);
          uploaded.push(doc.id);
        } catch { failed.push(file.name); }
      }
      if (uploaded.length) {
        const updated = await addDocuments(project.id, uploaded);
        if (ticket !== sequence.current) return;
        setDocuments(updated);
        setIds(old => [...new Set([...old, ...uploaded])].slice(0, 12));
      }
      if (failed.length) onError((zh ? "未能上传 " : "Failed to upload ") + failed.join(", "), "error");
    } catch (error) {
      report(error);
    } finally {
      if (ticket === sequence.current) setBusy(false);
    }
  }

  const selected = ids.flatMap(id => documents.filter(d => d.id === id));
  return { projects, project, documents, library, selected, ids, busy, open, create, include, setIds, uploadBatch, files };
}

export type Projects = ReturnType<typeof useProjects>;
