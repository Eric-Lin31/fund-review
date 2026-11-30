import { useRef, useState, type ChangeEvent, type FormEvent } from "react";

import { FundIdentity } from "../features/portfolio-input/FundIdentity";
import {
  CSV_TEMPLATE,
  FUND_CODE,
  FUND_LIMIT,
  parsePortfolioCsv,
  validatePortfolio,
  type InputMode,
  type PortfolioDraft,
} from "../features/portfolio-input/model";

type Row = { id: number; code: string; values: Record<InputMode, string> };
const percent = (ratio: number) => `${(ratio * 100).toFixed(2)}%`;
const TEMPLATE_NAME = { weights: "组合权重模板.csv", amounts: "组合金额模板.csv" };

function previousMonth() {
  const now = new Date();
  const prior = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  return `${prior.getFullYear()}-${String(prior.getMonth() + 1).padStart(2, "0")}`;
}

function FieldError({ id, message }: { id: string; message?: string }) {
  return message ? <p id={id} className="mt-1 text-xs text-red-700">{message}</p> : null;
}

export function PortfolioPage() {
  const [mode, setMode] = useState<InputMode>("weights");
  const [month, setMonth] = useState(previousMonth);
  const [cash, setCash] = useState("");
  const [rows, setRows] = useState<Row[]>([]);
  const [confirmed, setConfirmed] = useState<PortfolioDraft>();
  const [csv, setCsv] = useState<ReturnType<typeof parsePortfolioCsv>>();
  const [reading, setReading] = useState(false);
  const nextId = useRef(0);

  const parsed = validatePortfolio(rows.map(({ code, values }) => ({ code, value: values[mode] })), mode, cash, month);
  const valueLabel = mode === "weights" ? "期初权重（%）" : "投入金额（元）";

  function updateRows(next: Row[]) {
    setConfirmed(undefined);
    setRows(next);
  }

  function addRow() {
    if (rows.length < FUND_LIMIT) {
      updateRows([...rows, { id: nextId.current++, code: "", values: { weights: "", amounts: "" } }]);
    }
  }

  function editRow(id: number, field: "code" | "value", value: string) {
    updateRows(rows.map((row) => {
      if (row.id !== id) return row;
      return field === "code" ? { ...row, code: value }
        : { ...row, values: { ...row.values, [mode]: value } };
    }));
  }

  function readCsv(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (file.size > 128 * 1024) {
      setCsv({ rows: [], errors: ["CSV 大小不能超过 128 KB"] });
      return;
    }
    setCsv(undefined);
    setReading(true);
    const reader = new FileReader();
    reader.onload = () => {
      setCsv(parsePortfolioCsv(String(reader.result ?? "")));
      setReading(false);
    };
    reader.onerror = () => {
      setCsv({ rows: [], errors: ["无法读取 CSV，请重新选择文件"] });
      setReading(false);
    };
    reader.readAsText(file);
  }

  function applyCsv() {
    if (!csv?.mode || csv.errors.length) return;
    const importedMode = csv.mode;
    setMode(importedMode);
    setCash("");
    updateRows(csv.rows.map(({ code, value }) => ({
      id: nextId.current++,
      code,
      values: { weights: "", amounts: "", [importedMode]: value },
    })));
    setCsv(undefined);
  }

  function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (parsed.draft) setConfirmed(parsed.draft);
  }

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-semibold text-ink-900">组合分析</h1>
        <p className="mt-1 text-sm text-ink-500">设置回顾月份与期初持仓，核对多只基金在组合中的比重。</p>
      </header>

      <section className="card space-y-3" aria-labelledby="csv-heading">
        <h2 id="csv-heading" className="font-semibold text-ink-900">导入 CSV</h2>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <input type="file" accept=".csv,text/csv" aria-label="导入基金 CSV" disabled={reading} onChange={readCsv} />
          {(Object.keys(CSV_TEMPLATE) as InputMode[]).map((key) => (
            <a key={key} className="underline" download={TEMPLATE_NAME[key]}
              href={`data:text/csv;charset=utf-8,${encodeURIComponent("\uFEFF" + CSV_TEMPLATE[key])}`}>
              下载{key === "weights" ? "权重" : "金额"}模板
            </a>
          ))}
        </div>
        <p className="text-xs text-ink-500">权重列填百分数，例如 40 表示 40%。基金代码请保留前导零。</p>
        {reading && <p role="status" className="text-sm">正在读取 CSV…</p>}
        {csv && (csv.errors.length > 0 ? (
          <div role="alert" className="text-sm text-red-700">
            <p>导入未应用。请修正以下内容后重新选择文件。</p>
            <ul className="mt-1 list-disc pl-5">{csv.errors.map((error) => <li key={error}>{error}</li>)}</ul>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <p role="status">已读取 {csv.rows.length} 只基金。应用后会替换当前输入。</p>
            <button type="button" className="btn" onClick={applyCsv}>应用 CSV</button>
          </div>
        ))}
      </section>

      <form className="card space-y-4" noValidate onSubmit={confirm}>
        <div className="flex flex-wrap items-end gap-4">
          <label className="flex flex-col gap-1 text-sm">
            回顾月份
            <input type="month" className="input" value={month} required
              aria-invalid={Boolean(parsed.monthError)}
              aria-describedby={parsed.monthError ? "portfolio-month-error" : undefined}
              onChange={(event) => { setMonth(event.target.value); setConfirmed(undefined); }} />
            <FieldError id="portfolio-month-error" message={parsed.monthError} />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            输入方式
            <select className="input" value={mode} onChange={(event) => {
              setMode(event.target.value as InputMode);
              setConfirmed(undefined);
            }}>
              <option value="weights">期初权重（%）</option>
              <option value="amounts">投入金额（元）</option>
            </select>
          </label>
          {mode === "amounts" && (
            <label className="flex flex-col gap-1 text-sm">
              期初现金（元，可选）
              <input className="input w-40" inputMode="decimal" placeholder="默认 0" value={cash}
                aria-invalid={Boolean(parsed.cashError)}
                aria-describedby={parsed.cashError ? "portfolio-cash-error" : undefined}
                onChange={(event) => { setCash(event.target.value); setConfirmed(undefined); }} />
              <FieldError id="portfolio-cash-error" message={parsed.cashError} />
            </label>
          )}
        </div>

        <p className="text-xs text-ink-500">
          {mode === "weights" ? "未分配的部分计为现金。" : "单只基金权重 = 投入金额 ÷（全部基金投入 + 期初现金）。0 元的基金不计入组合。"}
        </p>
        {!rows.length && <p className="rounded-lg bg-ink-100 p-3 text-sm">还没有基金。可以逐只添加，也可以使用上方 CSV 导入。</p>}
        {rows.map((row, index) => {
          const errors = parsed.rowErrors[index];
          const code = row.code.trim();
          const codeError = row.code ? errors.code : undefined;
          const amountError = row.values[mode] ? errors.value : undefined;
          const weight = !errors.code && !errors.value ? parsed.weights[code] : undefined;
          return (
            <div key={row.id} className="flex flex-wrap items-start gap-x-4 gap-y-2 border-t border-ink-100 pt-3">
              <div className="min-w-[10rem] max-w-full">
                <label className="flex flex-col gap-1 text-sm">
                  基金代码 {index + 1}
                  <input className="input w-40 font-mono" inputMode="numeric" value={row.code} placeholder="例如 110022"
                    aria-invalid={Boolean(codeError)} aria-describedby={codeError ? `portfolio-code-${row.id}` : undefined}
                    onChange={(event) => editRow(row.id, "code", event.target.value)} />
                </label>
                <FieldError id={`portfolio-code-${row.id}`} message={codeError} />
                <FundIdentity code={FUND_CODE.test(code) && !errors.duplicate ? code : undefined} />
              </div>
              <div>
                <label className="flex flex-col gap-1 text-sm">
                  {valueLabel} {index + 1}
                  <input className="input w-36" inputMode="decimal" value={row.values[mode]}
                    aria-invalid={Boolean(amountError)} aria-describedby={amountError ? `portfolio-value-${row.id}` : undefined}
                    onChange={(event) => editRow(row.id, "value", event.target.value)} />
                </label>
                <FieldError id={`portfolio-value-${row.id}`} message={amountError} />
                {mode === "amounts" && weight !== undefined && Number.isFinite(weight) && (
                  <p className="mt-1 text-xs text-ink-500">换算权重 {percent(weight)}</p>
                )}
              </div>
              <button type="button" className="mt-6 text-sm underline" onClick={() => updateRows(rows.filter((item) => item.id !== row.id))}>
                移除基金 {index + 1}
              </button>
            </div>
          );
        })}

        <div className="flex flex-wrap items-center gap-3">
          <button type="button" className="input" disabled={rows.length >= FUND_LIMIT} onClick={addRow}>添加基金</button>
          {parsed.rowErrors.some((error) => error.duplicate) && (
            <button type="button" className="input" onClick={() => updateRows(rows.filter((_, index) => !parsed.rowErrors[index].duplicate))}>
              去重，保留每个代码的第一条
            </button>
          )}
          <span className="text-xs text-ink-500">{rows.length} / {FUND_LIMIT} 只</span>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-ink-100 pt-3">
          <div aria-live="polite" className="text-sm">
            {mode === "weights" && <p>已校验权重合计 {percent(parsed.sum / 100)}</p>}
            {mode === "amounts" && <p>基金投入合计 {parsed.sum.toLocaleString("zh-CN")} 元</p>}
            {parsed.draft && <p className="text-ink-500">现金权重 {percent(parsed.cashWeight)}</p>}
            {rows.length > 0 && parsed.totalError && <p className="text-red-700">{parsed.totalError}</p>}
            {rows.some(({ code, values }) => !code.trim() || !values[mode].trim()) && <p className="text-ink-500">请补齐基金代码和{valueLabel}。</p>}
          </div>
          <button type="submit" className="btn" disabled={!parsed.draft}>确认组合配置</button>
        </div>
      </form>

      {confirmed && (
        <section className="card" role="status">
          <h2 className="font-semibold text-ink-900">组合配置已确认</h2>
          <p className="my-1 text-sm text-ink-500">{confirmed.month} · 当前页面会话</p>
          <dl className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
            {Object.entries(parsed.weights).map(([code, weight]) => (
              <div key={code}><dt className="text-ink-500">{code}</dt><dd>{percent(weight)}</dd></div>
            ))}
            <div><dt className="text-ink-500">现金</dt><dd>{percent(parsed.cashWeight)}</dd></div>
          </dl>
        </section>
      )}
    </div>
  );
}
