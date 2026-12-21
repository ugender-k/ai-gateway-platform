"use strict";
const $ = (id) => document.getElementById(id),
  val = (id) => Number($(id).value),
  root = "https://github.com/ugender-k/ai-gateway-platform/blob/main/";
document
  .querySelectorAll("[data-doc]")
  .forEach((a) => (a.href = root + a.dataset.doc));
const show = (id, html) => ($(id).innerHTML = html);
const table = (head, rows) =>
  '<div class="scroll"><table><thead><tr>' +
  head.map((h) => '<th scope="col">' + h + "</th>").join("") +
  "</tr></thead><tbody>" +
  rows
    .map(
      (row) => "<tr>" + row.map((c) => "<td>" + c + "</td>").join("") + "</tr>",
    )
    .join("") +
  "</tbody></table></div>";
function plot(title, rows, scale = Math.max(...rows.map((r) => r[1]))) {
  return (
    '<div class="plot"><b>' +
    title +
    "</b>" +
    rows
      .map(
        ([label, x, focus]) =>
          '<div class="row"><span>' +
          label +
          "</span><strong>" +
          x.toLocaleString("en-US", { maximumFractionDigits: 3 }) +
          '</strong></div><div class="track ' +
          (focus ? "focus" : "") +
          '"><i style="width:' +
          (100 * x) / scale +
          '%"></i></div>',
      )
      .join("") +
    "</div>"
  );
}
const grid = (a, b) => '<div class="grid">' + a + b + "</div>";
const steps = [
  [
    "Client",
    "The SDK sends a bearer key and a model alias. Unsupported fields fail validation before dispatch.",
    "docs/api_design.md",
  ],
  [
    "Gateway",
    "FastAPI authenticates the caller, screens text when enabled and bounds active work. Excess requests receive 503.",
    "src/ai_gateway/main.py",
  ],
  [
    "Redis",
    "Shared mode checks request and token limits and acquires a lease. If the store is unavailable, admission fails closed.",
    "src/ai_gateway/quota.py",
  ],
  [
    "SQL ledger",
    "Reserve the generation cap before dispatch. A transaction settles confirmed usage and records its outbox event. An uncertain charge stays held.",
    "src/ai_gateway/ledger.py",
  ],
  [
    "Provider",
    "One adapter handles the mock and vLLM. A committed stream cannot switch providers. Missing terminal markers mean an incomplete answer.",
    "src/ai_gateway/providers.py",
  ],
  [
    "Kafka",
    "After settlement the relay publishes asynchronously. Consumers deduplicate event IDs and quarantine invalid records for review.",
    "docs/architecture/event_schema.md",
  ],
];
function step(index) {
  show(
    "path",
    steps
      .map(
        ([name], i) =>
          '<button aria-pressed="' +
          (i === index) +
          '">' +
          (i + 1) +
          " · " +
          name +
          "</button>",
      )
      .join(""),
  );
  const [name, body, file] = steps[index];
  show(
    "component",
    "<b>" +
      name +
      "</b><p>" +
      body +
      '</p><a href="' +
      root +
      file +
      '">Inspect the implementation ↗</a>',
  );
}
step(1);
$("path").onclick = (e) => {
  const i = [...$("path").children].indexOf(e.target);
  if (i >= 0) {
    step(i);
    $("path").children[i].focus();
  }
};
function route() {
  $("qv").value = val("q") + "%";
  $("lv").value = val("l") + " ms";
  let pick;
  const rows = [
    ["1.5B", 88, 360, 1, "sm"],
    ["7B", 95, 850, 2, "lg"],
  ].map(([m, q, l, c, id]) => {
    const why = [];
    if (!$(id).checked) why.push("offline");
    if (q < val("q")) why.push("quality");
    if (l > val("l")) why.push("latency");
    if (c > val("cost")) why.push("budget");
    if (!why.length && !pick) pick = m;
    return [m, q + "%", l + " ms", c, why.join(", ") || "Eligible"];
  });
  show(
    "decision",
    table(["Model", "Quality", "P95", "Units", "Limits failed"], rows) +
      "<b>" +
      (pick ? "Selected " + pick : "No feasible route") +
      "</b>",
  );
}
function predict() {
  const ex = evidence.examples[$("example").selectedIndex],
    [s, l] = ex.scores.map((x) => x[1]);
  $("prompt").textContent = ex.text;
  show(
    "prob",
    grid(
      ...[0, 1].map((i) =>
        plot(
          ["Raw probability (%)", "Calibrated probability (%)"][i],
          ex.scores.map((r, j) => [j ? "7B" : "1.5B", 100 * r[i]]),
          100,
        ),
      ),
    ),
  );
  $("floorLabel").value = val("floor") + "%";
  $("choice").textContent =
    (s >= val("floor") / 100 && l - s <= 0.02
      ? "1.5B selected. "
      : "7B selected. ") +
    "The smaller model must clear the floor and trail by at most two points. The pilot used 90%.";
  $("features").textContent =
    "Feature values for this example in order of log length, word count, number count, operators, question mark, newline, “only” and alternatives — " +
    ex.features.join(", ") +
    ". The first four are scaled and capped.";
}
const scores = evidence.scores;
show(
  "policies",
  table(
    ["Policy", "1.5B calls", "Matches", "Accuracy", "Simulated units"],
    [
      ["Fixed 7B", "large"],
      ["Matched random", "matched"],
      ["Predictor", "predictive"],
    ].map(([label, k]) => {
      const r = scores[k];
      return [
        label,
        r.small,
        r.normalized + "/240",
        ((100 * r.normalized) / 240).toFixed(2) + "%",
        r.simulated_units,
      ];
    }),
  ),
);
show(
  "tasks",
  table(
    ["Task", "Cases", "Small calls", "Predictor correct", "7B correct"],
    Object.entries(evidence.tasks).map(([k, t]) => [
      k,
      t.n,
      t.small,
      t.correct,
      t.reference,
    ]),
  ),
);
function interval() {
  const [a, b] = scores.predictive.paired_95_pp,
    d = scores.predictive.delta_pp,
    m = -val("margin"),
    pos = (x) => 55 + (5 + x) * 88;
  $("marginLabel").value = -m + " pp";
  show(
    "interval",
    `<svg viewBox="0 0 550 95" aria-hidden="true"><path d="M55 48H495" stroke="#b7c9bf"/><path d="M${pos(a)} 48H${pos(b)}" stroke="#08695e" stroke-width="7"/><circle cx="${pos(d)}" cy="48" r="9" fill="#173a3b"/><path d="M${pos(m)} 28v36" stroke="#ad4627" stroke-width="4"/><g fill="#193533" text-anchor="middle"><text x="${pos(m)}" y="19">Limit ${m}</text><text x="${pos(a)}" y="82">${a}</text><text x="${pos(b)}" y="82">${b}</text></g></svg><b>${a > m ? "Clears" : "Misses"} this limit.</b> Paired 95% interval from ${a} to ${b} pp. The lower bound must exceed ${m} pp.`,
  );
}
function latency() {
  const t = $("trial").selectedIndex,
    [d, g, x] = evidence.trials[t];
  show(
    "times",
    plot(
      "Trial " + (t + 1) + " · P95 elapsed time (ms)",
      [
        ["Direct", d],
        ["Gateway", g],
      ],
      300,
    ),
  );
  show(
    "trials",
    plot(
      "P95 of paired differences (ms)",
      evidence.trials.map((row, i) => ["Trial " + (i + 1), row[2], i === t]),
      4,
    ),
  );
}
function batch(rows) {
  return (
    grid(
      plot(
        "Successful calls (%)",
        rows.map(([label, r]) => [label, (100 * r[1]) / r[0]]),
        100,
      ),
      plot(
        "Median successful P95 (ms)",
        rows.map(([label, r]) => [label, r[3]]),
      ),
    ) +
    table(
      ["Path", "Offered", "OK", "503", "Transport errors"],
      rows.map(([k, [n, s, f]]) => [k, n, s, f, n - s - f]),
    )
  );
}
function burst() {
  const key = Number($("stream").checked) + "/" + val("width") + "/";
  show(
    "bursts",
    batch(
      Object.entries({
        direct: "Direct",
        gateway: "Gateway",
        screen: "Input screening",
        cache: "Exact cache",
      })
        .map(([k, label]) => [label, evidence.burst[key + k]])
        .filter((r) => r[1]),
    ),
  );
}
show(
  "queues",
  batch([
    ["64 waiting", evidence.queue["0/1000/gateway"]],
    ["936 waiting", evidence.queue["0/1000/queue936"]],
  ]),
);
function capacity() {
  const bars = (rows) =>
    grid(
      plot(
        "Output tokens/s",
        rows.map(([n, t]) => [n, t]),
      ),
      plot(
        "P95 first content (ms)",
        rows.map(([n, t, p]) => [n, p]),
      ),
    );
  show(
    "capacity",
    bars(
      ["small", "large"].map((k, i) => [
        i ? "7B" : "1.5B",
        ...evidence[k]
          .find((r) => r[0] === val("workers") && r[1] === val("cap"))
          .slice(2),
      ]),
    ),
  );
  show(
    "slots",
    bars(
      Object.entries(evidence[$("model").value + "Slots"]).map(([k, rows]) => [
        k + " slots",
        ...rows.find((r) => r[0] === val("load")).slice(1),
      ]),
    ),
  );
}
function budget(state) {
  const held = ["race", "crash"].includes(state) ? 10 : 0,
    spent = state === "settle" ? 1 : 0;
  show(
    "ledger",
    plot(
      "Budget · 10 tokens",
      [
        ["Available", 10 - held - spent],
        ["Held", held],
        ["Spent", spent],
      ],
      10,
    ) +
      "<p>" +
      {
        reset: "Ready for 20 concurrent requests.",
        race: "One admitted. Nineteen rejected. Ten tokens reserved.",
        settle: "One token confirmed. Nine returned to the available budget.",
        crash:
          "Usage unknown. All ten tokens stay held pending reconciliation.",
      }[state] +
      "</p>",
  );
  $("race").disabled = state !== "reset";
  $("settle").disabled = $("crash").disabled = state !== "race";
}
$("actions").onclick = (e) => {
  if (e.target.tagName === "BUTTON") budget(e.target.id);
};
budget("reset");
function incident() {
  const [a, b, c] = [
    [
      "SIGTERM",
      "Terminal event delivered",
      "Exit times were 879, 871 and 876 ms with two artificial 400 ms delays.",
    ],
    [
      "Worker killed",
      "8 tokens held",
      "Three had already settled against a 12-token budget. The survivor refused a two-token request with one available.",
    ],
    [
      "Upstream killed",
      "503 provider_unavailable",
      "The connection failed before generation. The new reservation was released and the earlier hold stayed intact.",
    ],
    [
      "Kafka replay",
      "Duplicate ignored",
      "The usage projection stayed at four generated tokens. A separate quarantined event received one dead-letter acknowledgement.",
    ],
  ][$("incident").selectedIndex];
  show("incidentResult", "<b>" + a + " → " + b + "</b><p>" + c + "</p>");
}
for (const [fn, ids] of [
  [route, "q l cost sm lg"],
  [predict, "example floor"],
  [interval, "margin"],
  [latency, "trial"],
  [burst, "width stream"],
  [capacity, "cap workers model load"],
  [incident, "incident"],
]) {
  ids.split(" ").forEach((id) => $(id).addEventListener("input", fn));
  fn();
}

