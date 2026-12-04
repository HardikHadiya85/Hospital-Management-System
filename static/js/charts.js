/**
 * Lightweight zero-dependency SVG bar chart renderer for CareCore HMS dashboards and reports.
 */
export function renderBarChart(containerId, labels, values, options = {}) {
    const container = document.getElementById(containerId);
    if (!container) return;

    if (!labels || labels.length === 0) {
        container.innerHTML = `<p class="kpi-sub" style="margin: 12px 0;">${options.emptyText || "No data available for this period."}</p>`;
        return;
    }

    const maxVal = Math.max(...values, 1);
    const barColor = options.color || "#0f766e";
    const prefix = options.prefix || "";

    const rowsHtml = labels
        .map((label, idx) => {
            const val = Number(values[idx] || 0);
            const pct = Math.max(4, Math.round((val / maxVal) * 100));
            const displayVal = Number.isInteger(val) ? `${prefix}${val}` : `${prefix}${val.toFixed(2)}`;
            return `
                <div class="chart-row">
                    <div class="chart-meta">
                        <span class="chart-label">${String(label).replace(/_/g, " ")}</span>
                        <strong class="chart-value">${displayVal}</strong>
                    </div>
                    <div class="chart-track">
                        <div class="chart-fill" style="width: ${pct}%; background-color: ${barColor};"></div>
                    </div>
                </div>
            `;
        })
        .join("");

    container.innerHTML = `<div class="chart-bars">${rowsHtml}</div>`;
}

document.addEventListener("DOMContentLoaded", async () => {
    const statusChartEl = document.getElementById("dashboardStatusChart");
    const deptChartEl = document.getElementById("dashboardDeptChart");
    const revenueChartEl = document.getElementById("dashboardRevenueChart");

    if (!statusChartEl && !deptChartEl && !revenueChartEl) {
        return;
    }

    try {
        const resp = await fetch("/reports/api/charts");
        const payload = await resp.json();
        if (!resp.ok || !payload.ok) return;

        const charts = payload.charts || {};
        if (statusChartEl && charts.appointments_by_status) {
            renderBarChart(
                "dashboardStatusChart",
                charts.appointments_by_status.labels,
                charts.appointments_by_status.values,
                { color: "#0284c7", emptyText: "No appointments in the last 30 days." }
            );
        }
        if (deptChartEl && charts.appointments_by_department) {
            renderBarChart(
                "dashboardDeptChart",
                charts.appointments_by_department.labels,
                charts.appointments_by_department.values,
                { color: "#0f766e", emptyText: "No department bookings yet." }
            );
        }
        if (revenueChartEl && charts.daily_revenue) {
            renderBarChart(
                "dashboardRevenueChart",
                charts.daily_revenue.labels,
                charts.daily_revenue.values,
                { color: "#15803d", prefix: "$", emptyText: "No payments recorded recently." }
            );
        }
    } catch (_err) {
        // Non-blocking dashboard enhancement
    }
});
