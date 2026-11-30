import { useEffect, useState } from "react";

import { api, type FundInfo } from "../../core/api";

export function FundIdentity({ code }: { code?: string }) {
  const [lookup, setLookup] = useState<{ code: string; info?: FundInfo }>();

  useEffect(() => {
    if (!code) return;
    const controller = new AbortController();
    let current = true;
    const debounce = window.setTimeout(async () => {
      const timeout = window.setTimeout(() => controller.abort(), 12000);
      try {
        const info = await api.fund(code, controller.signal);
        const name = info.name?.trim();
        const known = info.code === code && name && name !== code && name !== `基金 ${code}`;
        if (current) setLookup({ code, info: known ? info : undefined });
      } catch {
        if (current) setLookup({ code });
      } finally {
        window.clearTimeout(timeout);
      }
    }, 250);
    return () => {
      current = false;
      window.clearTimeout(debounce);
      controller.abort();
    };
  }, [code]);

  if (!code) return null;
  const info = lookup?.code === code ? lookup : undefined;
  return (
    <div role="status" className="mt-1 text-xs text-ink-500">
      {!info ? "正在查询基金信息…" : info.info
        ? <><strong className="text-ink-700">{info.info.name}</strong> · {info.info.type || "类型未提供"}</>
        : "基金信息不可用，其他基金仍可继续配置"}
    </div>
  );
}