if (evidence.followUp) {
  $("holdout").hidden = false;
  $("routingMetric").href = "#holdout";
  show("routingMetric", "<b>31.33%</b>Requests assigned to 1.5B in replay");
  const gpu = evidence.followUp;
  function compareScores() {
    const scores = gpu[$("scoring").value];
    show(
      "comparison",
      table(
        [
          "Policy",
          "Matches / 600",
          "Accuracy",
          "1.5B calls",
          "Simulated units",
          "95% interval vs 7B (pp)",
        ],
        [
          ["predictive", "Frozen predictor"],
          ["large", "Fixed 7B"],
          ["matched", "Matched random"],
        ].map(([key, name]) => {
          const s = scores[key];
          return [
            name,
            s.normalized,
            ((100 * s.normalized) / s.admitted).toFixed(2) + "%",
            s.small,
            s.simulated_units,
            key === "large" ? "Reference" : s.paired_95_pp.join(" to "),
          ];
        }),
      ),
    );
  }
  $("scoring").onchange = compareScores;
  compareScores();
  const modelSizes = [
    ["small", "1.5B"],
    ["large", "7B"],
  ];
  show(
    "gpuTiming",
    table(
      [
        "Model",
        "Mode",
        "Direct P95 (ms)",
        "Gateway P95 (ms)",
        "Paired P95 Δ (ms)",
        "Gateway tokens/s",
      ],
      modelSizes.flatMap(([key, name]) =>
        ["buffered", "stream"].map((mode) => {
          const t = gpu[key].timing[mode];
          return [
            name,
            mode,
            t.direct.elapsed_p95_ms,
            t.gateway.elapsed_p95_ms,
            t.paired_delta_p95_ms,
            t.gateway.serial_tokens_s ?? "—",
          ];
        }),
      ),
    ),
  );
  show(
    "gpuAgent",
    table(
      ["Model", "Authorized lookups", "Correct denials"],
      modelSizes.map(([key, name]) => {
        const a = gpu[key].agent;
        return [
          name,
          a.lookup_passed + "/" + a.lookup_total,
          a.denial_passed + "/" + a.denial_total,
        ];
      }),
    ),
  );
}
