/* ParkWise Administrator Dashboard & Benchmark Lab Logic */

const AdminApp = {
  token: localStorage.getItem('pw_admin_token') || null,
  user: null,
  dashboard: null,
  selectedFacilityId: null,
  lastBenchmarks: null,

  async init() {
    if (this.token) {
      try {
        const me = await this.api('/api/auth/me');
        if (me.role !== 'ADMIN') throw new Error('Not admin');
        this.user = me;
        await this.enterDashboard();
        return;
      } catch {
        this.token = null;
        localStorage.removeItem('pw_admin_token');
      }
    }
    this.showLogin();
  },

  toast(msg, type = 'info') {
    const box = document.getElementById('toastBox');
    const div = document.createElement('div');
    div.className = `toast ${type}`;
    div.textContent = msg;
    box.appendChild(div);
    setTimeout(() => div.remove(), 3500);
  },

  async api(url, opts = {}) {
    const headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
    if (this.token) headers['Authorization'] = `Bearer ${this.token}`;
    const res = await fetch(url, { ...opts, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || 'Request failed');
    return data;
  },

  quickFill() {
    document.getElementById('adminEmail').value = 'admin@parkwise.edu.pk';
    document.getElementById('adminPass').value = 'Admin@123';
  },

  async handleLogin(e) {
    e.preventDefault();
    try {
      const data = await this.api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({
          email: document.getElementById('adminEmail').value,
          password: document.getElementById('adminPass').value
        })
      });
      if (data.user.role !== 'ADMIN') {
        throw new Error('This account does not have Administrator privileges.');
      }
      this.token = data.access_token;
      this.user = data.user;
      localStorage.setItem('pw_admin_token', this.token);
      await this.enterDashboard();
      this.toast('Signed in as Administrator', 'success');
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  logout() {
    this.token = null;
    this.user = null;
    localStorage.removeItem('pw_admin_token');
    this.showLogin();
  },

  showLogin() {
    document.getElementById('adminAuth').classList.remove('hidden');
    document.getElementById('adminShell').classList.add('hidden');
  },

  async enterDashboard() {
    document.getElementById('adminAuth').classList.add('hidden');
    document.getElementById('adminShell').classList.remove('hidden');
    document.getElementById('adminUserLabel').textContent = this.user.full_name;
    await this.refreshAll();
    await this.loadAlgorithmCatalog();
  },

  switchSection(sec) {
    document.querySelectorAll('.admin-sec').forEach(s => s.classList.add('hidden'));
    document.getElementById(`sec-${sec}`).classList.remove('hidden');
    document.querySelectorAll('.admin-nav-btn').forEach(b => b.classList.toggle('active', b.dataset.sec === sec));
    const titles = {
      overview: 'Dashboard Overview',
      facilities: 'Facility Management',
      floors: 'Floor Management & Greedy Load Balancing',
      slots: 'Slot Management & Live Search Lab',
      reservations: 'Reservation Management',
      analytics: 'Occupancy & Prediction Analytics',
      benchmarks: 'DAA Algorithm Benchmarking & Analysis',
      reports: 'System & Benchmark Reports'
    };
    document.getElementById('pageTitle').textContent = titles[sec] || 'Dashboard';
    if (sec === 'slots') this.loadAdminSlots();
    if (sec === 'analytics') this.loadPredictions();
    if (sec === 'reports') this.renderReportPreview();
  },

  async changeFacility(facId) {
    this.selectedFacilityId = facId;
    await this.refreshAll();
  },

  async refreshAll() {
    const q = this.selectedFacilityId ? `?facility_id=${this.selectedFacilityId}` : '';
    const d = await this.api(`/api/admin/dashboard${q}`);
    this.dashboard = d;
    if (!this.selectedFacilityId && d.selected_facility) {
      this.selectedFacilityId = d.selected_facility.id;
    }

    const facSel = document.getElementById('adminFacSelect');
    facSel.innerHTML = d.facilities.map(f => `<option value="${f.id}">${f.name}</option>`).join('');
    if (this.selectedFacilityId) facSel.value = this.selectedFacilityId;

    this.renderOverview(d);
    this.renderFacilities(d);
    this.renderFloors(d);
    this.renderReservations(d);
    await this.loadAdminSlots();
    await this.loadPredictions();
    this.renderReportPreview();
  },

  renderOverview(d) {
    const k = d.global_kpis;
    document.getElementById('adminKpis').innerHTML = `
      <div class="card"><div class="kpi-lbl">Total Slots</div><div class="kpi-val">${k.total_slots}</div></div>
      <div class="card"><div class="kpi-lbl">Available Slots</div><div class="kpi-val" style="color:var(--slot-avail-fg);">${k.available_slots}</div></div>
      <div class="card"><div class="kpi-lbl">Occupied / Reserved</div><div class="kpi-val" style="color:var(--slot-res-fg);">${k.occupied_slots} / ${k.reserved_slots}</div></div>
      <div class="card"><div class="kpi-lbl">Global Occupancy</div><div class="kpi-val" style="color:var(--blue-600);">${k.occupancy_pct}%</div></div>
    `;

    const floors = d.selected_facility ? d.selected_facility.floors : [];
    ParkCharts.renderBarChart(
      'chartFloorUtil',
      floors.map(f => ({
        label: `F${f.floor_level}`,
        value: f.utilization_pct,
        color: f.utilization_pct >= 80 ? '#ef4444' : (f.utilization_pct >= 55 ? '#f97316' : '#2563eb')
      })),
      { unit: '%' }
    );

    ParkCharts.renderLineChart(
      'chartHourlyTrend',
      d.hourly_occupancy_trend.map(h => ({ label: `${h.hour_bucket}h`, value: h.avg_occ_pct })),
      { xKey: 'label', yKey: 'value', unit: '%' }
    );

    const hi = d.hash_index_stats;
    document.getElementById('hashIndexCard').innerHTML = `
      Indexed Slots: <strong>${hi.indexed_slots}</strong> &nbsp;|&nbsp;
      Hash Table Load Factor: <strong>${hi.load_factor}</strong> &nbsp;|&nbsp;
      Total Insert Collisions: <strong>${hi.collisions}</strong> &nbsp;|&nbsp;
      Expected Lookup Complexity: <strong>O(1)</strong>
    `;
  },

  renderFacilities(d) {
    document.getElementById('adminFacilitiesList').innerHTML = d.facilities.map(f => `
      <div style="border:1px solid var(--border);border-radius:10px;padding:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>${f.name}</strong>
          <span class="badge badge-navy">${f.code}</span>
        </div>
        <div style="font-size:0.8rem;color:var(--muted);margin:4px 0;">${f.address}</div>
        <div style="font-size:0.82rem;">Floors: <strong>${f.total_floors}</strong> • Total Slots: <strong>${f.total_slots}</strong> • Available: <strong>${f.available_slots}</strong></div>
      </div>
    `).join('');
  },

  renderFloors(d) {
    const floors = d.selected_facility ? d.selected_facility.floors : [];
    document.getElementById('adminFloorsBody').innerHTML = floors.map(f => `
      <tr>
        <td><strong>${f.name}</strong><br/><span style="font-size:0.75rem;color:var(--muted);">${f.distance_from_entrance}m from gate</span></td>
        <td>${f.available_capacity} free / ${f.total_capacity}</td>
        <td><strong>${f.utilization_pct}%</strong></td>
        <td><span class="badge badge-navy">${f.greedy_score}</span><br/><span style="font-size:0.74rem;color:var(--muted);">${f.greedy_reason}</span></td>
        <td>${f.is_restricted ? '<span class="badge badge-occupied">Restricted</span>' : '<span class="badge badge-available">Open</span>'}</td>
        <td>
          <button class="btn btn-outline btn-sm" onclick="AdminApp.toggleFloorRestriction('${f.id}', ${!f.is_restricted})">
            ${f.is_restricted ? 'Unrestrict' : 'Restrict'}
          </button>
        </td>
      </tr>
    `).join('');

    const slotFloorSel = document.getElementById('newSlotFloor');
    const filterSel = document.getElementById('adminSlotFloorFilter');
    const prevFilter = filterSel.value;
    slotFloorSel.innerHTML = floors.map(f => `<option value="${f.id}">${f.name}</option>`).join('');
    filterSel.innerHTML = `<option value="">All Floors</option>` + floors.map(f => `<option value="${f.id}">${f.name}</option>`).join('');
    filterSel.value = prevFilter;
  },

  async createFacility(e) {
    e.preventDefault();
    try {
      const res = await this.api('/api/admin/facilities', {
        method: 'POST',
        body: JSON.stringify({
          code: document.getElementById('newFacCode').value,
          name: document.getElementById('newFacName').value,
          address: document.getElementById('newFacAddr').value,
          description: document.getElementById('newFacDesc').value
        })
      });
      this.selectedFacilityId = res.id;
      this.toast(`Facility ${res.name} created!`, 'success');
      e.target.reset();
      await this.refreshAll();
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async createFloor(e) {
    e.preventDefault();
    try {
      await this.api('/api/admin/floors', {
        method: 'POST',
        body: JSON.stringify({
          facility_id: this.selectedFacilityId,
          floor_level: Number(document.getElementById('newFloorLvl').value),
          name: document.getElementById('newFloorName').value,
          distance_from_entrance: Number(document.getElementById('newFloorDist').value)
        })
      });
      this.toast('Floor & navigation ramp added!', 'success');
      e.target.reset();
      await this.refreshAll();
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async toggleFloorRestriction(floorId, restrict) {
    try {
      await this.api(`/api/admin/floors/${floorId}/restriction`, {
        method: 'PATCH',
        body: JSON.stringify({ is_restricted: restrict })
      });
      this.toast(restrict ? 'Floor restricted' : 'Floor opened', 'success');
      await this.refreshAll();
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async loadAdminSlots() {
    if (!this.selectedFacilityId) return;
    const floorId = document.getElementById('adminSlotFloorFilter').value;
    const sortBy = document.getElementById('adminSlotSortBy').value;
    const sortAlgo = document.getElementById('adminSlotSortAlgo').value;
    const q = new URLSearchParams({ sort_by: sortBy, sort_algo: sortAlgo });
    if (floorId) q.set('floor_id', floorId);

    const data = await this.api(`/api/facilities/${this.selectedFacilityId}/slots?${q.toString()}`);
    document.getElementById('slotSortMeta').textContent =
      `Sorted ${data.count} slots using ${data.sort_algorithm} in ${data.sort_time_ms} ms.`;

    document.getElementById('adminSlotsBody').innerHTML = data.slots.map(s => {
      const cls = s.status === 'AVAILABLE' ? 'badge-available' : (s.status === 'OCCUPIED' ? 'badge-occupied' : (s.status === 'RESERVED' ? 'badge-reserved' : 'badge-maintenance'));
      return `
        <tr>
          <td><strong>${s.slot_code}</strong></td>
          <td>${s.floor_name}</td>
          <td>${s.slot_type}</td>
          <td>${s.distance_from_entrance} m</td>
          <td><span class="badge ${cls}">${s.status}</span></td>
          <td>
            <select onchange="AdminApp.updateSlotStatus('${s.id}', this.value)" style="padding:5px 8px;border:1px solid var(--border);border-radius:6px;">
              ${['AVAILABLE', 'OCCUPIED', 'RESERVED', 'MAINTENANCE'].map(st => `<option value="${st}" ${s.status === st ? 'selected' : ''}>${st}</option>`).join('')}
            </select>
          </td>
        </tr>
      `;
    }).join('');
  },

  async createSlot(e) {
    e.preventDefault();
    try {
      await this.api('/api/admin/slots', {
        method: 'POST',
        body: JSON.stringify({
          facility_id: this.selectedFacilityId,
          floor_id: document.getElementById('newSlotFloor').value,
          slot_code: document.getElementById('newSlotCode').value,
          slot_type: document.getElementById('newSlotType').value,
          is_covered: document.getElementById('newSlotCov').checked,
          has_ev_charger: document.getElementById('newSlotEv').checked,
          near_elevator: document.getElementById('newSlotElev').checked,
          distance_from_entrance: Number(document.getElementById('newSlotDist').value)
        })
      });
      this.toast('Slot added and indexed!', 'success');
      e.target.reset();
      await this.refreshAll();
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async updateSlotStatus(slotId, status) {
    try {
      await this.api(`/api/admin/slots/${slotId}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ status })
      });
      this.toast(`Slot status updated to ${status}`, 'success');
      await this.refreshAll();
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async runLiveSlotSearch() {
    const code = document.getElementById('slotSearchInput').value.trim();
    if (!code) return;
    try {
      const res = await this.api(`/api/admin/search-slot?slot_code=${encodeURIComponent(code)}`);
      const c = res.comparisons;
      document.getElementById('liveSearchResult').innerHTML = `
        <div style="border:1px solid var(--border);border-radius:9px;padding:12px;background:#f8fafc;">
          <div style="margin-bottom:8px;">
            Query: <strong>${res.query}</strong> across <strong>${res.collection_size}</strong> live slots —
            ${res.found ? `<span class="badge badge-available">Found: ${res.slot.slot_code} (${res.slot.status})</span>` : '<span class="badge badge-occupied">Not Found</span>'}
          </div>
          <div class="grid-3">
            <div class="card"><strong>Hash Table</strong><div>${c.hash_table.time_us} µs • ${c.hash_table.comparisons} lookup • ${c.hash_table.complexity}</div></div>
            <div class="card"><strong>Binary Search</strong><div>${c.binary_search.time_us} µs • ${c.binary_search.comparisons} comps • ${c.binary_search.complexity}</div></div>
            <div class="card"><strong>Linear Search</strong><div>${c.linear_search.time_us} µs • ${c.linear_search.comparisons} comps • ${c.linear_search.complexity}</div></div>
          </div>
        </div>
      `;
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  renderReservations(d) {
    document.getElementById('adminReservationsBody').innerHTML = d.recent_reservations.map(r => {
      const cls = r.status === 'ACTIVE' ? 'badge-reserved' : (r.status === 'COMPLETED' ? 'badge-available' : 'badge-maintenance');
      return `
        <tr>
          <td style="font-family:monospace;font-size:0.78rem;">${r.id}</td>
          <td>${r.driver_name}<br/><span style="font-size:0.74rem;color:var(--muted);">${r.driver_email}</span></td>
          <td><strong>${r.slot_code}</strong></td>
          <td>${r.facility_name}<br/><span style="font-size:0.74rem;color:var(--muted);">${r.floor_name}</span></td>
          <td>${r.vehicle_type}</td>
          <td><span class="badge ${cls}">${r.status}</span></td>
          <td>${r.status === 'ACTIVE' ? `<button class="btn btn-danger btn-sm" onclick="AdminApp.cancelReservation('${r.id}')">Force Cancel</button>` : '—'}</td>
        </tr>
      `;
    }).join('');
  },

  async cancelReservation(resId) {
    try {
      await this.api(`/api/admin/reservations/${resId}/cancel`, { method: 'POST' });
      this.toast('Reservation cancelled by admin', 'success');
      await this.refreshAll();
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async loadPredictions() {
    if (!this.selectedFacilityId) return;
    const data = await this.api(`/api/predictions/${this.selectedFacilityId}?hours_ahead=6`);
    ParkCharts.renderLineChart(
      'chartPrediction',
      data.horizon.map(h => ({ label: `+${h.hours_ahead}h`, value: h.predicted_occupancy_pct })),
      { xKey: 'label', yKey: 'value', unit: '%', color: '#2563eb' }
    );

    const rows = [];
    data.horizon.forEach(h => {
      h.floors.forEach(fl => {
        rows.push(`
          <tr>
            <td><strong>+${h.hours_ahead}h</strong> (${h.target_hour})</td>
            <td>${fl.floor_name}</td>
            <td>${fl.actual_available_now}</td>
            <td><strong>~${fl.predicted_available_slots}</strong></td>
            <td>${fl.predicted_occupancy_pct}%</td>
            <td>${fl.sample_count}</td>
            <td><span class="badge badge-navy">${fl.reliability} (${fl.confidence_score})</span></td>
          </tr>
        `);
      });
    });
    document.getElementById('adminPredictionBody').innerHTML = rows.join('');
  },

  async loadAlgorithmCatalog() {
    const data = await this.api('/api/admin/algorithms/catalog');
    document.getElementById('algoCatalogBody').innerHTML = data.algorithms.map(a => `
      <tr>
        <td><strong>${a.name}</strong></td>
        <td>${a.problem}</td>
        <td>${a.data_structure}</td>
        <td><code>${a.best_time}</code></td>
        <td><code>${a.average_time}</code></td>
        <td><code>${a.worst_time}</code></td>
        <td><code>${a.auxiliary_space}</code></td>
        <td style="font-size:0.78rem;">${a.rationale}</td>
      </tr>
    `).join('');
  },

  async runBenchmarks() {
    const btn = document.getElementById('btnRunBench');
    btn.disabled = true;
    btn.textContent = 'Running real benchmarks...';
    try {
      const res = await this.api('/api/admin/benchmarks/run', {
        method: 'POST',
        body: JSON.stringify({
          suite: 'all',
          distribution: document.getElementById('benchDist').value,
          include_50k: document.getElementById('bench50k').checked,
          facility_id: this.selectedFacilityId
        })
      });
      this.lastBenchmarks = res;
      this.renderBenchmarkResults(res);
      this.toast('Benchmark suite completed & verified!', 'success');
    } catch (err) {
      this.toast(err.message, 'error');
    } finally {
      btn.disabled = false;
      btn.textContent = 'Run Full Benchmark Suite';
    }
  },

  renderBenchmarkResults(res) {
    // 1. Sorting chart
    const sortGroups = res.sizes.map(sz => {
      const rows = res.sorting.filter(r => r.size === sz);
      return {
        label: `N=${sz}`,
        'Heap Sort': rows.find(r => r.algorithm.startsWith('Heap'))?.time_ms || 0,
        'Merge Sort': rows.find(r => r.algorithm.startsWith('Merge'))?.time_ms || 0,
        'Quick Sort': rows.find(r => r.algorithm.startsWith('Quick'))?.time_ms || 0
      };
    });
    ParkCharts.renderGroupedBarChart(
      'chartBenchSort',
      sortGroups,
      ['Heap Sort', 'Merge Sort', 'Quick Sort'],
      ['#1e3a8a', '#2563eb', '#22c55e'],
      { unit: 'ms' }
    );

    // 2. Recommendation Top-K vs Full Sort chart
    const recGroups = res.sizes.map(sz => {
      const rows = res.recommendation.filter(r => r.size === sz);
      return {
        label: `N=${sz}`,
        'Bounded Min-Heap Top-5': rows.find(r => r.algorithm.includes('Bounded'))?.time_ms || 0,
        'Full Heap Sort': rows.find(r => r.algorithm.includes('Full'))?.time_ms || 0
      };
    });
    ParkCharts.renderGroupedBarChart(
      'chartBenchRec',
      recGroups,
      ['Bounded Min-Heap Top-5', 'Full Heap Sort'],
      ['#2563eb', '#f97316'],
      { unit: 'ms' }
    );

    // 3. Searching chart (µs per query)
    const searchGroups = res.sizes.map(sz => {
      const rows = res.searching.filter(r => r.size === sz);
      return {
        label: `N=${sz}`,
        'Hash Lookup': rows.find(r => r.algorithm.includes('Hash'))?.avg_query_us || 0,
        'Binary Search': rows.find(r => r.algorithm.includes('Binary'))?.avg_query_us || 0,
        'Linear Search': rows.find(r => r.algorithm.includes('Linear'))?.avg_query_us || 0
      };
    });
    ParkCharts.renderGroupedBarChart(
      'chartBenchSearch',
      searchGroups,
      ['Hash Lookup', 'Binary Search', 'Linear Search'],
      ['#22c55e', '#2563eb', '#ef4444'],
      { unit: 'µs' }
    );

    // 4. Pathfinding table
    document.getElementById('benchPathBody').innerHTML = res.pathfinding.map(p => `
      <tr>
        <td>${p.scenario} <span style="font-size:0.74rem;color:var(--muted);">(V=${p.vertices})</span></td>
        <td><strong>${p.astar_nodes_explored}</strong></td>
        <td>${p.dijkstra_nodes_explored}</td>
        <td>${p.astar_time_ms}</td>
        <td>${p.dijkstra_time_ms}</td>
        <td><span class="badge ${p.cost_match ? 'badge-available' : 'badge-occupied'}">${p.cost_match ? `Yes (${p.astar_distance}m)` : 'Mismatch'}</span></td>
      </tr>
    `).join('');

    // 5. Raw table
    const rawRows = [];
    res.sorting.forEach(r => rawRows.push(`<tr><td>Sorting (${r.distribution})</td><td>${r.algorithm}</td><td>${r.size}</td><td>${r.time_ms} ms</td><td><code>${r.theoretical_time}</code></td><td><code>${r.auxiliary_space}</code></td><td>${r.verified_sorted ? 'PASS' : 'FAIL'}</td></tr>`));
    res.searching.forEach(r => rawRows.push(`<tr><td>Searching</td><td>${r.algorithm}</td><td>${r.size}</td><td>${r.avg_query_us} µs/query</td><td><code>${r.theoretical_time}</code></td><td><code>${r.auxiliary_space}</code></td><td>${r.hits_verified ? 'PASS' : 'FAIL'}</td></tr>`));
    res.recommendation.forEach(r => rawRows.push(`<tr><td>Recommendation</td><td>${r.algorithm}</td><td>${r.size}</td><td>${r.time_ms} ms</td><td><code>${r.theoretical_time}</code></td><td><code>${r.auxiliary_space}</code></td><td>${r.matches_full_sort ? 'PASS' : 'FAIL'}</td></tr>`));
    document.getElementById('benchRawBody').innerHTML = rawRows.join('');
  },

  renderReportPreview() {
    if (!this.dashboard) return;
    const k = this.dashboard.global_kpis;
    const f = this.dashboard.selected_facility;
    document.getElementById('reportPreview').innerHTML = `
      <strong>ParkWise Operational Snapshot (${new Date().toLocaleString()})</strong><br/>
      Global Capacity: ${k.total_slots} slots • Available: ${k.available_slots} • Occupied: ${k.occupied_slots} • Reserved: ${k.reserved_slots} (${k.occupancy_pct}%)<br/>
      Selected Facility: ${f ? f.name : '—'} • Benchmarks Run: ${this.lastBenchmarks ? 'Yes' : 'Not yet (run in Algorithm Benchmarks tab)'}
    `;
  },

  exportJsonReport() {
    const payload = {
      generated_at: new Date().toISOString(),
      dashboard: this.dashboard,
      benchmarks: this.lastBenchmarks
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `parkwise-report-${Date.now()}.json`;
    a.click();
  },

  exportCsvOccupancy() {
    if (!this.dashboard || !this.dashboard.selected_facility) return;
    const lines = ['floor_level,floor_name,total_capacity,available_capacity,occupied_slots,reserved_slots,utilization_pct,greedy_score'];
    this.dashboard.selected_facility.floors.forEach(f => {
      lines.push(`${f.floor_level},"${f.name}",${f.total_capacity},${f.available_capacity},${f.occupied_slots},${f.reserved_slots},${f.utilization_pct},${f.greedy_score}`);
    });
    const blob = new Blob([lines.join('\n')], { type: 'text/csv' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `parkwise-floors-${Date.now()}.csv`;
    a.click();
  }
};

document.addEventListener('DOMContentLoaded', () => AdminApp.init());
