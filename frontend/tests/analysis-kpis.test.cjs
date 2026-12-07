const assert = require("node:assert/strict")
const test = require("node:test")
const { buildDynamicKpis, buildGoalKpis, buildUnifiedGoalKpis, formatNumber } = require("../lib/analysis-kpis.ts")

function values(cards) {
  return Object.fromEntries(cards.map((card) => [card.label, card.value]))
}

test("frequency KPIs distinguish a unique leader from two-way and all-category ties", () => {
  for (const [counts, expected] of [
    [{ A: 2, B: 1 }, "A"], [{ A: 2, B: 2, C: 1 }, "2 tied for most"],
    [{ A: 2, B: 2, C: 2, D: 1 }, "3 tied for most"], [{ A: 2, B: 2, C: 2 }, "All tied"],
  ]) {
    const cards = buildDynamicKpis({ analysis_type: "descriptive", result: {
      categorical_summary: { Group: { top_category: "A", top_count: 2, top_share: 33.3, value_counts: counts } },
    } })
    assert.equal(cards[0].value, expected)
  }
})

test("comparison and share KPIs do not pick arbitrary winners from ties", () => {
  function comparison(means) {
    return buildDynamicKpis({ analysis_type: "comparative", result: {
      grouping_column: "Group", measure_column: "Value", aggregation_method: "mean",
      comparison: means.map((mean, i) => ({ Group: String(i), mean })),
      top_group: { name: "0", mean: means[0] },
      bottom_group: { name: String(means.length - 1), mean: means.at(-1) },
    } })
  }
  assert.deepEqual(values(comparison([3, 3, 3])), { "Equal average by Group": "3" })
  assert.equal(values(comparison([4, 4, 1, 1]))["Highest Group"], "2 tied (4)")
  assert.equal(values(comparison([4, 4, 1, 1]))["Lowest Group"], "2 tied (1)")
  assert.equal(values(comparison([.004, .002]))["Highest Group"], "0 (0.004)")
  const [share] = buildDynamicKpis({ analysis_type: "proportion", result: {
    value_column: "Value", top_contributor: { category: "A", percentage: 50 },
    data: [{ category: "A", percentage: 50 }, { category: "B", percentage: 50 }],
  } })
  assert.equal(share.value, "50% each")
  assert.equal(share.badge, "All tied")
})

test("display normalizes signed zero but retains the sign of small correlations", () => {
  for (const [correlation, expected] of [[0, "0"], [-0, "0"], [.00001, "0.00001"], [-.00001, "-0.00001"]]) {
    assert.equal(formatNumber(correlation), expected)
    assert.equal(buildDynamicKpis({ analysis_type: "relationship", result: {
      x_column: "X", y_column: "Y", correlation,
    } })[0].value, expected)
  }
})

test("comparison KPIs preserve small values and close group averages", () => {
  for (const [low, high, lowLabel, highLabel] of [
    [0.002, 0.004, "0.002", "0.004"],
    [100.001, 100.002, "100.001", "100.002"],
  ]) {
    const cards = buildDynamicKpis({
      analysis_type: "comparative",
      result: { grouping_column: "Group", measure_column: "Measure", aggregation_method: "mean",
        top_group: { name: "B", mean: high }, bottom_group: { name: "A", mean: low },
        gap_value: high - low, gap_percent: ((high - low) / low) * 100 },
    })
    assert.equal(values(cards)["Highest Group"], "B (" + highLabel + ")")
    assert.equal(values(cards)["Lowest Group"], "A (" + lowLabel + ")")
  }
})

test("distribution reads every calculated metric from the nested column summary", () => {
  const cards = buildDynamicKpis({
    analysis_type: "distribution",
    result: { metrics: { Score: { count: 5, mean: 7.2, median: 0, std: 17.91, iqr: 3, outlier_count: 1 } } },
  })
  assert.deepEqual(values(cards), {
    "Score mean": "7.2",
    "Score median": "0",
    "Score standard deviation": "17.91",
    "Score IQR": "3",
    "Score outlier count": "1",
  })
})

test("distribution retains calculated zeros and skips missing or undefined metrics", () => {
  const cards = buildDynamicKpis({
    analysis_type: "distribution",
    result: { metrics: {
      Constant: { count: 3, mean: 0, median: 0, std: 0, iqr: 0, outlier_count: 0 },
      Single: { count: 1, mean: -4, median: -4, std: 0, iqr: null },
      Missing: { mean: null, median: undefined, std: Infinity },
    } },
  })
  assert.equal(values(cards)["Constant standard deviation"], "0")
  assert.equal(values(cards)["Constant outlier count"], "0")
  assert.equal(values(cards)["Single mean"], "-4")
  assert.ok(!cards.some(({ label }) => label.startsWith("Missing") || label === "Single standard deviation"))
  assert.equal(values(cards)["Single IQR"], undefined)
})

test("comparison uses the active backend aggregation and preserves the signed group values", () => {
  const cards = buildDynamicKpis({
    analysis_type: "comparative",
    result: {
      grouping_column: "Region", measure_column: "Sales", aggregation_method: "sum", aggregation_label: "Total",
      top_group: { name: "East", mean: 5, sum: 10 },
      bottom_group: { name: "West", mean: -2, sum: -4 },
      gap_value: 14, gap_percent: 350,
    },
  })
  assert.deepEqual(values(cards), {
    "Highest Region": "East (10)", "Lowest Region": "West (-4)", "Sales difference by Region": "14",
  })
  assert.equal(cards[0].badge, "Total Sales")
})

