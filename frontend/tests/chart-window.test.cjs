const assert = require("node:assert/strict")
const test = require("node:test")
const { FULL_CHART_WINDOW, findPointIndex, moveChartWindow, revealChartPosition, zoomChartWindow } = require("../lib/chart-window.ts")

test("zoom changes the data range and zoom out restores the full range", () => {
  const zoomed = zoomChartWindow(FULL_CHART_WINDOW, 0.5, 0.01)
  assert.deepEqual(zoomed, { start: 0.25, width: 0.5 })
  assert.deepEqual(zoomChartWindow(zoomed, 2, 0.01), FULL_CHART_WINDOW)
})

test("panning clamps to both ends and keeps the chosen zoom level", () => {
  const view = { start: 0.3, width: 0.25 }
  assert.deepEqual(moveChartWindow(view, -1), { start: 0, width: 0.25 })
  assert.deepEqual(moveChartWindow(view, 1), { start: 0.75, width: 0.25 })
  assert.equal(zoomChartWindow(view, 0.01, 0.1).width, 0.1)
})

test("lookup finds exact points and insertion positions for irregular dates", () => {
  const points = [{ x: 50 }, { x: 80 }, { x: 130 }, { x: 450 }]
  assert.equal(findPointIndex(points, 80), 1)
  assert.equal(findPointIndex(points, 129), 2)
  assert.equal(findPointIndex(points, 451), points.length)
  assert.equal(findPointIndex([], 50), 0)
})

test("revealing an adjacent observation pans only when it crosses an edge", () => {
  const view = { start: 0.25, width: 0.25 }
  assert.equal(revealChartPosition(view, 0.5), view)
  assert.deepEqual(revealChartPosition(view, 0.75), { start: 0.5, width: 0.25 })
  assert.deepEqual(revealChartPosition(view, 0), { start: 0, width: 0.25 })
  assert.deepEqual(revealChartPosition(view, 1), { start: 0.75, width: 0.25 })
})

test("panning covers a 1,461-day dataset without sampling or changing any points", () => {
  const points = Array.from({ length: 1461 }, (_, day) => ({ x: 50 + 400 * day / 1460, value: day }))
  const zoom = zoomChartWindow(FULL_CHART_WINDOW, 0.25, 2 / points.length)
  const visited = new Set()
  for (const start of [0, 0.25, 0.5, 0.75]) {
    const view = moveChartWindow(zoom, start)
    const from = 50 + 400 * view.start
    const to = from + 400 * view.width
    const visible = points.slice(findPointIndex(points, from), findPointIndex(points, to + 1e-8))
    assert.ok(visible.length >= 365 && visible.length <= 366)
    for (const point of visible) visited.add(point)
  }
  assert.equal(visited.size, points.length)
  assert.equal(points[1460].value, 1460)
})
