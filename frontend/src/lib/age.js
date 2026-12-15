// Uniform, lossless patient age display and ordering throughout MDS LIMS.
// Legacy "age" records only contain years; do not invent missing months/days.
export const displayAge = (record = {}) => {
  const years = record.age_years ?? (record.age_months == null && record.age_days == null ? record.age : null);
  const months = record.age_months;
  const days = record.age_days;
  const parts = [];
  if (years !== null && years !== undefined && years !== "") parts.push(`${years}y`);
  if (months !== null && months !== undefined && months !== "") parts.push(`${months}m`);
  if (days !== null && days !== undefined && days !== "") parts.push(`${days}d`);
  return parts.length ? parts.join(" ") : "—";
};

// 372/31 are deliberate sorting weights, not an estimate of calendar age.
export const ageSortValue = (record = {}) => {
  const years = record.age_years ?? record.age;
  const months = record.age_months;
  const days = record.age_days;
  if ([years, months, days].every((v) => v == null || v === "")) return -1;
  return Number(years || 0) * 372 + Number(months || 0) * 31 + Number(days || 0);
};
