export type InputMode = "weights" | "amounts";
export type FundInput = { code: string; value: string };
export type PortfolioDraft =
  | { month: string; weights: Record<string, number> }
  | { month: string; amounts: Record<string, number>; cash: number };

export const FUND_LIMIT = 20;
export const FUND_CODE = /^[0-9]{6}$/;
const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;

function readNumber(raw: string): number | null {
  const value = raw.trim();
  if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(value)) return null;
  const result = Number(value);
  return Number.isFinite(result) ? result : null;
}

function valueError(raw: string, mode: InputMode): string | undefined {
  const value = readNumber(raw);
  const label = mode === "weights" ? "权重" : "投入金额";
  if (value === null) return `请输入有效的${label}`;
  if (value < 0) return `${label}不能为负数`;
  if (mode === "weights" && value > 100) return "单只基金权重不能超过 100%";
}

export function validatePortfolio(
  rows: readonly FundInput[],
  mode: InputMode,
  cashInput: string,
  month: string,
) {
  const used = new Set<string>();
  const values: Record<string, number> = {};
  const rowErrors = rows.map(({ code: rawCode, value }) => {
    const code = rawCode.trim();
    const duplicate = FUND_CODE.test(code) && used.has(code);
    const codeError = !FUND_CODE.test(code) ? "基金代码应为 6 位数字"
      : duplicate ? "基金代码重复，请更正或移除" : undefined;
    if (FUND_CODE.test(code)) used.add(code);
    const number = readNumber(value);
    const amountError = valueError(value, mode);
    if (!codeError && !amountError && number !== null) {
      if (mode === "weights" || number > 0) values[code] = number;
    }
    return { code: codeError, value: amountError, duplicate };
  });
  const rowValid = rowErrors.every((row) => !row.code && !row.value);
  const cashValue = mode === "amounts" ? readNumber(cashInput.trim() || "0") : 0;
  const cashError = cashValue === null ? "请输入有效的现金金额"
    : cashValue < 0 ? "现金金额不能为负数" : undefined;
  const cash = cashValue ?? 0;
  const sum = Object.values(values).reduce((total, value) => total + value, 0);
  const total = sum + cash;
  const totalError = !rows.length ? "请添加至少一只基金"
    : rows.length > FUND_LIMIT ? `最多添加 ${FUND_LIMIT} 只基金`
    : mode === "weights" && sum > 100 + 1e-10 ? "权重合计不能超过 100%"
    : mode === "amounts" && rowValid && sum <= 0 ? "至少一只基金的投入金额须大于 0"
    : !Number.isFinite(total) ? "投入金额合计过大" : undefined;
  const monthError = MONTH.test(month) && !month.startsWith("0000") ? undefined : "请输入有效的回顾月份";
  const valid = rowValid && !cashError && !totalError && !monthError;
  const weights = Object.fromEntries(Object.entries(values).map(([code, value]) => [
    code, mode === "weights" ? value / 100 : value / total,
  ]));
  const cashWeight = mode === "weights" ? Math.max(0, 1 - sum / 100) : total > 0 ? cash / total : 0;
  const draft: PortfolioDraft | undefined = !valid ? undefined : mode === "weights"
    ? { month, weights } : { month, amounts: values, cash };
  return { rowErrors, sum, totalError, cashError, monthError, weights, cashWeight, draft };
}

// 两列均为代码或数字，逐物理行解析，确保错误编号与原文件一致。
function csvColumns(line: string): string[] | undefined {
  const columns = /^\s*(?:"([^"]*)"|([^",]*?))\s*,\s*(?:"([^"]*)"|([^",]*?))\s*$/.exec(line);
  if (!columns) return undefined;
  return [(columns[1] ?? columns[2]).trim(), (columns[3] ?? columns[4]).trim()];
}

const HEADERS: Record<InputMode, string[]> = {
  weights: ["权重", "权重(%)", "期初权重", "期初权重(%)", "weight", "weights"],
  amounts: ["金额", "投入金额", "投入金额(元)", "amount", "amounts"],
};

export const CSV_TEMPLATE: Record<InputMode, string> = {
  weights: "基金代码,权重(%)\n110022,40\n003095,35\n",
  amounts: "基金代码,投入金额(元)\n110022,4000\n003095,3500\n",
};

export function parsePortfolioCsv(text: string) {
  const lines = text.replace(/^\uFEFF/, "").split(/\r\n|\n|\r/);
  const header = csvColumns(lines[0] || "")?.map((cell) => cell.toLowerCase().replaceAll("（", "(").replaceAll("）", ")"));
  const mode = (Object.keys(HEADERS) as InputMode[]).find((key) =>
    header && ["基金代码", "fund_code", "code"].includes(header[0]) && HEADERS[key].includes(header[1]));
  const rows: FundInput[] = [];
  const errors: string[] = [];
  if (!mode) return { rows, errors: ["第 1 行：表头应为基金代码、权重(%)或投入金额(元)"] };
  const seen = new Map<string, number>();
  for (let i = 1; i < lines.length; i++) {
    if (!lines[i].trim()) continue;
    const line = i + 1;
    const columns = csvColumns(lines[i]);
    if (!columns) {
      errors.push(`第 ${line} 行：请填写两列（基金代码、权重或金额）`);
      continue;
    }
    const [code, rawValue] = columns;
    const value = mode === "weights" ? rawValue.replace(/%$/, "").trim() : rawValue;
    const first = seen.get(code);
    const issues: string[] = [];
    if (!FUND_CODE.test(code)) issues.push("基金代码应为 6 位数字");
    else if (first !== undefined) issues.push(`基金代码重复（首次见第 ${first} 行）`);
    else seen.set(code, line);
    const invalidValue = valueError(value, mode);
    if (invalidValue) issues.push(invalidValue);
    if (issues.length) errors.push(`第 ${line} 行：${issues.join("；")}`);
    else if (rows.length >= FUND_LIMIT) errors.push(`第 ${line} 行：超过 ${FUND_LIMIT} 只基金的上限`);
    else rows.push({ code, value });
  }
  if (!rows.length && !errors.length) errors.push("第 2 行：没有基金记录");
  return { mode, rows, errors };
}
