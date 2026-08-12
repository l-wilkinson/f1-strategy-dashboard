<script>
  import { onMount } from "svelte";
  import { Line } from "svelte-chartjs";
  import {
    Chart as ChartJS,
    Title,
    Tooltip,
    Legend,
    LineElement,
    LinearScale,
    PointElement,
    CategoryScale,
  } from "chart.js";

  ChartJS.register(
    Title,
    Tooltip,
    Legend,
    LineElement,
    LinearScale,
    PointElement,
    CategoryScale,
  );

  let selectedYear = 2025;
  let availableYears = [2023, 2024, 2025, 2026];
  let availableRaces = [];

  let selectedSessionKey = null;
  let driverSetupData = [];
  let selectedDriver = null;
  let pitLap = 20;
  let maxRaceLaps = 60;
  let newCompound = "HARD";
  let selectedModel = "SVR";

  let loadingRaces = false;
  let loadingSetup = false;
  let loadingSimulation = false;
  let errorMsg = null;

  let currentSimData = null;
  let showOriginalRace = false;

  let chartData = null;
  let chartOptions = null;

  let comparisonRows = [];
  let averageDelta = 0;
  let meanAbsoluteError = 0;

  $: selectedDriverObj = driverSetupData.find(
    (d) => d.driver_number === selectedDriver,
  );

  $: if (pitLap > maxRaceLaps - 1) pitLap = Math.max(2, maxRaceLaps - 1);

  $: sliderPct =
    maxRaceLaps > 3 ? ((pitLap - 2) / (maxRaceLaps - 1 - 2)) * 100 : 0;

  $: if (currentSimData !== null) {
    buildChart(currentSimData, showOriginalRace);
    buildComparisonTable(currentSimData);
  }

  async function fetchCalendar() {
    loadingRaces = true;
    selectedSessionKey = null;
    driverSetupData = [];
    selectedDriver = null;
    chartData = null;
    currentSimData = null;
    comparisonRows = [];
    averageDelta = 0;
    meanAbsoluteError = 0;
    maxRaceLaps = 60;
    errorMsg = null;

    try {
      const response = await fetch(
        `http://localhost:8000/api/races/${selectedYear}`,
      );
      if (!response.ok) {
        const err = await response.json();
        errorMsg = err.detail || "Failed to load calendar.";
        return;
      }
      const data = await response.json();
      availableRaces = data.races ?? [];
    } catch {
      errorMsg = "Failed to load calendar.";
    } finally {
      loadingRaces = false;
    }
  }

  async function fetchSetup() {
    if (!selectedSessionKey) return;

    loadingSetup = true;
    errorMsg = null;
    driverSetupData = [];
    selectedDriver = null;
    chartData = null;
    currentSimData = null;
    comparisonRows = [];
    averageDelta = 0;
    meanAbsoluteError = 0;

    try {
      const res = await fetch(
        `http://localhost:8000/api/simulator/setup/${selectedSessionKey}`,
      );
      if (!res.ok) {
        const err = await res.json();
        errorMsg = err.detail || "Failed to load grid setup.";
        return;
      }
      const data = await res.json();

      driverSetupData = data.drivers ?? [];

      // Multipit warning handling adapted from Google Gemini (2026)
      if (data.multipit_warnings && data.multipit_warnings.length > 0) {
        errorMsg = data.multipit_warnings[0];
      }

      if (data.total_laps && data.total_laps > 0) {
        maxRaceLaps = data.total_laps;
      }

      if (driverSetupData.length > 0) {
        selectedDriver = driverSetupData[0].driver_number;
      }
    } catch {
      errorMsg = "Failed to load grid setup.";
    } finally {
      loadingSetup = false;
    }
  }

  async function runSimulation() {
    if (
      !selectedSessionKey ||
      !selectedDriver ||
      !pitLap ||
      !newCompound ||
      !selectedModel
    )
      return;

    loadingSimulation = true;
    errorMsg = null;
    chartData = null;
    currentSimData = null;
    comparisonRows = [];
    averageDelta = 0;
    meanAbsoluteError = 0;

    try {
      const url = `http://localhost:8000/api/predict/${selectedSessionKey}/${selectedDriver}/${pitLap}/${newCompound}/${selectedModel}`;
      const response = await fetch(url);
      if (!response.ok) {
        const err = await response.json();
        errorMsg = err.detail || "Simulation failed.";
        return;
      }
      const data = await response.json();
      currentSimData = data;
    } catch {
      errorMsg = "Simulation failed. Ensure backend is running.";
    } finally {
      loadingSimulation = false;
    }
  }

  function buildComparisonTable(data) {
    const actualMap = new Map();
    if (data.actual_race) {
      for (const point of data.actual_race) {
        actualMap.set(point.lap, point.time);
      }
    }

    const reportedPitLaps = (selectedDriverObj?.actual_pit_laps ?? []).map(
      (l) => Number(l),
    );
    const realPitLaps = new Set();
    for (const lap of reportedPitLaps) {
      realPitLaps.add(lap); // in-lap
      realPitLaps.add(lap + 1); // out-lap
    }

    const rows = [];
    let deltaSum = 0;
    let absDeltaSum = 0;
    let validCount = 0;

    for (const point of data.strategy) {
      if (!point.is_simulated || point.is_pit_lap) continue;

      const lapNum = Number(point.lap);
      const actualTime = actualMap.get(point.lap);
      const simulatedTime = point.time;
      const isRealPitLap = realPitLaps.has(lapNum);

      let delta = null;
      if (actualTime !== undefined && actualTime !== null && !isRealPitLap) {
        delta = simulatedTime - actualTime;
        deltaSum += delta;
        absDeltaSum += Math.abs(delta);
        validCount += 1;
      }

      rows.push({
        lap: point.lap,
        actual: actualTime ?? null,
        simulated: simulatedTime,
        delta,
        isRealPitLap,
      });
    }

    comparisonRows = rows;
    averageDelta = validCount > 0 ? deltaSum / validCount : 0;
    meanAbsoluteError = validCount > 0 ? absDeltaSum / validCount : 0;
  }

  // Chart building logic adapted from Google Gemini (2026)
  function buildChart(data, showGhost) {
    const totalLaps = data.total_laps;
    const xLabels = Array.from({ length: totalLaps }, (_, i) => `Lap ${i + 1}`);

    const actualPace = new Array(totalLaps).fill(null);
    const predictedPace = new Array(totalLaps).fill(null);

    for (const point of data.strategy) {
      const index = point.lap - 1;
      if (point.is_simulated) {
        predictedPace[index] = point.time;
      } else {
        actualPace[index] = point.time;
      }
    }

    const pitIndex = pitLap - 1;
    if (actualPace[pitIndex - 1] !== null) {
      actualPace[pitIndex] = predictedPace[pitIndex];
    }

    const datasets = [
      {
        label: "Actual Starting Pace",
        data: actualPace,
        borderColor: "#ffffff",
        tension: 0.3,
        pointRadius: 2,
        borderWidth: 2,
        spanGaps: true,
      },
      {
        label: `Simulated Pace (${data.compound})`,
        data: predictedPace,
        borderColor: "#e10600",
        borderDash: [5, 5],
        tension: 0.3,
        pointRadius: 2,
        borderWidth: 2,
        spanGaps: true,
      },
    ];

    if (showGhost && data.actual_race) {
      const fullHistoricalPace = new Array(totalLaps).fill(null);
      for (const point of data.actual_race) {
        fullHistoricalPace[point.lap - 1] = point.time;
      }

      datasets.push({
        label: "Original Historical Race",
        data: fullHistoricalPace,
        borderColor: "#666666",
        borderDash: [2, 4],
        tension: 0.3,
        pointRadius: 1,
        borderWidth: 1.5,
        spanGaps: true,
      });
    }

    chartData = {
      labels: xLabels,
      datasets,
    };

    chartOptions = {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 500 },
      plugins: {
        legend: { position: "top", labels: { color: "#fff" } },
        title: {
          display: true,
          text: `${selectedModel} Strategy Simulation: Driver ${data.driver_number}`,
          color: "#ffffff",
          font: { size: 18, family: "monospace" },
          padding: { bottom: 20 },
        },
      },
      scales: {
        x: {
          ticks: { color: "#888", maxRotation: 90 },
          grid: { color: "#333" },
        },
        y: {
          title: { display: true, text: "Lap Time (Seconds)", color: "#888" },
          ticks: { color: "#888" },
          grid: { color: "#333" },
        },
      },
    };
  }

  onMount(() => {
    fetchCalendar();
  });
