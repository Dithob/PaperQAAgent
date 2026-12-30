"use client";

import { FormattedAnswer } from "./FormattedAnswer";
import { Brain, Plus, X } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { createMemory, deleteMemory, listAgentMessages, listMemories, updateMemory } from "../lib/api";
import { useI18n } from "../lib/i18n";
import type { Citation, ChatMessage, MemoryCategory, MemoryDraft, MemoryItem, MemoryScope, MemorySourceRef } from "../lib/types";

const preference = "purper.memory.enabled";
function subscribe(listener: () => void) {
  window.addEventListener("storage", listener);
  window.addEventListener(preference, listener);
  return () => {
    window.removeEventListener("storage", listener);
    window.removeEventListener(preference, listener);
  };
}
let fallback = true;
function readPreference() {
  try { return localStorage.getItem(preference) !== "false"; }
  catch { return fallback; }
}

export function useMemoryEnabled() {
  return useSyncExternalStore(subscribe, readPreference, () => true);
}

function setEnabled(value: boolean) {
  fallback = value;
  try { localStorage.setItem(preference, String(value)); } catch { /* Private browsing */ }
  window.dispatchEvent(new Event(preference));
}

type Props = {
  local: MemoryScope;
  source?: MemorySourceRef;
  name?: string;
  close: () => void;
  reveal: (citation: Citation) => void;
};

export function MemoryPanel({ local, source, name, close, reveal }: Props) {
  const { locale } = useI18n();
  const zh = locale === "zh";
  const enabled = useMemoryEnabled();
  const dialog = useRef<HTMLDialogElement>(null);
  const hasLocal = Boolean(local.project_id || local.paper_id);
  const [personal, setPersonal] = useState(!hasLocal);
  const [initialSource, setInitialSource] = useState(source);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog className="memory-panel" ref={dialog} aria-labelledby="memory-title" onClose={close}>
      <header>
        <h2 id="memory-title"><Brain size={19}/>{zh ? "长期记忆" : "Long-term memory"}</h2>
        <button type="button" className="ghost-button memory-close" aria-label={zh ? "关闭" : "Close"}
          onClick={() => dialog.current?.close()}><X size={18}/></button>
      </header>
      <label className="memory-toggle">
        <input type="checkbox" checked={enabled} onChange={e => setEnabled(e.target.checked)} />
        {zh ? "在此浏览器的对话中使用和记录记忆" : "Use and record memories in chats on this browser"}
      </label>
      <p>{zh ? "已生效的记忆可能随问题发送给所选模型。关闭后仍可手动管理，删除记忆会保留原对话。" :
        "Active memories may be sent to your chosen model. You can still manage memories when off. Deleting a memory keeps the original chat."}</p>
      <nav>
        {hasLocal && <button disabled={busy} aria-pressed={!personal} onClick={() => setPersonal(false)}>
          {local.project_id ? (zh ? "当前项目" : "Project") : (zh ? "当前文档" : "Document")}
        </button>}
        <button disabled={busy} aria-pressed={personal} onClick={() => { setInitialSource(undefined); setPersonal(true); }}>
          {zh ? "个人 · 跨项目" : "Personal · shared"}
        </button>
      </nav>
      <p className="memory-scope">{personal
        ? (zh ? "这里的记忆会用于所有项目和单文档对话。" : "These memories apply across all projects and documents.")
        : (zh ? "仅用于 " : "Only used in ") + name}</p>
      <MemoryList key={personal ? "personal" : "local"} scope={personal ? {} : local}
        source={personal ? undefined : initialSource} busy={busy} setBusy={setBusy} reveal={citation => { close(); reveal(citation); }}/>
    </dialog>
  );
}

