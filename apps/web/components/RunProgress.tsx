import { CheckCircle2, Circle, CircleSlash, Loader2, XCircle } from "lucide-react";
import { useState } from "react";
import { useI18n } from "../lib/i18n";
import type { ChatMessage } from "../lib/types";

const icons = {
  running: Loader2, succeeded: CheckCircle2, failed: XCircle,
  waiting: Circle, skipped: CircleSlash, cancelled: CircleSlash,
};

const facets: Record<string,string> = {
  背景: "Background", 方法: "Methods", 创新: "Contributions", 数据集: "Datasets",
  参数量: "Parameters", 实验结果: "Results", 局限: "Limitations", 成本: "Cost", 结论: "Conclusions",
};

export function RunProgress({ message }: { message: ChatMessage }) {
  const { t, locale } = useI18n();
  const zh = locale === "zh";
  const [expanded, setExpanded] = useState<boolean>();
  const steps = message.steps || [];
  const research = steps.some(s => s.task?.index);
  const active = steps.filter(s => s.status === "running");
  const finished = steps.filter(s => s.status === "succeeded" || s.status === "failed").length;
  const failed = steps.filter(s => s.status === "failed").length;
  const gaps = Object.entries(message.missing || {}).filter(([, dims]) => dims.length);
  const count = message.evidenceCount ?? steps.find(s => s.name === "retrieve_passages" || s.name === "project_retrieval")?.count;
  const label = (step: typeof steps[number]) => t.stepLabels[step.task?.tool || step.name] || step.name;
  const dimension = (name: string) => zh ? name : facets[name] || name;
  const open = expanded ?? Boolean(message.paused || (research && message.pending));
  const source = message.planSource === "model" ? (zh ? "模型规划" : "Model plan")
    : message.planSource === "fallback" ? (zh ? "已切换至本地规划" : "Local fallback")
    : (zh ? "本地规划" : "Local plan");
  const title = message.planIntent === "document_summary" ? (zh ? "文档总结" : "Summary")
    : message.planIntent === "document_comparison" ? (zh ? "文档对比" : "Comparison")
    : (zh ? "研究计划" : "Research plan");
  const focus = message.focus;
  if (message.planning) return (
    <div className="run-progress planning" role="status">
      <Loader2 size={14} className="spin" />{zh ? "正在拆解任务并选择工具…" : "Planning tasks and selecting tools…"}
    </div>
  );
  return (
    <div className={"run-progress" + (research ? " research-plan" : "")}>
      {focus && <div className="run-focus" title={focus}>{t.followUpFocus} · {focus.length > 90 ? focus.slice(0,90) + "…" : focus}</div>}
      <details open={open}>
        <summary onClick={e => { e.preventDefault(); setExpanded(!open); }}>
          <span role="status">
            {research && <strong>{title}</strong>}
            {active.length > 1 ? (zh ? "并行检索 " + active.length + " 篇" : "Searching " + active.length + " documents")
              : active.length ? label(active[0]) : research ? source : t.runDetails}
          </span>
          <span className="run-count">{finished}/{steps.length}</span>
          {count !== undefined && <span>{t.passagesFound(count)}</span>}
          {gaps.length > 0 && !message.pending && <span className="plan-warning">{zh ? "部分维度缺证据" : "Evidence gaps"}</span>}
          {failed > 0 && <span className="plan-warning">{failed}{zh ? " 步失败" : " failed"}</span>}
          {active.length > 0 && <Loader2 size={12} className="spin" />}
          {research && <progress max={steps.length} value={finished} aria-label={title}/>}
        </summary>
        <div className="run-steps">
          {research && <div className="plan-dimensions">
            {message.pending && <small>{source}</small>}
            {message.dimensions?.map(name => <span key={name}>{dimension(name)}</span>)}
          </div>}
          {message.contextCount ? <span className="small-muted">{t.historyCount(message.contextCount)}</span> : null}
          {steps.map(step => {
            const Icon = icons[step.status];
            const task = step.task;
            const retry = task?.tool === "supplement_search";
            const extra = retry ? step.name.split(":")[1] + " · " + task.dimensions?.map(dimension).join(" / ") : "";
            return (
              <span className={"run-step " + step.status} key={step.name} data-tool={task?.tool}
                title={[task?.tool || step.name, task?.title, zh && step.detail].filter(Boolean).join(" · ")}>
                <Icon size={13} className={step.status === "running" ? "spin" : ""} />
                <span className="plan-task-label">
                  {task?.index && <b>D{task.index} · </b>}{label(step)}
                  {(task?.title || extra) && <span> · {task?.title || extra}</span>}
                </span>
                {step.questions !== undefined && <small>{step.questions}{zh ? " 个候选问题" : " questions"}</small>}
                {step.status === "skipped" && <small>{zh ? "已跳过" : "Skipped"}</small>}
                {step.status === "cancelled" && <small>{zh ? "已停止" : "Stopped"}</small>}
                {step.groups !== undefined && <small>{step.groups}{zh ? " 组同名指标" : " matched metrics"}
                  {step.mixedSplits && (zh ? " · 划分不同" : " · different splits")}</small>}
                {step.citationCount !== undefined && <small>{step.citationCount}{zh ? " 条引用" : " citations"}</small>}
                {step.count !== undefined && <small>{retry && "+"}{t.passagesFound(step.count)}</small>}
                {step.elapsedMs !== undefined && <small>{step.elapsedMs} ms</small>}
              </span>
            );
          })}
          {gaps.length > 0 && <div className="plan-gaps">
            <strong>{zh ? "暂未检索到原文" : "No matching passages yet"}</strong>
            {gaps.map(([doc,dims]) => <span key={doc}>{doc} · {dims.map(dimension).join(" / ")}</span>)}
          </div>}
        </div>
      </details>
    </div>
  );
}