</script>

<div class="simulator-page">
  <header>
    <h2>Strategy Simulator</h2>
  </header>

  <div class="control-panel">
    <div class="dropdowns-row">
      <div class="input-group">
        <label for="year">Season</label>
        <select id="year" bind:value={selectedYear} on:change={fetchCalendar}>
          {#each availableYears as year}
            <option value={year}>{year}</option>
          {/each}
        </select>
      </div>

      <div class="input-group">
        <label for="race">Grand Prix</label>
        <select
          id="race"
          bind:value={selectedSessionKey}
          on:change={fetchSetup}
          disabled={loadingRaces}
        >
          <option value={null}>-- Select Event --</option>
          {#each availableRaces as race}
            <option value={race.session_key}
              >{race.country} ({race.circuit})</option
            >
          {/each}
        </select>
      </div>

      <div class="input-group">
        <label for="driver">Driver</label>
        <select
          id="driver"
          bind:value={selectedDriver}
          disabled={loadingSetup || driverSetupData.length === 0}
        >
          {#if loadingSetup}
            <option value={null}>Loading Grid...</option>
          {:else}
            {#each driverSetupData as d}
              <option value={d.driver_number}>{d.acronym} ({d.team})</option>
            {/each}
          {/if}
        </select>
      </div>

      <div class="input-group">
        <label for="compound">New Tyre</label>
        <select id="compound" bind:value={newCompound}>
          <option value="SOFT">Soft</option>
          <option value="MEDIUM">Medium</option>
          <option value="HARD">Hard</option>
        </select>
      </div>

      <div class="input-group">
        <label for="model">ML Model</label>
        <select id="model" bind:value={selectedModel}>
          <option value="SVR">Support Vector Regression</option>
          <option value="RF">Random Forest</option>
          <option value="XGB">XGBoost</option>
        </select>
      </div>
    </div>

    <!-- Slider logic provided by Google Gemini (2026) -->
    <div class="slider-row">
      <div class="slider-group">
        <div class="slider-label-row">
          <label for="pitlap">Pit on Lap</label>
          <span class="slider-value">
            Lap <strong>{pitLap}</strong>
            <span class="slider-limit">/ {maxRaceLaps}</span>
          </span>
        </div>
        <input
          id="pitlap"
          type="range"
          min="2"
          max={maxRaceLaps - 1}
          bind:value={pitLap}
          disabled={!selectedSessionKey}
          class="pit-slider"
          style="--pct: {sliderPct}"
        />
        <div class="slider-ticks">
          <span>Lap 2</span>
          <span>Lap {Math.round((maxRaceLaps - 1) / 2)}</span>
          <span>Lap {maxRaceLaps - 1}</span>
        </div>
      </div>
    </div>

    <div class="button-row">
      <button
        class="analyse-btn"
        on:click={runSimulation}
        disabled={!selectedSessionKey || !selectedDriver || loadingSimulation}
      >
        {loadingSimulation ? "Simulating Pace..." : "Run Simulation"}
      </button>
    </div>
  </div>

  <!-- Race compound usage adapted from Claude (2026) -->
  {#if selectedDriverObj}
    <div class="driver-info-row">
      <div class="info-banner">
        <span class="banner-label">Compounds Used:</span>
        {#if selectedDriverObj.compounds_used && selectedDriverObj.compounds_used.length > 0}
          <div class="pit-tags-container">
            {#each selectedDriverObj.compounds_used as compound}
              <span class="tyre-badge {compound.toLowerCase()}">
                {compound}
              </span>
            {/each}
          </div>
        {:else}
          <span class="pit-tag no-pit">No tyre data</span>
        {/if}
      </div>

      <div class="info-banner pit-banner">
        <span class="banner-label">Actual Pit Laps:</span>
        {#if selectedDriverObj.actual_pit_laps && selectedDriverObj.actual_pit_laps.length > 0}
          <div class="pit-tags-container">
            {#each selectedDriverObj.actual_pit_laps as pit}
              <div class="pit-tag">
                Lap {pit + 1}
              </div>
            {/each}
          </div>
        {:else}
          <span class="pit-tag no-pit">No pit stops recorded</span>
        {/if}
      </div>
    </div>
  {/if}

  {#if errorMsg}
    <div class="error-banner">{errorMsg}</div>
  {/if}

  <div class="chart-wrapper">
    {#if chartData}
      <div class="chart-header-bar">
        <label class="toggle-switch">
          <input type="checkbox" bind:checked={showOriginalRace} />
          <span>Overlay Historical Race (Ghost)</span>
        </label>
      </div>
      <div class="chart-container">
        <Line data={chartData} options={chartOptions} />
      </div>
    {:else}
      <div class="placeholder-box">
        <p>Awaiting Simulator Configuration</p>
      </div>
    {/if}
  </div>

  <!-- Table code adapted from Google Gemini (2026) -->
  {#if comparisonRows.length > 0}
    <div class="comparison-wrapper">
      <div class="comparison-header">
        <h3>Lap-by-Lap Comparison</h3>
        <div class="metric-boxes">
          <div class="metric-box">
            <span class="metric-label">Average Delta</span>
            <span class="metric-value">
              {averageDelta > 0 ? "+" : ""}{averageDelta.toFixed(3)}s
            </span>
          </div>
          <div class="metric-box">
            <span class="metric-label">Mean Absolute Error</span>
            <span class="metric-value">
              {meanAbsoluteError.toFixed(3)}s
            </span>
          </div>
        </div>
      </div>

      <div class="table-scroll">
        <table class="comparison-table">
          <thead>
            <tr>
              <th>Lap</th>
              <th>Actual (s)</th>
              <th>Simulated (s)</th>
              <th>Delta (s)</th>
            </tr>
          </thead>
          <tbody>
            {#each comparisonRows as row}
              <tr class:pit-row={row.isRealPitLap}>
                <td class="lap-cell">
                  {row.lap}
                  {#if row.isRealPitLap}
                    <span class="pit-marker">PIT</span>
                  {/if}
                </td>
                <td>{row.actual !== null ? row.actual.toFixed(3) : "-"}</td>
                <td>{row.simulated.toFixed(3)}</td>
                <td>
                  {row.delta !== null
                    ? (row.delta > 0 ? "+" : "") + row.delta.toFixed(3)
                    : "-"}
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    </div>
  {/if}
</div>

<!-- Styling generated by Google Gemini (2026) -->
<style>
  .simulator-page {
    width: 100%;
    box-sizing: border-box;
  }

  h2 {
    margin: 0;
    font-size: 2rem;
    color: #ffffff;
  }

  h3 {
    margin: 0;
    font-size: 1.25rem;
    color: #ffffff;
  }

  header {
    margin-bottom: 1.5rem;
  }

  .control-panel {
    background: #141414;
    padding: 1.5rem;
    border-radius: 12px;
    margin-bottom: 1rem;
    display: flex;
    flex-direction: column;
    gap: 1.5rem;
    border: 1px solid #222;
  }

  .dropdowns-row {
    display: flex;
    flex-wrap: wrap;
    gap: 1.5rem;
    align-items: flex-end;
  }

  .input-group {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    flex: 1;
    min-width: 140px;
  }

  label {
    font-size: 0.85rem;
    text-transform: uppercase;
    letter-spacing: 1px;
    color: #888;
    font-weight: 600;
  }

  select {
    padding: 0.75rem;
    background: #222;
    color: white;
    border: 1px solid #333;
    border-radius: 6px;
    font-size: 1rem;
    outline: none;
  }

  select:focus {
    border-color: #e10600;
  }

  .slider-row {
    width: 100%;
  }

  .slider-group {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .slider-label-row {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
  }

  .slider-value {
    font-size: 1rem;
    color: #ccc;
  }

  .slider-value strong {
    color: #e10600;
    font-size: 1.2rem;
  }

  .slider-limit {
    color: #555;
    font-size: 0.9rem;
    margin-left: 0.2rem;
  }

  .pit-slider {
    -webkit-appearance: none;
    appearance: none;
    width: 100%;
    height: 6px;
    border-radius: 3px;
    outline: none;
    border: none;
    padding: 0;
    cursor: pointer;
    background: linear-gradient(
      to right,
      #e10600 0%,
      #e10600 calc(var(--pct, 0) * 1%),
      #333 calc(var(--pct, 0) * 1%),
      #333 100%
    );
  }

  .pit-slider:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }

  .pit-slider::-webkit-slider-thumb {
    -webkit-appearance: none;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: #e10600;
    cursor: pointer;
    border: 3px solid #fff;
    box-shadow: 0 0 6px rgba(225, 6, 0, 0.5);
  }

  .slider-ticks {
    display: flex;
    justify-content: space-between;
    font-size: 0.75rem;
    color: #555;
    padding: 0 2px;
  }

  .button-row {
    display: flex;
    justify-content: flex-end;
  }

  .analyse-btn {
    background: #e10600;
    color: white;
    font-weight: bold;
    cursor: pointer;
    transition: 0.2s;
    border: none;
    padding: 0.75rem 2.5rem;
    border-radius: 6px;
    font-size: 1rem;
    white-space: nowrap;
  }

  .analyse-btn:hover:not(:disabled) {
    background: #ff1e16;
    transform: translateY(-1px);
  }

  .analyse-btn:disabled {
    background: #333;
    color: #666;
    cursor: not-allowed;
  }

  .driver-info-row {
    display: flex;
    flex-wrap: wrap;
    gap: 1rem;
    margin-bottom: 1.5rem;
  }

  .info-banner {
    display: flex;
    align-items: center;
    gap: 1rem;
    padding: 0.75rem 1.5rem;
    background: #1a1a1a;
    border: 1px solid #333;
    border-radius: 8px;
    flex: 1;
    min-width: 300px;
  }

  .banner-label {
    color: #aaa;
    font-size: 0.9rem;
    text-transform: uppercase;
    letter-spacing: 1px;
    white-space: nowrap;
  }

  .tyre-badge {
    padding: 0.3rem 0.8rem;
    border-radius: 4px;
    font-weight: bold;
    font-size: 0.9rem;
    color: #000;
    white-space: nowrap;
  }

  .pit-tags-container {
    display: flex;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .pit-tag {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    background: #222;
    border: 1px solid #444;
    padding: 0.3rem 0.6rem;
    border-radius: 4px;
    font-size: 0.85rem;
    color: #ddd;
    white-space: nowrap;
  }

  .no-pit {
    color: #888;
    border-style: dashed;
  }

  .tyre-badge.soft {
    background-color: #ff2800;
    color: white;
  }
  .tyre-badge.medium {
    background-color: #f5d036;
    color: black;
  }
  .tyre-badge.hard {
    background-color: #ffffff;
    color: black;
  }

  .error-banner {
    background: #3a0000;
    color: #ff6b6b;
    padding: 1rem;
    border-radius: 8px;
    margin-bottom: 1.5rem;
    text-align: center;
    font-weight: bold;
  }

  .chart-wrapper {
    background: #141414;
    border: 1px solid #222;
    border-radius: 12px;
    padding: 1.5rem;
    height: 65vh;
    min-height: 500px;
    display: flex;
    flex-direction: column;
  }

  .chart-header-bar {
    display: flex;
    justify-content: flex-end;
    margin-bottom: 1rem;
  }

  .toggle-switch {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    cursor: pointer;
    font-size: 0.9rem;
    color: #aaa;
  }

  .toggle-switch input {
    accent-color: #e10600;
    cursor: pointer;
  }

  .chart-container {
    flex-grow: 1;
    width: 100%;
    min-height: 0;
  }

  .placeholder-box {
    height: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    border: 1px dashed #333;
    border-radius: 8px;
    color: #555;
    font-family: monospace;
  }

  .comparison-wrapper {
    background: #141414;
    border: 1px solid #222;
    border-radius: 12px;
    padding: 1.5rem;
    margin-top: 1rem;
  }

  .comparison-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 1rem;
    margin-bottom: 1rem;
  }

  .metric-boxes {
    display: flex;
    gap: 0.75rem;
    flex-wrap: wrap;
  }

  .metric-box {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    padding: 0.6rem 1rem;
    background: #1a1a1a;
    border: 1px solid #333;
    border-radius: 8px;
    min-width: 200px;
  }

  .metric-label {
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 1px;
    color: #888;
  }

  .metric-value {
    font-size: 1.6rem;
    font-weight: bold;
    font-family: monospace;
    color: #fff;
    margin: 0.1rem 0;
  }

  .table-scroll {
    max-height: 400px;
    overflow-y: auto;
    border: 1px solid #222;
    border-radius: 6px;
  }

  .comparison-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.9rem;
    font-family: monospace;
  }

  .comparison-table thead {
    position: sticky;
    top: 0;
    background: #1a1a1a;
    z-index: 1;
  }

  .comparison-table th {
    text-align: right;
    padding: 0.75rem 1rem;
    color: #aaa;
    font-weight: 600;
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border-bottom: 1px solid #333;
  }

  .comparison-table th:first-child {
    text-align: left;
  }

  .comparison-table td {
    text-align: right;
    padding: 0.6rem 1rem;
    color: #ddd;
    border-bottom: 1px solid #222;
  }

  .comparison-table tbody tr:hover {
    background: #1a1a1a;
  }

  .comparison-table td.lap-cell {
    text-align: left;
    color: #888;
    font-weight: 600;
  }

  .comparison-table tr.pit-row td {
    color: #777;
    font-style: italic;
  }

  .pit-marker {
    display: inline-block;
    margin-left: 0.5rem;
    padding: 0.1rem 0.4rem;
    font-size: 0.7rem;
    background: #333;
    color: #bbb;
    border-radius: 3px;
    letter-spacing: 0.5px;
    font-weight: 600;
  }
</style>