function MemoryList({ scope, source, busy, setBusy, reveal }: {
  source?: MemorySourceRef;
  scope: MemoryScope;
  busy: boolean;
  setBusy: (value: boolean) => void;
  reveal: Props["reveal"];
}) {
  const { locale } = useI18n();
  const zh = locale === "zh";
  const labels = {
    research_direction: zh ? "研究方向" : "Research focus",
    technical_preference: zh ? "技术偏好" : "Technical preference",
    research_history: zh ? "研究记录" : "Research history",
  };
  const statuses = {
    active: zh ? "已生效" : "Active", candidate: zh ? "待确认" : "Pending",
    superseded: zh ? "已替换" : "Replaced",
  };
  const [items, setItems] = useState<MemoryItem[]>();
  const [draft, setDraft] = useState<(MemoryDraft & { id?: string; source?: MemorySourceRef }) | null>(
    source ? { category: "research_history", content: "", source } : null
  );
  const [removing, setRemoving] = useState("");
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const { project_id, paper_id } = scope;
  useEffect(() => {
    let current = true;
    listMemories({ project_id, paper_id }).then(data => {
      if (current) setItems(data);
    }).catch(err => { if (current) setError(err.message); });
    return () => { current = false; };
  }, [project_id, paper_id]);

  async function change(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
      setRemoving("");
      setDraft(null);
      setFilter("");
      setItems(await listMemories(scope));
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  }

  const visible = items?.filter(m => (labels[m.category] + m.content).toLowerCase().includes(filter.trim().toLowerCase()))
    .sort((a,b) => Number(b.status === "candidate") - Number(a.status === "candidate"));
  return <>
    <div className="memory-tools">
      <input type="search" className="field" aria-label={zh ? "搜索记忆" : "Search memories"} value={filter} placeholder={zh ? "搜索记忆" : "Search memories"}
        onChange={e => setFilter(e.target.value)} />
      <button className="secondary-button" disabled={busy || !!draft} onClick={() => {
        setRemoving(""); setDraft({ category: "technical_preference", content: "" });
      }}><Plus size={14}/>{zh ? "新增记忆" : "Add memory"}</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {draft && <form className="memory-editor" onSubmit={e => {
      e.preventDefault();
      const { id, source: ref, ...data } = draft;
      void change(() => id ? updateMemory(scope, id, data) : createMemory(scope, data, ref));
    }}>
      {draft.source && <p>{zh ? "写下你的研究笔记。本条记忆将关联刚才的回答及其引用。" :
        "Write a note to link to this answer and its citations."}</p>}
      <select className="select" aria-label={zh ? "类别" : "Category"} value={draft.category}
        onChange={e => setDraft({ ...draft, category: e.target.value as MemoryCategory })}>
        {Object.entries(labels).map(([key,label]) => <option key={key} value={key}>{label}</option>)}
      </select>
      <textarea className="textarea" aria-label={zh ? "记忆内容" : "Memory content"} required maxLength={800}
        rows={3} value={draft.content} onChange={e => setDraft({ ...draft, content: e.target.value })} />
      {draft.category === "research_direction" && <p>{zh ? "同一范围只使用最新生效的研究方向，旧方向可以恢复。" : "One focus applies per scope. You can restore a previous focus."}</p>}
      <div className="memory-actions">
        <button type="button" className="ghost-button" disabled={busy} onClick={() => setDraft(null)}>{zh ? "取消" : "Cancel"}</button>
        <button className="primary-button" disabled={busy || !draft.content.trim()}>{zh ? "保存" : "Save"}</button>
      </div>
    </form>}
    <div className="memory-list" aria-busy={busy}>
      {!visible && !error && <p>{zh ? "正在读取…" : "Loading…"}</p>}
      {visible?.length === 0 && <p>{filter ? (zh ? "没有匹配的记忆" : "No matches") :
        (zh ? "暂无记忆。可以新增一条，也可以在对话中说「记住我偏好使用 PyTorch」。" : "No memories yet. Try “Remember I prefer PyTorch” in chat.")}</p>}
      {visible?.map(item => (
        <section key={item.id} data-status={item.status}>
          <div className="memory-meta">
            <strong>{labels[item.category]}</strong><span>{statuses[item.status]}</span>
            <time>{new Date(item.updated_at).toLocaleDateString(zh ? "zh-CN" : "en")}</time>
          </div>
          <div className="memory-content">{item.content}</div>
          {item.source_session_id && item.source_message_id &&
            <MemorySource item={item} scope={scope} reveal={reveal}/>}
          {!draft && <div className="memory-actions">
            {removing === item.id ? <>
              <span>{zh ? "永久删除这条记忆？" : "Permanently delete this memory?"}</span>
              <button className="ghost-button" disabled={busy} onClick={() => setRemoving("")}>{zh ? "取消" : "Cancel"}</button>
              <button className="danger-button" disabled={busy} onClick={() => change(() => deleteMemory(scope, item.id))}>{zh ? "确认删除" : "Confirm delete"}</button>
            </> : <>
              {item.status !== "active" && <button className="secondary-button" disabled={busy}
                onClick={() => change(() => updateMemory(scope, item.id, { status: "active" }))}>
                {item.status === "candidate" ? (zh ? "确认使用" : "Confirm") : (zh ? "恢复" : "Restore")}
              </button>}
              <button className="ghost-button" disabled={busy} onClick={() => {
                setRemoving(""); setDraft({ id: item.id, category: item.category, content: item.content });
              }}>{zh ? "修改" : "Edit"}</button>
              <button className="ghost-button" disabled={busy} onClick={() => setRemoving(item.id)}>{zh ? "删除" : "Delete"}</button>
            </>}
          </div>}
        </section>
      ))}
    </div>
  </>;
}

function MemorySource({ item, scope, reveal }: { item: MemoryItem; scope: MemoryScope; reveal: Props["reveal"] }) {
  const zh = useI18n().locale === "zh";
  const [source, setSource] = useState<ChatMessage | null>();
  const [open, setOpen] = useState(false);
  async function toggle() {
    setOpen(!open);
    const id = scope.project_id || scope.paper_id;
    if (open || source || !id || !item.source_session_id) return;
    try {
      const history = await listAgentMessages(item.source_session_id, id, Boolean(scope.project_id));
      setSource(history.find(m => m.id === item.source_message_id) || null);
    } catch { setSource(null); }
  }
  return <div className="memory-source">
    <button aria-expanded={open} onClick={toggle}>{open ? (zh ? "收起来源" : "Hide source") : (zh ? "查看来源" : "View source")}
      {item.evidence_ids.length > 0 && " · " + item.evidence_ids.length + (zh ? " 条引用" : " citations")}
    </button>
    {open && <div className="memory-excerpt">
      {source?.role === "assistant"
        ? <FormattedAnswer text={source.content} citations={source.citations ?? []} onCitationSelected={reveal}/>
        : <p>{source === undefined ? "…" : source?.content || (zh ? "来源不可用" : "Source unavailable")}</p>}
      {source?.citations?.map((c, i) => <button key={i} onClick={() => reveal(c)}>
        {c.document_title || (zh ? "原文" : "Source")} · {c.locator?.label || "p." + c.page_number}
      </button>)}
    </div>}
  </div>;
}
