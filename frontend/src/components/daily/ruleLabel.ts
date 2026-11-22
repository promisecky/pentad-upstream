/** 规则版本保留内部标识; 展示层统一称「策略」，并标出 T-1 份额口径。 */
export function ruleVersionLabel(version: string): string {
  const matched = /^(?:daily-)?core8-(t1-)?v(\d+)$/.exec(version);
  if (!matched) return version;
  return matched[1] ? `策略 T-1 v${matched[2]}` : `策略 v${matched[2]}`;
}
