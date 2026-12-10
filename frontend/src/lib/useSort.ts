import { useState } from "react";

/** One sorted column of a table, or none (the order the data came in). A first click sorts
 *  descending, since the largest figures are the ones people look for; a second click flips it. */
export function useSort<K extends string>(initial: { key: K; descending: boolean } | null = null) {
  const [sort, setSort] = useState(initial);
  const by = (key: K) =>
    setSort((current) => (current?.key === key ? { key, descending: !current.descending } : { key, descending: true }));
  const aria = (key: K): "none" | "ascending" | "descending" =>
    sort?.key !== key ? "none" : sort.descending ? "descending" : "ascending";
  /** The rows in the chosen order; missing values go last either way, ties keep their order. */
  function apply<T>(rows: T[], value: (row: T, key: K) => number | null | undefined): T[] {
    if (!sort) return rows;
    return [...rows].sort((first, second) => {
      const a = value(first, sort.key);
      const b = value(second, sort.key);
      if (a == null || b == null) return a == null ? (b == null ? 0 : 1) : -1;
      return sort.descending ? b - a : a - b;
    });
  }
  return { sort, by, aria, apply };
}
