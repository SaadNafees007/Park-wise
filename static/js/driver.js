/* ParkWise Driver Mobile Application Logic */

const DriverApp = {
  token: localStorage.getItem('pw_driver_token') || null,
  user: null,
  facilities: [],
  selectedFacilityId: null,
  facilityDetails: null,
  selectedFloorId: null,
  recommendedIds: new Set(),
  currentNav: null,
  floorSlots: [],
  floorNodes: [],

  async init() {
    if (this.token) {
      try {
        const me = await this.api('/api/auth/me');
        this.user = me;
        this.enterApp();
        return;
      } catch {
        this.token = null;
        localStorage.removeItem('pw_driver_token');
      }
    }
    this.showAuth();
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

  switchAuthTab(tab) {
    const isLogin = tab === 'login';
    document.getElementById('loginForm').classList.toggle('hidden', !isLogin);
    document.getElementById('registerForm').classList.toggle('hidden', isLogin);
    document.getElementById('tabLoginBtn').className = isLogin ? 'btn btn-primary btn-sm' : 'btn btn-outline btn-sm';
    document.getElementById('tabRegBtn').className = !isLogin ? 'btn btn-primary btn-sm' : 'btn btn-outline btn-sm';
  },

  quickFill(email, pwd) {
    document.getElementById('loginEmail').value = email;
    document.getElementById('loginPassword').value = pwd;
  },

  async handleLogin(e) {
    e.preventDefault();
    try {
      const data = await this.api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({
          email: document.getElementById('loginEmail').value,
          password: document.getElementById('loginPassword').value
        })
      });
      this.token = data.access_token;
      this.user = data.user;
      localStorage.setItem('pw_driver_token', this.token);
      this.enterApp();
      this.toast(`Welcome back, ${this.user.full_name}`, 'success');
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async handleRegister(e) {
    e.preventDefault();
    try {
      const data = await this.api('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify({
          full_name: document.getElementById('regName').value,
          email: document.getElementById('regEmail').value,
          password: document.getElementById('regPassword').value,
          vehicle_type: document.getElementById('regVehicle').value,
          license_plate: document.getElementById('regPlate').value,
          preferred_preference: document.getElementById('regPref').value
        })
      });
      this.token = data.access_token;
      this.user = data.user;
      localStorage.setItem('pw_driver_token', this.token);
      this.enterApp();
      this.toast('Account created!', 'success');
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  logout() {
    this.token = null;
    this.user = null;
    localStorage.removeItem('pw_driver_token');
    this.showAuth();
  },

  showAuth() {
    document.getElementById('authSection').classList.remove('hidden');
    document.getElementById('appSection').classList.add('hidden');
    document.getElementById('driverNav').classList.add('hidden');
    document.getElementById('btnLogout').classList.add('hidden');
    document.getElementById('driverSubtitle').textContent = 'Smart Parking & A* Navigation';
  },

  async enterApp() {
    document.getElementById('authSection').classList.add('hidden');
    document.getElementById('appSection').classList.remove('hidden');
    document.getElementById('driverNav').classList.remove('hidden');
    document.getElementById('btnLogout').classList.remove('hidden');
    document.getElementById('driverSubtitle').textContent = `${this.user.full_name} • ${this.user.vehicle_type}`;

    // Populate defaults from profile
    document.getElementById('recVehicle').value = this.user.vehicle_type || 'SEDAN';
    document.getElementById('recPref').value = this.user.preferred_preference || 'BALANCED';
    this.populateProfileForm();

    await this.loadFacilities();
    await this.refreshActiveReservation();
  },

  switchView(view) {
    document.querySelectorAll('.driver-view').forEach(v => v.classList.add('hidden'));
    document.getElementById(`view-${view}`).classList.remove('hidden');
    document.querySelectorAll('.driver-nav button').forEach(b => b.classList.remove('active'));
    document.getElementById(`nav-${view}`).classList.add('active');
    if (view === 'map') this.loadFloorMap();
    if (view === 'history') this.loadHistory();
  },

  async loadFacilities() {
    const res = await this.api('/api/facilities');
    this.facilities = res.facilities;
    const sel = document.getElementById('facilitySelect');
    sel.innerHTML = this.facilities.map(f => `<option value="${f.id}">${f.name} (${f.available_slots} free)</option>`).join('');
    if (!this.selectedFacilityId && this.facilities.length > 0) {
      this.selectedFacilityId = this.facilities[0].id;
    }
    sel.value = this.selectedFacilityId;
    await this.selectFacility(this.selectedFacilityId);
  },

  async selectFacility(facId) {
    this.selectedFacilityId = facId;
    this.recommendedIds.clear();
    this.currentNav = null;
    this.facilityDetails = await this.api(`/api/facilities/${facId}`);
    const f = this.facilityDetails;
    document.getElementById('homeFacilityName').textContent = f.name;
    document.getElementById('homeFacilityAddr').textContent = f.address;

    const totalAvail = f.floors.reduce((s, fl) => s + fl.available_capacity, 0);
    const totalBusy = f.floors.reduce((s, fl) => s + fl.occupied_slots + fl.reserved_slots, 0);
    const nextPred = f.floors.reduce((s, fl) => s + fl.next_hour_prediction.predicted_available_slots, 0);
    document.getElementById('kpiAvail').textContent = totalAvail;
    document.getElementById('kpiBusy').textContent = totalBusy;
    document.getElementById('kpiPred').textContent = `~${nextPred} free`;

    document.getElementById('homeFloorList').innerHTML = f.floors.map(fl => {
      const barColor = fl.utilization_pct >= 80 ? '#ef4444' : (fl.utilization_pct >= 55 ? '#f97316' : '#22c55e');
      return `
        <div style="border:1px solid var(--border);border-radius:10px;padding:12px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;flex-wrap:wrap;gap:6px;">
            <strong>${fl.name} ${fl.is_restricted ? '<span class="badge badge-occupied">Restricted</span>' : ''}</strong>
            <span class="badge badge-available">${fl.available_capacity} / ${fl.total_capacity} free</span>
          </div>
          <div style="height:8px;background:#e2e8f0;border-radius:99px;overflow:hidden;margin-bottom:6px;">
            <div style="width:${fl.utilization_pct}%;height:100%;background:${barColor};"></div>
          </div>
          <div style="display:flex;justify-content:space-between;font-size:0.78rem;color:var(--muted);flex-wrap:wrap;gap:6px;">
            <span>Greedy Balance Score: <strong>${fl.greedy_score}</strong> (${fl.greedy_reason})</span>
            <button class="btn btn-outline btn-sm" onclick="DriverApp.openFloorMap('${fl.id}')">View Layout</button>
          </div>
        </div>
      `;
    }).join('');

    // Map floor dropdown
    const mapSel = document.getElementById('mapFloorSelect');
    mapSel.innerHTML = f.floors.map(fl => `<option value="${fl.id}">${fl.name}</option>`).join('');
    if (f.floors.length > 0) this.selectedFloorId = f.floors[0].id;

    // Prediction horizon
    const predData = await this.api(`/api/predictions/${facId}?hours_ahead=3`);
    document.getElementById('predictionCards').innerHTML = predData.horizon.map(h => `
      <div style="border:1px solid var(--border);border-radius:10px;padding:12px;background:#f8fafc;">
        <div style="font-size:0.76rem;color:var(--muted);font-weight:700;">+${h.hours_ahead}H (${h.target_hour})</div>
        <div style="font-size:1.3rem;font-weight:800;color:var(--blue-700);margin:4px 0;">~${h.predicted_total_available} / ${h.total_capacity} free</div>
        <div style="font-size:0.78rem;color:#475569;">Predicted Occupancy: <strong>${h.predicted_occupancy_pct}%</strong></div>
      </div>
    `).join('');
  },

  openFloorMap(floorId) {
    this.selectedFloorId = floorId;
    document.getElementById('mapFloorSelect').value = floorId;
    this.switchView('map');
  },

  async runRecommendation() {
    try {
      const data = await this.api('/api/recommendations', {
        method: 'POST',
        body: JSON.stringify({
          facility_id: this.selectedFacilityId,
          vehicle_type: document.getElementById('recVehicle').value,
          preference: document.getElementById('recPref').value,
          k: Number(document.getElementById('recK').value)
        })
      });

      this.recommendedIds = new Set(data.recommendations.map(r => r.slot_id));
      document.getElementById('recAlgoMeta').textContent =
        `${data.eligible_candidates} eligible evaluated in ${data.execution_time_ms} ms`;

      const gfBox = document.getElementById('greedyFloorNote');
      if (data.recommended_floor) {
        gfBox.classList.remove('hidden');
        gfBox.innerHTML = `<strong>Greedy Floor Load Balancer:</strong> Prioritized <strong>${data.recommended_floor.name}</strong> (Score ${data.recommended_floor.greedy_score}) — ${data.recommended_floor.reason}.`;
      } else {
        gfBox.classList.add('hidden');
      }

      const list = document.getElementById('recommendationResults');
      if (data.recommendations.length === 0) {
        list.innerHTML = `<div class="card">No compatible available slots found for <strong>${data.vehicle_type}</strong>.</div>`;
        return;
      }

      list.innerHTML = data.recommendations.map(r => `
        <div class="card" style="border-left:4px solid var(--blue-600);">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:8px;">
            <div>
              <span class="badge badge-recommended">Rank #${r.rank} • Score ${r.total_score}/100</span>
              <h4 style="margin:6px 0 2px 0;font-size:1.05rem;">${r.slot_code} — ${r.floor_name}</h4>
              <div style="font-size:0.8rem;color:var(--muted);">
                Type: <strong>${r.slot_type}</strong>
                ${r.is_covered ? ' • Covered' : ''}
                ${r.has_ev_charger ? ' • EV Charger' : ''}
                ${r.near_elevator ? ' • Near Elevator' : ''}
              </div>
            </div>
            <div style="text-align:right;">
              <div style="font-weight:700;color:var(--navy-900);">${r.navigation_preview ? r.navigation_preview.distance_meters : r.distance_from_entrance} m</div>
              <div style="font-size:0.74rem;color:var(--muted);">A* route distance</div>
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin:10px 0;font-size:0.76rem;color:#334155;">
            <span>Distance Score: <strong>${r.score_breakdown.distance_score}</strong></span>
            <span>• Floor Util Score: <strong>${r.score_breakdown.utilization_score}</strong></span>
            <span>• Preference Score: <strong>${r.score_breakdown.preference_score}</strong></span>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button class="btn btn-primary btn-sm" onclick="DriverApp.reserveSlot('${r.slot_id}')">Reserve Slot</button>
            <button class="btn btn-outline btn-sm" onclick="DriverApp.navigateToSlot('${r.slot_id}', '${r.floor_id}')">Navigate (A*)</button>
          </div>
        </div>
      `).join('');
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async reserveSlot(slotId) {
    try {
      const vtype = document.getElementById('recVehicle').value || this.user.vehicle_type;
      const res = await this.api('/api/reservations', {
        method: 'POST',
        body: JSON.stringify({ slot_id: slotId, vehicle_type: vtype, duration_minutes: 120 })
      });
      this.toast(`Reserved ${res.slot_code} on ${res.floor_name}!`, 'success');
      await this.selectFacility(this.selectedFacilityId);
      await this.refreshActiveReservation();
      await this.navigateToSlot(slotId, res.floor_id);
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async refreshActiveReservation() {
    const res = await this.api('/api/reservations/my');
    const active = res.reservations.find(r => r.status === 'ACTIVE');
    const banner = document.getElementById('activeReservationBanner');
    if (!active) {
      banner.classList.add('hidden');
      return;
    }
    banner.classList.remove('hidden');
    banner.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
        <div>
          <span class="badge badge-reserved">ACTIVE RESERVATION</span>
          <div style="font-weight:800;font-size:1.05rem;margin-top:4px;">${active.slot_code} • ${active.facility_name}</div>
          <div style="font-size:0.82rem;color:#475569;">${active.floor_name} • Vehicle: ${active.vehicle_type}</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn btn-primary btn-sm" onclick="DriverApp.navigateToSlot('${active.slot_id}', '${active.floor_id}', '${active.facility_id}')">Navigate</button>
          <button class="btn btn-outline btn-sm" onclick="DriverApp.completeReservation('${active.id}')">Complete Park</button>
          <button class="btn btn-danger btn-sm" onclick="DriverApp.cancelReservation('${active.id}')">Cancel</button>
        </div>
      </div>
    `;
  },

  async cancelReservation(resId) {
    try {
      await this.api(`/api/reservations/${resId}/cancel`, { method: 'POST' });
      this.toast('Reservation cancelled & slot released', 'success');
      this.currentNav = null;
      await this.selectFacility(this.selectedFacilityId);
      await this.refreshActiveReservation();
      if (!document.getElementById('view-history').classList.contains('hidden')) {
        this.loadHistory();
      }
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async completeReservation(resId) {
    try {
      await this.api(`/api/reservations/${resId}/complete`, { method: 'POST' });
      this.toast('Parking session completed!', 'success');
      this.currentNav = null;
      await this.selectFacility(this.selectedFacilityId);
      await this.refreshActiveReservation();
      if (!document.getElementById('view-history').classList.contains('hidden')) {
        this.loadHistory();
      }
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  async navigateToSlot(slotId, floorId = null, facId = null) {
    try {
      if (facId && facId !== this.selectedFacilityId) {
        await this.selectFacility(facId);
      }
      const nav = await this.api(`/api/navigation/${this.selectedFacilityId}/${slotId}`);
      this.currentNav = nav;
      if (floorId) {
        this.selectedFloorId = floorId;
        document.getElementById('mapFloorSelect').value = floorId;
      }
      this.switchView('map');
      this.renderNavigationPanel(nav);
    } catch (err) {
      this.toast(err.message, 'error');
    }
  },

  renderNavigationPanel(nav) {
    const panel = document.getElementById('navigationPanel');
    panel.classList.remove('hidden');
    if (!nav.reachable) {
      panel.innerHTML = `<h3 class="card-title">Route Unreachable</h3><p>No navigable path exists to ${nav.slot_code}.</p>`;
      return;
    }
    const cmp = nav.algorithm_comparison;
    panel.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
        <div>
          <h3 class="card-title" style="margin:0;">A* Turn-by-Turn Directions to ${nav.slot_code}</h3>
          <div style="font-size:0.82rem;color:var(--muted);">Total Distance: <strong>${nav.total_distance_meters} m</strong> (~${nav.estimated_drive_seconds} sec)</div>
        </div>
        <span class="badge badge-available">${cmp.optimal_cost_verified ? 'Verified Optimal vs Dijkstra' : 'Path Ready'}</span>
      </div>
      <div style="font-size:0.78rem;background:#f8fafc;border:1px solid var(--border);border-radius:8px;padding:8px 10px;margin-bottom:12px;">
        <strong>A*:</strong> ${cmp.astar.nodes_explored} nodes explored (${cmp.astar.execution_time_ms} ms) &nbsp;|&nbsp;
        <strong>Dijkstra:</strong> ${cmp.dijkstra.nodes_explored} nodes explored (${cmp.dijkstra.execution_time_ms} ms)
      </div>
      <ol style="margin:0;padding-left:20px;display:flex;flex-direction:column;gap:6px;font-size:0.88rem;">
        ${nav.directions.map(d => `
          <li>
            <strong>Floor ${d.floor_level}:</strong> ${d.instruction}
            ${d.is_ramp ? '<span class="badge badge-navy" style="margin-left:6px;">Ramp</span>' : ''}
          </li>
        `).join('')}
      </ol>
    `;
  },

  changeMapFloor(floorId) {
    this.selectedFloorId = floorId;
    this.loadFloorMap();
  },

  async loadFloorMap() {
    if (!this.selectedFacilityId || !this.selectedFloorId) return;
    const algo = document.getElementById('mapSortAlgo').value;
    const data = await this.api(`/api/facilities/${this.selectedFacilityId}/slots?floor_id=${this.selectedFloorId}&sort_by=slot_code&sort_algo=${algo}`);
    this.floorSlots = data.slots;
    this.floorNodes = data.nodes;
    this.renderFloorSvg();
  },

  renderFloorSvg() {
    const svg = document.getElementById('floorSvg');
    const scale = 10; // 80m x 42m -> 800 x 420
    let html = `
      <rect x="0" y="0" width="800" height="420" fill="#f8fafc"/>
      <rect x="100" y="88" width="590" height="24" rx="6" fill="#e2e8f0"/>
      <rect x="100" y="288" width="590" height="24" rx="6" fill="#e2e8f0"/>
      <rect x="108" y="88" width="24" height="224" rx="6" fill="#e2e8f0"/>
      <rect x="668" y="88" width="24" height="224" rx="6" fill="#e2e8f0"/>
      <text x="400" y="104" text-anchor="middle" font-size="11" font-weight="600" fill="#64748b">AISLE A</text>
      <text x="400" y="304" text-anchor="middle" font-size="11" font-weight="600" fill="#64748b">AISLE B</text>
    `;

    // Render infrastructure nodes (entrance, ramp, elevator)
    this.floorNodes.forEach(n => {
      const cx = n.x * scale;
      const cy = n.y * scale;
      if (n.node_type === 'entrance') {
        html += `<rect x="${cx - 26}" y="${cy - 14}" width="52" height="28" rx="6" fill="#0f172a"/><text x="${cx}" y="${cy + 4}" text-anchor="middle" font-size="10" font-weight="700" fill="#fff">GATE</text>`;
      } else if (n.node_type === 'ramp') {
        html += `<rect x="${cx - 24}" y="${cy - 14}" width="48" height="28" rx="6" fill="#1e3a8a"/><text x="${cx}" y="${cy + 4}" text-anchor="middle" font-size="10" font-weight="700" fill="#fff">RAMP</text>`;
      } else if (n.node_type === 'elevator') {
        html += `<rect x="${cx - 20}" y="${cy - 12}" width="40" height="24" rx="5" fill="#475569"/><text x="${cx}" y="${cy + 4}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#fff">ELEV</text>`;
      }
    });

    // Render parking slots with exact status palette
    this.floorSlots.forEach(s => {
      const x = s.x * scale - 18;
      const y = s.y * scale - 22;
      const isRec = this.recommendedIds.has(s.id) && s.status === 'AVAILABLE';
      let fill = '#dcfce7', stroke = '#22c55e', fg = '#15803d';
      if (s.status === 'OCCUPIED') {
        fill = '#fee2e2'; stroke = '#ef4444'; fg = '#b91c1c';
      } else if (s.status === 'RESERVED') {
        fill = '#ffedd5'; stroke = '#f97316'; fg = '#c2410c';
      } else if (s.status === 'MAINTENANCE') {
        fill = '#e2e8f0'; stroke = '#64748b'; fg = '#475569';
      } else if (isRec) {
        fill = '#dbeafe'; stroke = '#2563eb'; fg = '#1d4ed8';
      }

      const shortLbl = s.slot_code.split('-').slice(-1)[0];
      html += `
        <g class="slot-rect" onclick="DriverApp.inspectSlot('${s.id}')">
          <rect x="${x}" y="${y}" width="36" height="44" rx="6" fill="${fill}" stroke="${stroke}" stroke-width="${isRec ? 2.6 : 1.5}"/>
          <text x="${x + 18}" y="${y + 20}" text-anchor="middle" font-size="9.5" font-weight="700" fill="${fg}">${shortLbl}</text>
          <text x="${x + 18}" y="${y + 33}" text-anchor="middle" font-size="7.5" font-weight="600" fill="${fg}">${s.slot_type.slice(0, 4)}</text>
        </g>
      `;
    });

    // Draw A* path polyline for nodes on this floor
    if (this.currentNav && this.currentNav.reachable) {
      const pts = this.currentNav.path_nodes
        .filter(p => p.floor_id === this.selectedFloorId)
        .map(p => `${p.x * scale},${p.y * scale}`);
      if (pts.length >= 2) {
        html += `<polyline fill="none" stroke="#0f172a" stroke-width="4" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="7,4" points="${pts.join(' ')}"/>`;
      }
      if (pts.length >= 1) {
        const last = pts[pts.length - 1].split(',');
        html += `<circle cx="${last[0]}" cy="${last[1]}" r="6" fill="#2563eb" stroke="#fff" stroke-width="2"/>`;
      }
    }

    svg.innerHTML = html;
  },

  inspectSlot(slotId) {
    const s = this.floorSlots.find(x => x.id === slotId);
    if (!s) return;
    const card = document.getElementById('slotInspectorCard');
    card.classList.remove('hidden');
    const badgeCls = s.status === 'AVAILABLE' ? 'badge-available' : (s.status === 'OCCUPIED' ? 'badge-occupied' : (s.status === 'RESERVED' ? 'badge-reserved' : 'badge-maintenance'));
    card.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
        <div>
          <span class="badge ${badgeCls}">${s.status}</span>
          <strong style="margin-left:8px;font-size:1.05rem;">${s.slot_code}</strong>
          <div style="font-size:0.82rem;color:var(--muted);margin-top:4px;">
            ${s.floor_name} • Type: ${s.slot_type} • ${s.distance_from_entrance}m from entrance
            ${s.is_covered ? ' • Covered' : ''}${s.has_ev_charger ? ' • EV Charger' : ''}${s.near_elevator ? ' • Near Elevator' : ''}
          </div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          ${s.status === 'AVAILABLE' ? `<button class="btn btn-primary btn-sm" onclick="DriverApp.reserveSlot('${s.id}')">Reserve Slot</button>` : ''}
          <button class="btn btn-outline btn-sm" onclick="DriverApp.navigateToSlot('${s.id}', '${s.floor_id}')">Show A* Route</button>
        </div>
      </div>
    `;
  },

  async loadHistory() {
    const [resData, histData] = await Promise.all([
      this.api('/api/reservations/my'),
      this.api('/api/history/my')
    ]);
    const rList = document.getElementById('myReservationsList');
    if (resData.reservations.length === 0) {
      rList.innerHTML = '<div style="color:var(--muted);font-size:0.86rem;">No reservations yet.</div>';
    } else {
      rList.innerHTML = resData.reservations.map(r => {
        const cls = r.status === 'ACTIVE' ? 'badge-reserved' : (r.status === 'COMPLETED' ? 'badge-available' : 'badge-maintenance');
        return `
          <div style="border:1px solid var(--border);border-radius:9px;padding:10px 12px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
            <div>
              <span class="badge ${cls}">${r.status}</span>
              <strong style="margin-left:6px;">${r.slot_code}</strong>
              <div style="font-size:0.78rem;color:var(--muted);">${r.facility_name} • ${r.floor_name} • ${new Date(r.created_at).toLocaleString()}</div>
            </div>
            ${r.status === 'ACTIVE' ? `
              <div style="display:flex;gap:6px;">
                <button class="btn btn-primary btn-sm" onclick="DriverApp.navigateToSlot('${r.slot_id}','${r.floor_id}','${r.facility_id}')">Navigate</button>
                <button class="btn btn-danger btn-sm" onclick="DriverApp.cancelReservation('${r.id}')">Cancel</button>
              </div>
            ` : ''}
          </div>
        `;
      }).join('');
    }

    document.getElementById('myHistoryBody').innerHTML = histData.history.map(h => `
      <tr>
        <td><strong>${h.slot_code}</strong></td>
        <td>${h.facility_name}<br/><span style="font-size:0.75rem;color:var(--muted);">${h.floor_name}</span></td>
        <td><span class="badge badge-navy">${h.action}</span></td>
        <td>${h.distance_meters} m</td>
        <td style="font-size:0.78rem;color:var(--muted);">${new Date(h.timestamp).toLocaleString()}</td>
      </tr>
    `).join('');
  },

  populateProfileForm() {
    document.getElementById('profEmail').value = this.user.email || '';
    document.getElementById('profName').value = this.user.full_name || '';
    document.getElementById('profVehicle').value = this.user.vehicle_type || 'SEDAN';
    document.getElementById('profPlate').value = this.user.license_plate || '';
    document.getElementById('profPref').value = this.user.preferred_preference || 'BALANCED';
  },

  async saveProfile(e) {
    e.preventDefault();
    try {
      const updated = await this.api('/api/auth/profile', {
        method: 'PUT',
        body: JSON.stringify({
          full_name: document.getElementById('profName').value,
          vehicle_type: document.getElementById('profVehicle').value,
          license_plate: document.getElementById('profPlate').value,
          preferred_preference: document.getElementById('profPref').value
        })
      });
      this.user = { ...this.user, ...updated };
      document.getElementById('driverSubtitle').textContent = `${this.user.full_name} • ${this.user.vehicle_type}`;
      document.getElementById('recVehicle').value = this.user.vehicle_type;
      document.getElementById('recPref').value = this.user.preferred_preference;
      this.toast('Profile updated!', 'success');
    } catch (err) {
      this.toast(err.message, 'error');
    }
  }
};

document.addEventListener('DOMContentLoaded', () => DriverApp.init());
