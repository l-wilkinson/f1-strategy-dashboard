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
  import annotationPlugin from "chartjs-plugin-annotation";

  ChartJS.register(
    Title,
    Tooltip,
    Legend,
    LineElement,
    LinearScale,
    PointElement,
    CategoryScale,
    annotationPlugin,
  );

  let selectedYear = 2025;
  let availableYears = [2023, 2024, 2025, 2026];
  let availableRaces = [];
  let selectedSessionKey = null;
  let loadingRaces = false;
  let loadingTelemetry = false;
  let driverStats = null;
  let errorMsg = null;

  let lapTimeChartData = null;
  let lapTimeChartOptions = null;

  let availableDrivers = [];
  let selectedDrivers = [];
  let showPitStops = false;

  async function fetchCalendar() {
    loadingRaces = true;
    errorMsg = null;
    selectedSessionKey = null;
    driverStats = null;
    lapTimeChartData = null;
    availableDrivers = [];
    selectedDrivers = [];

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
      availableRaces = data.races;
    } catch (err) {
      errorMsg = "Failed to load calendar.";
    } finally {
      loadingRaces = false;
    }
  }

  async function fetchRaceData() {
    loadingTelemetry = true;
    errorMsg = null;
    lapTimeChartData = null;

    try {
      const response = await fetch(
        `http://localhost:8000/api/analysis/${selectedSessionKey}`,
      );
      if (!response.ok) {
        const err = await response.json();
        errorMsg = err.detail || "Failed to fetch telemetry.";
        driverStats = null;
        return;
      }
      driverStats = await response.json();

      // Driver sorting logic adapted from Google Gemini (2026)
      availableDrivers = Object.keys(driverStats.drivers_times).sort((a, b) => {
        const teamA = driverStats.driver_details[a]?.team || "Unknown";
        const teamB = driverStats.driver_details[b]?.team || "Unknown";
        if (teamA < teamB) return -1;
        if (teamA > teamB) return 1;
        return parseInt(a) - parseInt(b);
      });

      selectedDrivers = [...availableDrivers];
    } catch (err) {
      errorMsg = "Failed to fetch telemetry.";
    } finally {
      loadingTelemetry = false;
    }
  }

  // Chart rebuild logic adapted from Google Gemini (2026)
  $: if (driverStats) {
    const xLabels = Array.from(
      { length: driverStats.total_laps },
      (_, i) => `Lap ${i + 1}`,
    );
    let pitAnnotations = {};
    const datasets = [];

    for (const driverNumber of selectedDrivers) {
      const driverLaps = driverStats.drivers_times[driverNumber];
      const driverDetails = driverStats.driver_details[driverNumber];

      if (showPitStops && driverStats.pit_stops) {
        const pitLaps = driverStats.pit_stops[driverNumber] || [];
        for (const pitLap of pitLaps) {
          if (pitLap <= driverStats.total_laps) {
            pitAnnotations[`pit_${driverNumber}_lap${pitLap}`] = {
              type: "line",
              xMin: `Lap ${pitLap}`,
              xMax: `Lap ${pitLap}`,
              borderColor: driverDetails.colour,
              borderWidth: 1.5,
              borderDash: [5, 5],
            };
          }
        }
      }

      datasets.push({
        label: driverDetails.acronym,
        data: driverLaps.map((lap) => ({
          x: `Lap ${lap.lap_number}`,
          y: lap.lap_duration,
        })),
        borderColor: driverDetails.colour,
        tension: 0.3,
        pointRadius: 2,
        borderWidth: 2,
      });
    }

    lapTimeChartData = { labels: xLabels, datasets };

    lapTimeChartOptions = {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 400 },
      plugins: {
        legend: { display: false },
        title: {
          display: true,
          text: "Race Pace Telemetry",
          color: "#ffffff",
          font: { size: 18, family: "monospace" },
          padding: { bottom: 20 },
        },
        annotation: { annotations: pitAnnotations },
      },
      scales: {
        x: {
          ticks: {
            color: "#888",
            maxRotation: 90,
            minRotation: 90,
            font: { size: 10 },
          },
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

  function selectAll() {
    selectedDrivers = [...availableDrivers];
  }
  function clearAll() {
    selectedDrivers = [];
  }

  onMount(() => {
    fetchCalendar();
  });
</script>

<main>
  <header>
    <h1>Lap Time Analysis</h1>
  </header>

  <div class="control-panel">
    <div class="input-group">
      <label for="year-picker">Season</label>
      <select
        id="year-picker"
        bind:value={selectedYear}
        on:change={fetchCalendar}
      >
        {#each availableYears as year}
          <option value={year}>{year}</option>
        {/each}
      </select>
    </div>

    <div class="input-group">
      <label for="race-picker">Grand Prix</label>
      <select
        id="race-picker"
        bind:value={selectedSessionKey}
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

    <button
      class="analyse-btn"
      on:click={fetchRaceData}
      disabled={!selectedSessionKey || loadingTelemetry}
    >
      {loadingTelemetry ? "Fetching Data..." : "Load Telemetry"}
    </button>
  </div>

  {#if errorMsg}
    <div class="error-banner">{errorMsg}</div>
  {/if}

  <div class="dashboard-column">
    {#if driverStats}
      <div class="filter-section">
        <div class="driver-header">
          <div class="header-left">
            <h3>Grid Filter</h3>
            <label class="toggle-switch">
              <input type="checkbox" bind:checked={showPitStops} />
              <span>Show Pit Stop Lines</span>
            </label>
          </div>
          <div class="bulk-actions">
            <button class="small-btn" on:click={selectAll}>All</button>
            <button class="small-btn clear-btn" on:click={clearAll}>None</button
            >
          </div>
        </div>

        <div class="checkbox-list">
          {#each availableDrivers as driver}
            <label
              class="driver-checkbox"
              class:selected={selectedDrivers.includes(driver)}
            >
              <input
                type="checkbox"
                value={driver}
                bind:group={selectedDrivers}
              />
              <span
                class="color-swatch"
                style="background-color: {driverStats.driver_details[driver]
                  .colour};"
              ></span>
              <span class="driver-name"
                >{driverStats.driver_details[driver].acronym}</span
              >
            </label>
          {/each}
        </div>
      </div>
    {/if}

    {#if lapTimeChartData && selectedDrivers.length > 0}
      <div class="chart-section" style="height: 75vh;">
        <div class="chart-container">
          <Line data={lapTimeChartData} options={lapTimeChartOptions} />
        </div>
      </div>
    {:else}
      <div class="chart-section">
        <div class="empty-state">
          <p>
            {driverStats
              ? "Select drivers to view telemetry."
              : "Select a Grand Prix to load data."}
          </p>
        </div>
      </div>
    {/if}
  </div>
</main>

<!-- Styling generated by Google Gemini (2026) -->
<style>
  :global(body) {
    background-color: #0a0a0a;
    color: #e0e0e0;
    margin: 0;
    padding: 0;
    overflow-x: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
      Helvetica, Arial, sans-serif;
  }

  main {
    padding: 1.5rem 2rem;
    width: 100%;
    max-width: 100vw;
    box-sizing: border-box;
  }

  header {
    margin-bottom: 1.5rem;
  }
  h1 {
    margin: 0;
    font-size: 2rem;
    color: #ffffff;
  }

  .control-panel {
    background: #141414;
    padding: 1.5rem;
    border-radius: 12px;
    margin-bottom: 2rem;
    display: flex;
    gap: 1.5rem;
    align-items: flex-end;
    border: 1px solid #222;
  }
  .input-group {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    flex: 1;
    max-width: 300px;
  }
  label {
    font-size: 0.85rem;
    text-transform: uppercase;
    letter-spacing: 1px;
    color: #888;
    font-weight: 600;
  }

  select,
  .analyse-btn {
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

  .analyse-btn {
    background: #e10600;
    color: white;
    font-weight: bold;
    cursor: pointer;
    transition: 0.2s;
    border: none;
    padding: 0.75rem 2rem;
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

  .dashboard-column {
    display: flex;
    flex-direction: column;
    gap: 1.5rem;
  }

  .filter-section {
    background: #141414;
    border: 1px solid #222;
    border-radius: 12px;
    padding: 1.5rem;
  }
  .driver-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 1rem;
    padding-bottom: 0.5rem;
    border-bottom: 1px solid #222;
  }

  .header-left {
    display: flex;
    align-items: center;
    gap: 2rem;
  }
  .driver-header h3 {
    margin: 0;
    font-size: 1.1rem;
    color: #fff;
  }

  .toggle-switch {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    cursor: pointer;
    font-size: 0.9rem;
    color: #aaa;
    text-transform: none;
    font-weight: normal;
  }
  .toggle-switch input {
    accent-color: #e10600;
    cursor: pointer;
  }

  .bulk-actions {
    display: flex;
    gap: 0.5rem;
  }
  .small-btn {
    background: #333;
    color: #e0e0e0;
    border: none;
    padding: 0.4rem 0.8rem;
    border-radius: 4px;
    cursor: pointer;
    font-size: 0.8rem;
  }
  .small-btn:hover {
    background: #444;
  }
  .clear-btn {
    color: #ff4444;
  }

  .checkbox-list {
    display: flex;
    flex-wrap: wrap;
    gap: 0.75rem;
  }

  .driver-checkbox {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    cursor: pointer;
    padding: 0.5rem 1rem;
    background: #222;
    border: 1px solid #333;
    border-radius: 20px;
    color: #888;
    transition: all 0.2s ease;
    user-select: none;
  }
  .driver-checkbox input[type="checkbox"] {
    display: none;
  }
  .driver-checkbox.selected {
    background: #2a2a2a;
    border-color: #555;
    color: #fff;
  }

  .color-swatch {
    display: inline-block;
    width: 12px;
    height: 12px;
    border-radius: 50%;
  }
  .driver-name {
    font-family: monospace;
    font-size: 1rem;
    font-weight: bold;
  }

  .chart-section {
    background: #141414;
    border: 1px solid #222;
    border-radius: 12px;
    padding: 1.5rem;
    min-height: 500px;
    display: flex;
    flex-direction: column;
  }
  .chart-container {
    height: 100%;
    width: 100%;
  }

  .empty-state {
    height: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    color: #555;
  }
  .error-banner {
    background: #3a0000;
    color: #ff6b6b;
    padding: 1rem;
    border-radius: 8px;
    margin-bottom: 1rem;
    text-align: center;
    font-weight: bold;
  }
</style>