test("trend displays the absolute change when a zero baseline makes relative change undefined", () => {
  const cards = buildDynamicKpis({
    analysis_type: "comparative",
    result: { is_temporal: true, measure_column: "Sales", temporal_trend: {
      pct_change: null, net_change: -5, peak_period: "2024-01-02", peak_val: 9, min_period: "2024-01-03", min_val: -5,
    } },
  })
  assert.deepEqual(values(cards), { "Sales first-to-last change": "-5", "Peak Sales": "9", "Lowest Sales": "-5" })
  assert.equal(cards[0].badge, "Start to finish")
})

test("proportional contribution has its own KPI for the largest share of the measure", () => {
  const cards = buildDynamicKpis({
    analysis_type: "proportion",
    result: { value_column: "Quantity", top_contributor: { category: "Juice", percentage: 21.258 } },
  })
  assert.deepEqual(values(cards), { "Largest share of Quantity": "21.26%" })
  assert.equal(cards[0].badge, "Juice")
})

test("frequency uses the winning category and its backend count and share, including metadata-like names", () => {
  const stats = { top_category: "total_count", top_count: 3, top_share: 75, total_count: 4, top2_combined_share: 100 }
  const cards = buildDynamicKpis({ analysis_type: "descriptive", result: { categorical_summary: { Region: stats } } })
  assert.deepEqual(cards, [{ label: "Most frequent Region", value: "total_count", badge: "3 rows \u00b7 75%" }])
})

test("trend KPI labels identify the interval used for the values", () => {
  const cards = buildDynamicKpis({
    analysis_type: "comparative",
    result: { is_temporal: true, time_interval: "monthly", measure_column: "Sales", temporal_trend: {
      net_change: -25, peak_period: "2024-01-01", peak_val: 30, min_period: "2024-02-01", min_val: 5,
    } },
  })
  assert.deepEqual(values(cards), { "Monthly Sales first-to-last change": "-25", "Peak monthly Sales": "30", "Lowest monthly Sales": "5" })
})

test("outlier cards read the per-column result and keep a calculated zero count", () => {
  const cards = buildDynamicKpis({
    analysis_type: "outlier",
    result: { metrics: {}, outliers: { Score: { outlier_count: 0, outlier_pct: 0, iqr: 2.5 } } },
  })
  assert.deepEqual(values(cards), { "Score outlier count": "0", "Score IQR": "2.5" })
})

test("correlation uses backend strength and direction and distinguishes zero from undefined", () => {
  const stats = { x_column: "X", y_column: "Y", correlation: -0.39, strength: "weak", direction: "negative" }
  const response = { analysis_type: "relationship", result: stats }
  assert.deepEqual(buildDynamicKpis(response), [{ label: "X & Y correlation", value: "-0.39", badge: "Weak \u00b7 negative" }])
  assert.equal(buildDynamicKpis({ ...response, result: { ...stats, correlation: 0, strength: "negligible", direction: "neutral" } })[0].value, "0")
  assert.deepEqual(buildDynamicKpis({ ...response, result: { ...stats, correlation: null, strength: null, direction: null } }), [])
})

test("each goal keeps its own columns and metrics, independent of the selected chart", () => {
  const goals = [
    { goal_id: "goal_1", label: "Score spread", columns: ["Score"], analysis_type: "distribution",
      result: { metrics: { Score: { mean: -2 } } } },
    { goal_id: "goal_2", label: "Region mix", columns: ["Region"], analysis_type: "descriptive",
      result: { categorical_summary: { Region: { top_category: "West", top_count: 3, top_share: 75 } } } },
  ]
  const groups = buildGoalKpis(goals)
  assert.deepEqual(groups.map(({ label, columns, cards }) => [label, columns, values(cards)]), [
    ["Score spread", ["Score"], { "Score mean": "-2" }],
    ["Region mix", ["Region"], { "Most frequent Region": "West" }],
  ])
  assert.deepEqual(buildGoalKpis(goals.map((goal) => ({ ...goal, selected_visualization: "pie_chart" }))), groups)
})

test("numerical descriptive cards use the actual count and summary fields", () => {
  const cards = buildDynamicKpis({
    analysis_type: "descriptive",
    result: { numerical_summary: { Profit: { count: 3, mean: -2, median: -2, std: 2 } } },
  })
  assert.deepEqual(values(cards), {
    "Profit mean": "-2", "Profit median": "-2", "Profit standard deviation": "2",
  })
})

test("unified KPI grid removes duplicate cards while preserving goal data", () => {
  const goals = [
    { goal_id: "one", label: "Spread", columns: ["Score"], analysis_type: "distribution",
      result: { metrics: { Score: { mean: 4, median: 3 } } } },
    { goal_id: "two", label: "Summary", columns: ["Score"], analysis_type: "descriptive",
      result: { numerical_summary: { Score: { mean: 4, median: 3 } } } },
  ]
  assert.equal(buildGoalKpis(goals).length, 2)
  assert.deepEqual(values(buildUnifiedGoalKpis(goals)), { "Score mean": "4", "Score median": "3" })
  assert.equal(buildUnifiedGoalKpis(goals).length, 2)
  assert.deepEqual(buildUnifiedGoalKpis(goals, true).map((card) => card.group), [0, 0])
  const distinctGoal = { ...goals[1], columns: ["Other"], result: { numerical_summary: { Other: { mean: 4 } } } }
  assert.deepEqual(buildUnifiedGoalKpis([goals[0], distinctGoal], true).map((card) => card.group), [0, 0, 1])
})
