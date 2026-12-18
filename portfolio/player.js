(() => {
  const rows = [
    [1.07, "[1/4] OpenAI SDK, terminal stream marker and disconnect recovery"],
    [4.0, "Mock SDK smoke passed"],
    [
      5.01,
      "Mock SDK stream passed, event arrival times (ms) [8.36, 507.76, 1008.52]",
    ],
    [5.02, "Successful follow-up after disconnect (ms) 2.25"],
    [5.41, "[2/4] Trace a provider outage and check telemetry privacy"],
    [8.11, "OTLP and Prometheus passed. One 503, 6 correlated spans"],
    [8.14, "[3/4] Race two replicas for a single reservation"],
    [
      9.27,
      "Two replicas, 20 requests, one dispatch, one generated token spent, zero holds or leases",
    ],
    [9.41, "[4/4] Drain, kill and replace gateway processes"],
    [13.85, "SIGTERM stream completed, exit ms 939"],
    [
      14.92,
      "Replacement enforced shared budget after SIGKILL, spent 3, held 0, leases 0",
    ],
    [
      15.88,
      "Midstream SIGKILL retained 8 pending tokens, replacement denied 2",
    ],
    [15.91, "Provider loss 503 provider_unavailable readiness 200"],
    [16.3, "All four checks passed on local mock infrastructure."],
  ];
  class TerminalReplay extends HTMLElement {
    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = `
    <style>
    :host{display:block;background:#102737;color:#eaf2f7;border-radius:14px;font:16px/1.5 system-ui,sans-serif}
    section{padding:clamp(14px,2vw,22px)}
    header,footer{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
    header{color:#c9dce6;font-size:14px;justify-content:space-between}
    footer{border-top:1px solid #385062;padding-top:14px}
    time{font-variant-numeric:tabular-nums}
    pre{margin:16px 0;font:clamp(12px,1.5vw,14px)/1.55 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
    pre span,pre b{display:block}
    b{color:#77e6bf}
    button{font:inherit;font-weight:600;background:#77e6bf;color:#102737;border:0;cursor:pointer;padding:9px 14px;min-width:86px;border-radius:8px}
    #end{background:#254456;color:#fff}
    input{accent-color:#77e6bf;flex:1;min-width:60px;width:0;cursor:pointer}
    :focus-visible{outline:2px solid white;outline-offset:3px}
    @media(max-width:480px){footer{gap:8px}button{padding:10px 8px;font-size:14px;min-width:70px}}
    </style>
    <section aria-label="Recorded terminal playback">
    <header><code>$ bash scripts/demo.sh</code><time id="clock"></time></header>
    <pre id="output"></pre>
    <footer><button id="play" type="button">Replay</button><input aria-label="Playback position" type="range" step="0.01" id="seek" min="0"><button id="end" type="button">Show all</button></footer>
    </section>`;
      const by = (id) => root.getElementById(id);
      const play = by("play"),
        seek = by("seek"),
        clock = by("clock"),
        duration = rows.at(-1)[0];
      seek.max = duration;
      // Hidden lines reserve only their actual wrapped height, keeping controls stationary.
      const lines = rows.map(([, text]) => {
        const line = document.createElement(
          text.startsWith("[") || text.startsWith("All ") ? "b" : "span",
        );
        line.textContent = text;
        by("output").append(line);
        return line;
      });
      let start = 0;
      const draw = (t) => {
        clock.textContent = t.toFixed(1) + " / " + duration.toFixed(1) + " s";
        seek.value = t;
        lines.forEach((line, i) => {
          line.style.visibility = rows[i][0] <= t ? "visible" : "hidden";
        });
      };
      const stop = (t) => {
        clearInterval(this.timer);
        this.timer = null;
        draw(t);
        play.textContent = t >= duration ? "Replay" : "Play";
      };
      const current = () =>
        Math.min(duration, (performance.now() - start) / 1000);
      play.onclick = () => {
        if (this.timer) return stop(current());
        const t = +seek.value >= duration ? 0 : +seek.value;
        start = performance.now() - 1000 * t;
        draw(t);
        play.textContent = "Pause";
        this.timer = setInterval(() => {
          const t = current();
          if (t >= duration) stop(duration);
          else draw(t);
        }, 50);
      };
      seek.oninput = () => stop(+seek.value);
      by("end").onclick = () => stop(duration);
      stop(duration);
    }
    disconnectedCallback() {
      clearInterval(this.timer);
    }
  }
  customElements.define("terminal-replay", TerminalReplay);
})();
