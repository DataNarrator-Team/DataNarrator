export interface ChartWindow {
  start: number
  width: number
}

export const FULL_CHART_WINDOW: ChartWindow = { start: 0, width: 1 }

export function moveChartWindow(view: ChartWindow, start: number): ChartWindow {
  return { ...view, start: Math.max(0, Math.min(start, 1 - view.width)) }
}

export function zoomChartWindow(view: ChartWindow, factor: number, minimumWidth: number): ChartWindow {
  const width = Math.max(minimumWidth, Math.min(1, view.width * factor))
  return moveChartWindow({ start: view.start, width }, view.start + (view.width - width) / 2)
}

export function revealChartPosition(view: ChartWindow, position: number): ChartWindow {
  if (position < view.start) return moveChartWindow(view, position)
  if (position > view.start + view.width) return moveChartWindow(view, position - view.width)
  return view
}

// Find the first point at or to the right of the requested x coordinate.
export function findPointIndex(points: readonly { x: number }[], x: number): number {
  let start = 0
  let end = points.length
  while (start < end) {
    const middle = Math.floor((start + end) / 2)
    if (points[middle].x < x) start = middle + 1
    else end = middle
  }
  return start
}
