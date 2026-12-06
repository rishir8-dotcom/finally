export interface TreemapInput<T> {
  value: number;
  item: T;
}

export interface TreemapRect<T> {
  x: number;
  y: number;
  w: number;
  h: number;
  item: T;
}

/**
 * Squarified treemap (Bruls et al.) in a unit-agnostic box. Returns rectangles
 * whose areas are proportional to value; non-positive values are dropped.
 */
export function squarify<T>(
  inputs: TreemapInput<T>[],
  width: number,
  height: number,
): TreemapRect<T>[] {
  const items = inputs.filter((i) => i.value > 0).sort((a, b) => b.value - a.value);
  const total = items.reduce((s, i) => s + i.value, 0);
  if (!items.length || width <= 0 || height <= 0) return [];
  const scale = (width * height) / total;
  const nodes = items.map((i) => ({ area: i.value * scale, item: i.item }));

  const out: TreemapRect<T>[] = [];
  let x = 0;
  let y = 0;
  let w = width;
  let h = height;

  const worst = (row: number[], side: number) => {
    const sum = row.reduce((a, b) => a + b, 0);
    const max = Math.max(...row);
    const min = Math.min(...row);
    return Math.max((side * side * max) / (sum * sum), (sum * sum) / (side * side * min));
  };

  let i = 0;
  while (i < nodes.length) {
    const side = Math.min(w, h);
    const row = [nodes[i]];
    i++;
    while (i < nodes.length) {
      const current = row.map((n) => n.area);
      const next = [...current, nodes[i].area];
      if (worst(next, side) > worst(current, side)) break;
      row.push(nodes[i]);
      i++;
    }
    const rowArea = row.reduce((s, n) => s + n.area, 0);
    if (w >= h) {
      // Lay the row out as a column on the left.
      const colW = rowArea / h;
      let cy = y;
      for (const n of row) {
        const nh = n.area / colW;
        out.push({ x, y: cy, w: colW, h: nh, item: n.item });
        cy += nh;
      }
      x += colW;
      w -= colW;
    } else {
      // Lay the row out across the top.
      const rowH = rowArea / w;
      let cx = x;
      for (const n of row) {
        const nw = n.area / rowH;
        out.push({ x: cx, y, w: nw, h: rowH, item: n.item });
        cx += nw;
      }
      y += rowH;
      h -= rowH;
    }
  }
  return out;
}
