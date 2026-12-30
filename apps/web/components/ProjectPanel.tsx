import { BookOpen, FolderPlus, Plus } from "lucide-react";
import { useState } from "react";
import { useI18n } from "../lib/i18n";
import type { Projects } from "../lib/useProjects";

export function ProjectPanel({ workspace, preview }: {
  workspace: Projects;
  preview: (id: string) => void;
}) {
  const { locale } = useI18n();
  const zh = locale === "zh";
  const { project, projects, documents, library, ids, setIds, busy } = workspace;
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const available = library.filter(d => !documents.some(doc => doc.id === d.id) && d.parse_status === "ready");
  return (
    <section className="rail-section project-panel">
      <div className="rail-shelf-header">
        <label className="section-title" htmlFor="research-project">{zh ? "研究项目" : "Research project"}</label>
        <button type="button" className="rail-micro-toggle create-project" disabled={busy}
          onClick={() => setCreating(!creating)}>
          <FolderPlus size={14} /> {zh ? "新建项目" : "New project"}
        </button>
      </div>
      <select id="research-project" className="select" disabled={busy} value={project?.id || ""}
        onChange={e => void workspace.open(projects.find(p => p.id === e.target.value) || null)}>
        <option value="">{zh ? "单文档问答" : "Single document"}</option>
        {projects.map(p => <option value={p.id} key={p.id}>{p.name}</option>)}
      </select>
      {creating && <form className="project-create" onSubmit={e => {
        e.preventDefault();
        if (!name.trim()) return;
        void workspace.create(name);
        setCreating(false);
        setName("");
      }}>
        <input className="field" placeholder={zh ? "项目名称" : "Project name"} maxLength={100}
          value={name} onChange={e => setName(e.target.value)} autoFocus />
        <button className="primary-button" disabled={busy || !name.trim()}>{zh ? "创建" : "Create"}</button>
      </form>}
      {project && <>
        <div className="rail-shelf-header">
          <span className="small-muted">{zh ? "按勾选顺序编号" : "Numbered in selection order"}</span>
          <button type="button" className="rail-micro-toggle" disabled={busy || !documents.length}
            onClick={() => setIds(ids.length ? [] : documents.filter(d => d.parse_status === "ready").slice(0, 12).map(d => d.id))}>
            {ids.length ? (zh ? "清空" : "Clear") : (zh ? "选前 12 篇" : "Select up to 12")}
          </button>
        </div>
        {busy && <div className="small-muted" role="status">{zh ? "正在更新文档…" : "Updating documents…"}</div>}
        <div className="project-list">
          {documents.map(doc => {
            const index = ids.indexOf(doc.id);
            return <div key={doc.id} className="project-entry">
              <label title={doc.title}>
                <input type="checkbox" checked={index >= 0} disabled={busy || doc.parse_status !== "ready" || (index < 0 && ids.length >= 12)}
                  onChange={() => setIds(index < 0 ? [...ids, doc.id] : ids.filter(i => i !== doc.id))} />
                {index >= 0 && <b>D{index + 1}</b>}<span>{doc.title}</span>
              </label>
              <button type="button" className="ghost-button" title={zh ? "预览原文" : "Preview source"} onClick={() => preview(doc.id)}><BookOpen size={14}/></button>
            </div>;
          })}
        </div>
        {available.length > 0 && <details open={!documents.length} className="project-available">
          <summary>{zh ? "从文档库加入" : "Add from library"} · {available.length}</summary>
          <div className="project-list">{available.map(doc =>
            <button key={doc.id} className="ghost-button add-project-document" title={doc.title}
              disabled={busy} onClick={() => void workspace.include(doc)}>
              <Plus size={14}/><span>{doc.title}</span>
            </button>)}</div>
        </details>}
        <span className="small-muted">{zh ? "可批量上传，每轮最多选 12 篇" : "Upload multiple files. Select up to 12 per turn."}</span>
      </>}
    </section>
  );
}
