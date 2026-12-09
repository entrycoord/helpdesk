// Which tabs of the ticket page stay in the bar and which go to its "…" menu (OverflowTabList.vue).
// Pure (no framework imports): the component measures, this decides.

export interface TabOverflowOptions {
  /** width of the bar's content box */
  available: number;
  /** space between two tabs */
  gap: number;
  /** width of the "…" button (gap not included) */
  moreWidth: number;
  /** index of the selected tab (always stays visible), -1 for none */
  activeIndex?: number;
}

export interface TabOverflowPlan {
  /** indices, in display order */
  visible: number[];
  /** indices of the tabs that go to the "…" menu */
  overflow: number[];
}

/**
 * `widths` = natural width of every tab, in order. An active tab that would not fit takes the
 * place of the last tab that does, so the selected tab is never hidden in the menu.
 */
export function planTabOverflow(
  widths: number[],
  { available, gap, moreWidth, activeIndex = -1 }: TabOverflowOptions
): TabOverflowPlan {
  const count = widths.length;
  const all = widths.map((_, index) => index);
  const sum = (indices: number[]) =>
    indices.reduce((total, index) => total + widths[index], 0) +
    Math.max(indices.length - 1, 0) * gap;
  if (!count || !(available > 0) || sum(all) <= available) {
    return { visible: all, overflow: [] };
  }

  // not everything fits: the "…" button takes its room first
  const room = available - moreWidth - gap;
  const active = activeIndex >= 0 && activeIndex < count ? activeIndex : -1;
  let visible: number[] = [];
  for (let index = 0; index < count; index++) {
    if (index === active) continue;
    const next = [...visible, index];
    const withActive = active >= 0 ? [...next, active] : next;
    if (sum(withActive) > room) break;
    visible = next;
  }
  if (active >= 0) {
    // keep the original order when the active tab fits in its own place
    visible = visible.some((index) => index > active)
      ? [...visible, active].sort((a, b) => a - b)
      : [...visible, active];
  }
  // nothing fits at all (a very narrow bar): at least the active (or first) tab stays
  if (!visible.length) visible = [active >= 0 ? active : 0];
  const overflow = all.filter((index) => !visible.includes(index));
  return { visible, overflow };
}
