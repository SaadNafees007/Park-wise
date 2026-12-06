/* Lightweight Zero-Dependency SVG Chart Renderer for ParkWise */

const ParkCharts = {
  renderBarChart(containerId, items, { valueKey = 'value', labelKey = 'label', color = '#2563eb', unit = '', height = 220 } = {}) {
    const el = document.getElementById(containerId);
    if (!el) return;
    if (!items || items.length === 0) {
      el.innerHTML = '<div style="color:#64748b;font-size:0.85rem;padding:16px;">No data available</div>';
      return;
    }
    const width = 620;
    const padL = 46, padR = 16, padT = 18, padB = 42;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const maxVal = Math.max(...items.map(d => Number(d[valueKey]) || 0), 1);
    const barW = Math.max(14, Math.min(48, (plotW / items.length) * 0.62));
    const step = plotW / items.length;

    let svg = `<svg viewBox="0 0 ${width} ${height}" style="width:100%;max-width:${width}px;height:auto;">`;
    // Gridlines
    for (let i = 0; i <= 4; i++) {
      const y = padT + (plotH * i) / 4;
      const tickVal = Math.round(maxVal * (1 - i / 4));
      svg += `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="3,3"/>`;
      svg += `<text x="${padL - 6}" y="${y + 4}" text-anchor="end" font-size="10" fill="#64748b">${tickVal}${unit}</text>`;
    }

    items.forEach((d, idx) => {
      const val = Number(d[valueKey]) || 0;
      const barH = (val / maxVal) * plotH;
      const x = padL + idx * step + (step - barW) / 2;
      const y = padT + plotH - barH;
      const lbl = String(d[labelKey]).slice(0, 14);
      const fill = d.color || color;
      svg += `<rect x="${x}" y="${y}" width="${barW}" height="${barH}" rx="4" fill="${fill}"><title>${d[labelKey]}: ${val}${unit}</title></rect>`;
      svg += `<text x="${x + barW / 2}" y="${y - 4}" text-anchor="middle" font-size="10" font-weight="600" fill="#0f172a">${val}${unit}</text>`;
      svg += `<text x="${x + barW / 2}" y="${height - 14}" text-anchor="middle" font-size="10" fill="#475569">${lbl}</text>`;
    });
    svg += '</svg>';
    el.innerHTML = svg;
  },

  renderLineChart(containerId, items, { xKey = 'label', yKey = 'value', color = '#1d4ed8', unit = '%', height = 220 } = {}) {
    const el = document.getElementById(containerId);
    if (!el) return;
    if (!items || items.length === 0) {
      el.innerHTML = '<div style="color:#64748b;font-size:0.85rem;padding:16px;">No historical data</div>';
      return;
    }
    const width = 640;
    const padL = 44, padR = 16, padT = 18, padB = 36;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const maxVal = Math.max(...items.map(d => Number(d[yKey]) || 0), 100);
    const pts = items.map((d, i) => {
      const x = padL + (items.length === 1 ? plotW / 2 : (i / (items.length - 1)) * plotW);
      const y = padT + plotH - ((Number(d[yKey]) || 0) / maxVal) * plotH;
      return { x, y, raw: d };
    });

    let svg = `<svg viewBox="0 0 ${width} ${height}" style="width:100%;max-width:${width}px;height:auto;">`;
    for (let i = 0; i <= 4; i++) {
      const y = padT + (plotH * i) / 4;
      const tick = Math.round(maxVal * (1 - i / 4));
      svg += `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="3,3"/>`;
      svg += `<text x="${padL - 6}" y="${y + 4}" text-anchor="end" font-size="10" fill="#64748b">${tick}${unit}</text>`;
    }

    const polyline = pts.map(p => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
    svg += `<polyline fill="none" stroke="${color}" stroke-width="2.5" points="${polyline}"/>`;
    pts.forEach((p, idx) => {
      svg += `<circle cx="${p.x}" cy="${p.y}" r="3.2" fill="${color}"><title>${p.raw[xKey]}: ${p.raw[yKey]}${unit}</title></circle>`;
      if (items.length <= 12 || idx % Math.ceil(items.length / 8) === 0) {
        svg += `<text x="${p.x}" y="${height - 10}" text-anchor="middle" font-size="9.5" fill="#475569">${p.raw[xKey]}</text>`;
      }
    });
    svg += '</svg>';
    el.innerHTML = svg;
  },

  renderGroupedBarChart(containerId, groups, seriesKeys, colors, { unit = 'ms', height = 240 } = {}) {
    const el = document.getElementById(containerId);
    if (!el) return;
    if (!groups || groups.length === 0) {
      el.innerHTML = '<div style="color:#64748b;font-size:0.85rem;padding:16px;">Run benchmark to view chart</div>';
      return;
    }
    const width = 660;
    const padL = 54, padR = 16, padT = 30, padB = 42;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    let maxVal = 0.01;
    groups.forEach(g => {
      seriesKeys.forEach(k => {
        const v = Number(g[k]) || 0;
        if (v > maxVal) maxVal = v;
      });
    });

    let svg = `<svg viewBox="0 0 ${width} ${height}" style="width:100%;max-width:${width}px;height:auto;">`;
    // Legend at top
    let lx = padL;
    seriesKeys.forEach((k, i) => {
      svg += `<rect x="${lx}" y="6" width="10" height="10" rx="2" fill="${colors[i]}"/>`;
      svg += `<text x="${lx + 14}" y="15" font-size="10.5" font-weight="600" fill="#1e293b">${k}</text>`;
      lx += 16 + k.length * 6.5 + 16;
    });

    for (let i = 0; i <= 4; i++) {
      const y = padT + (plotH * i) / 4;
      const tick = (maxVal * (1 - i / 4)).toFixed(maxVal >= 10 ? 0 : 2);
      svg += `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="#e2e8f0" stroke-dasharray="3,3"/>`;
      svg += `<text x="${padL - 6}" y="${y + 4}" text-anchor="end" font-size="10" fill="#64748b">${tick}${unit}</text>`;
    }

    const groupW = plotW / groups.length;
    const innerW = groupW * 0.72;
    const barW = Math.max(8, innerW / seriesKeys.length - 3);

    groups.forEach((g, gi) => {
      const gx = padL + gi * groupW + (groupW - innerW) / 2;
      seriesKeys.forEach((k, si) => {
        const v = Number(g[k]) || 0;
        const bh = (v / maxVal) * plotH;
        const x = gx + si * (barW + 3);
        const y = padT + plotH - bh;
        svg += `<rect x="${x}" y="${y}" width="${barW}" height="${Math.max(bh, 1)}" rx="3" fill="${colors[si]}"><title>${g.label} | ${k}: ${v} ${unit}</title></rect>`;
      });
      svg += `<text x="${padL + gi * groupW + groupW / 2}" y="${height - 14}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#334155">${g.label}</text>`;
    });

    svg += '</svg>';
    el.innerHTML = svg;
  }
};
