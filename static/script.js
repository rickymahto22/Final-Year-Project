let reconstructionChartInstance = null;
let histogramChartInstance = null;
let modalChartInstance = null;
let networkInstance = null; // For Vis.js Control Flow Graph
let globalData = null; // Stores dataset for access in modal
let currentDriftIndex = null; // To track which index we are looking at

// --- 1. UPLOAD & ANALYZE ---
async function uploadAndAnalyze() {
    const fileInput = document.getElementById('csvFile');
    if (!fileInput.files[0]) {
        alert("Please select a CSV file first.");
        return;
    }

    const formData = new FormData();
    formData.append('file', fileInput.files[0]);

    // Show loading state
    const btn = document.querySelector('.btn-primary');
    const originalText = btn.innerText;
    btn.innerText = "Analyzing...";

    try {
        const response = await fetch('/upload', { method: 'POST', body: formData });
        const data = await response.json();
        
        if (data.error) {
            alert(data.error);
        } else {
            globalData = data; // Save data globally
            updateDashboard(data);
        }
    } catch (error) {
        console.error('Error:', error);
        alert("An error occurred during analysis.");
    } finally {
        btn.innerText = originalText;
    }
}

// --- 2. UPDATE DASHBOARD (Stats + Graphs) ---
function updateDashboard(data) {
    // A. Update Statistics Cards
    document.getElementById('totalTraces').innerText = data.total_traces;
    document.getElementById('driftCount').innerText = data.drift_points_count;
    
    // B. Update Drift Summary Row
    if(document.getElementById('stat-threshold')) {
        document.getElementById('stat-threshold').innerText = data.threshold;
        document.getElementById('stat-mode').innerText = data.mode;
        document.getElementById('stat-engine').innerText = data.engine;
        document.getElementById('stat-max').innerText = data.max_error;
        document.getElementById('stat-mean').innerText = data.mean_error;
        document.getElementById('stat-std').innerText = data.std_dev;
    }

    // C. Render Index Badges (The blue numbers)
    renderIndexBadges(data);

    // D. Render MAIN Charts (This is the part you were missing)
    renderMainCharts(data);
}

function renderIndexBadges(data) {
    const container = document.getElementById('indices-container');
    const toggleBtn = document.getElementById('toggleIndicesBtn');
    
    if (!container) return; // Guard clause if element missing

    container.innerHTML = ''; 

    if (data.drift_indices.length === 0) {
        container.innerHTML = '<span style="color:#94a3b8; font-style:italic;">No drift detected.</span>';
        if(toggleBtn) toggleBtn.style.display = 'none';
    } else {
        data.drift_indices.forEach(index => {
            const badge = document.createElement('div');
            badge.className = 'index-badge';
            badge.innerText = index;
            // Click event to open the Pop-up Modal
            badge.onclick = () => openDriftModal(index); 
            container.appendChild(badge);
        });

        if(toggleBtn) {
            if (data.drift_indices.length > 30) {
                toggleBtn.style.display = 'inline-block';
                toggleBtn.innerText = "Show More";
                container.classList.add('collapsed');
            } else {
                toggleBtn.style.display = 'none';
                container.classList.remove('collapsed');
            }
        }
    }
}

// --- 3. RENDER MAIN CHARTS (Line & Histogram) ---
function renderMainCharts(data) {
    // --- Chart 1: Reconstruction Error (Line Chart) ---
    const ctxLine = document.getElementById('reconstructionChart').getContext('2d');
    if (reconstructionChartInstance) reconstructionChartInstance.destroy();

    const labels = Array.from({length: data.total_traces}, (_, i) => i);

    // ... inside renderMainCharts ...

    reconstructionChartInstance = new Chart(ctxLine, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: 'Reconstruction Error',
                data: data.reconstruction_errors,
                borderColor: '#3b82f6',
                backgroundColor: 'rgba(59, 130, 246, 0.1)',
                borderWidth: 2,
                pointRadius: 2,
                pointHoverRadius: 6,
                tension: 0
            },
            {
                label: 'Threshold',
                data: Array(data.total_traces).fill(data.threshold),
                borderColor: '#ef4444',
                borderWidth: 2,
                borderDash: [5, 5],
                pointRadius: 0
            }]
        },
        options: {
            responsive: true,
            interaction: { mode: 'index', intersect: false },
            plugins: { 
                legend: { labels: { color: '#94a3b8' } },
                tooltip: {
                    callbacks: {
                        label: function(context) {
                            let label = context.dataset.label || '';
                            if (label) label += ': ';
                            if (context.parsed.y !== null) label += context.parsed.y.toFixed(4);
                            return label;
                        }
                    }
                }
            },
            scales: {
                y: { 
                    grid: { color: '#1e293b' }, 
                    ticks: { color: '#94a3b8' },
                    // --- ADDED: Y-Axis Label ---
                    title: {
                        display: true,
                        text: 'Reconstruction Error (MSE)',
                        color: '#94a3b8',
                        font: { size: 12, weight: 'bold' }
                    }
                },
                x: { 
                    grid: { display: false }, 
                    ticks: { color: '#94a3b8' },
                    // --- ADDED: X-Axis Label ---
                    title: {
                        display: true,
                        text: 'Trace Index (Time)',
                        color: '#94a3b8',
                        font: { size: 12, weight: 'bold' }
                    }
                }
            }
        }
    });

    // --- Chart 2: Histogram (Bar Chart) ---
    const ctxHist = document.getElementById('histogramChart').getContext('2d');
    if (histogramChartInstance) histogramChartInstance.destroy();

    // Simple binning logic for histogram
    const errors = data.reconstruction_errors;
    const binCount = 20;
    const maxErr = Math.max(...errors) || 1;
    const bins = new Array(binCount).fill(0);
    
    errors.forEach(e => {
        const binIndex = Math.min(Math.floor((e / maxErr) * binCount), binCount - 1);
        bins[binIndex]++;
    });

    histogramChartInstance = new Chart(ctxHist, {
        type: 'bar',
        data: {
            labels: Array.from({length: binCount}, (_, i) => (i * (maxErr/binCount)).toFixed(2)),
            datasets: [{
                label: 'Frequency',
                data: bins,
                backgroundColor: '#8b5cf6' // Purple
            }]
        },
        options: {
            responsive: true,
            plugins: { legend: { display: false } },
            scales: {
                y: { 
                    grid: { color: '#1e293b' }, 
                    ticks: { color: '#94a3b8' },
                    // ADDED: Y-Axis Label
                    title: {
                        display: true,
                        text: 'Frequency (Count)',
                        color: '#94a3b8',
                        font: { size: 12 }
                    }
                },
                x: { 
                    grid: { display: false }, 
                    ticks: { 
                        display: true, // Changed to true so you can see the error values
                        color: '#94a3b8',
                        maxTicksLimit: 10 // Limit labels so they don't overlap
                    },
                    // ADDED: X-Axis Label
                    title: {
                        display: true,
                        text: 'Reconstruction Error Range',
                        color: '#94a3b8',
                        font: { size: 12 }
                    }
                }
            }
        }
    });
}

// --- 4. MODAL & CONTROL FLOW GRAPH ---
function openDriftModal(targetIndex) {
    // --- CRITICAL FIX: Update the global variable ---
    currentDriftIndex = targetIndex; 
    console.log("Drift Index Updated to:", currentDriftIndex); // Debugging check

    const modal = document.getElementById('driftModal');
    const title = document.getElementById('modalTitle');
    
    // Reset Gemini Box so it doesn't show old answers
    const geminiBox = document.getElementById('geminiResponse');
    if(geminiBox) {
        geminiBox.style.display = 'none';
        geminiBox.innerHTML = '<div class="typing-indicator">Gemini is thinking...</div>';
    }

    // Define Window
    const windowSize = 5; 
    const start = Math.max(0, targetIndex - windowSize);
    const end = Math.min(globalData.total_traces, targetIndex + windowSize);
    
    const localLabels = Array.from({length: end - start}, (_, i) => start + i);
    const localErrors = globalData.reconstruction_errors.slice(start, end);
    const localThreshold = Array(localLabels.length).fill(globalData.threshold);

    title.innerText = `Drift Point Analysis: Index ${targetIndex}`;
    modal.style.display = "flex"; // Keep your centering fix

    // Render Line Chart
    const ctx = document.getElementById('modalChart').getContext('2d');
    if (modalChartInstance) modalChartInstance.destroy();

    modalChartInstance = new Chart(ctx, {
        type: 'line',
        data: {
            labels: localLabels,
            datasets: [{
                label: 'Local Error',
                data: localErrors,
                borderColor: '#3b82f6',
                backgroundColor: 'rgba(59, 130, 246, 0.2)',
                borderWidth: 2,
                pointRadius: 4,
                tension: 0.1
            }, {
                label: 'Threshold',
                data: localThreshold,
                borderColor: '#ef4444',
                borderWidth: 2,
                borderDash: [5, 5],
                pointRadius: 0
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                y: { grid: { color: '#2f334d' }, ticks: { color: '#94a3b8' } },
                x: { grid: { color: '#2f334d' }, ticks: { color: '#94a3b8' } }
            }
        }
    });

    // Render Control Flow Graph
    renderControlFlowGraph(targetIndex);
}

function renderControlFlowGraph(traceIndex) {
    const container = document.getElementById('cfgNetwork');
    
    // Safety check: Ensure backend sent feature importance
    if (!globalData || !globalData.feature_importance || !globalData.column_names) {
        container.innerHTML = '<p style="color:#94a3b8; padding:20px; text-align:center;">No feature data available for graph.</p>';
        return;
    }

    // Get feature values (errors) for this specific trace
    const traceValues = globalData.feature_importance[traceIndex]; 
    const activities = globalData.column_names;
    
    // Sort activities by importance (highest error first)
    // This ensures we always show the "most active/drifted" nodes
    let rankedActivities = activities.map((name, i) => ({
        index: i,
        label: name,
        value: traceValues[i] || 0
    }));

    rankedActivities.sort((a, b) => b.value - a.value);

    // Pick Top 5-7 activities (Guarantees graph is never empty)
    // Filter out 0s just in case, but take at least top ones
    const topActivities = rankedActivities.filter(a => a.value > 0).slice(0, 7);

    // Build Vis.js Nodes and Edges
    const nodes = [];
    const edges = [];
    let prevId = 'start';

    nodes.push({ id: 'start', label: 'Start', color: '#2ac3de', shape: 'circle', font: {color:'white'} });

    if (topActivities.length === 0) {
        // Fallback for empty/zero trace
        nodes.push({ id: 'none', label: 'No Significant\nActivity', shape: 'box', color: '#1e293b', font: {color: '#94a3b8'} });
        edges.push({ from: 'start', to: 'none', arrows: 'to', color: { color: '#565f89' } });
    } else {
        topActivities.forEach(item => {
            nodes.push({
                id: item.index,
                label: `${item.label}\n(Err: ${item.value.toFixed(4)})`,
                color: '#1e293b', 
                font: { color: '#94a3b8' },
                shape: 'box',
                borderWidth: 2
            });
            edges.push({ from: prevId, to: item.index, arrows: 'to', color: { color: '#565f89' } });
            prevId = item.index;
        });
    }

    nodes.push({ id: 'end', label: 'End', color: '#f7768e', shape: 'circle', font: {color:'white'} });
    edges.push({ from: prevId, to: 'end', arrows: 'to', color: { color: '#565f89' } });

    // Render Network
    const data = {
        nodes: new vis.DataSet(nodes),
        edges: new vis.DataSet(edges)
    };

    const options = {
        layout: {
            hierarchical: {
                direction: 'UD',
                sortMethod: 'directed',
                levelSpacing: 100
            }
        },
        physics: false,
        interaction: { dragNodes: true, zoomView: true }
    };

    if (networkInstance) networkInstance.destroy();
    networkInstance = new vis.Network(container, data, options);
}

// --- 5. HELPER FUNCTIONS ---
function closeModal() {
    document.getElementById('driftModal').style.display = "none";
}

function toggleIndices() {
    const container = document.getElementById('indices-container');
    const btn = document.getElementById('toggleIndicesBtn');
    
    container.classList.toggle('collapsed');
    
    if(container.classList.contains('collapsed')) {
        btn.innerText = "Show More";
    } else {
        btn.innerText = "Show Less";
    }
}

// Navigation (Sidebar switching)
function showSection(sectionId, element) {
    // Hide all sections
    const sections = ['dashboard', 'guide', 'datasets', 'team', 'version'];
    sections.forEach(id => {
        const el = document.getElementById(id + '-section');
        if(el) el.style.display = 'none';
    });

    // Show target section
    const target = document.getElementById(sectionId + '-section');
    if(target) target.style.display = 'block';

    // Update Sidebar Active Class
    const navItems = document.querySelectorAll('.nav-links li');
    navItems.forEach(item => item.classList.remove('active'));
    if (element) element.classList.add('active');
}
// --- NEW: GEMINI AI FUNCTION ---
async function askGemini() {
    if (currentDriftIndex === null) return;

    const responseBox = document.getElementById('geminiResponse');
    responseBox.style.display = 'block';
    
    // 1. Prepare Data
    // Re-calculate top features (same logic as the graph)
    const traceValues = globalData.feature_importance[currentDriftIndex];
    const activities = globalData.column_names;
    
    let rankedActivities = activities.map((name, i) => ({
        label: name,
        value: traceValues[i] || 0
    }));
    rankedActivities.sort((a, b) => b.value - a.value);
    const topFeatures = rankedActivities.filter(a => a.value > 0).slice(0, 5);

    const payload = {
        trace_index: currentDriftIndex,
        error_val: globalData.reconstruction_errors[currentDriftIndex].toFixed(5),
        threshold: globalData.threshold.toFixed(5),
        top_features: topFeatures
    };

    try {
        // 2. Call Backend
        const res = await fetch('/explain_drift', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        
        const data = await res.json();
        
        // 3. Display Result
        // Simple formatting: Convert **text** to bold
        let formattedText = data.explanation.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
        formattedText = formattedText.replace(/\n/g, '<br>'); // Newlines
        
        responseBox.innerHTML = formattedText;
        
    } catch (error) {
        responseBox.innerHTML = `<span style="color: #f7768e;">Error: ${error.message}</span>`;
    }
}
// --- THEME TOGGLE LOGIC ---

// 1. Check LocalStorage on Load
document.addEventListener('DOMContentLoaded', () => {
    const savedTheme = localStorage.getItem('theme');
    const body = document.body;
    const icon = document.getElementById('themeIcon');

    if (savedTheme === 'light') {
        body.setAttribute('data-theme', 'light');
        if(icon) icon.innerText = '🌙'; // Show Moon icon (to switch back to dark)
    } else {
        body.removeAttribute('data-theme'); // Default to Dark
        if(icon) icon.innerText = '🌞'; // Show Sun icon
    }
});

// 2. Toggle Function
function toggleTheme() {
    const body = document.body;
    const icon = document.getElementById('themeIcon');
    const currentTheme = body.getAttribute('data-theme');

    if (currentTheme === 'light') {
        // Switch to Dark
        body.removeAttribute('data-theme');
        icon.innerText = '🌞';
        localStorage.setItem('theme', 'dark');
        updateChartColors(false); // Optional: Update charts for dark mode
    } else {
        // Switch to Light
        body.setAttribute('data-theme', 'light');
        icon.innerText = '🌙';
        localStorage.setItem('theme', 'light');
        updateChartColors(true); // Optional: Update charts for light mode
    }
}

// 3. Optional: Helper to update Chart.js Grid Lines
function updateChartColors(isLight) {
    const gridColor = isLight ? '#e5e7eb' : '#2f334d';
    const textColor = isLight ? '#64748b' : '#94a3b8';

    // Helper to safely update a chart instance if it exists
    const updateChart = (chart) => {
        if (chart) {
            chart.options.scales.x.grid.color = gridColor;
            chart.options.scales.y.grid.color = gridColor;
            chart.options.scales.x.ticks.color = textColor;
            chart.options.scales.y.ticks.color = textColor;
            chart.update();
        }
    };

    if (typeof reconstructionChartInstance !== 'undefined') updateChart(reconstructionChartInstance);
    if (typeof histogramChartInstance !== 'undefined') updateChart(histogramChartInstance);
    if (typeof modalChartInstance !== 'undefined') updateChart(modalChartInstance);
}
// Add this to the bottom of script.js

function toggleTheme() {
    const body = document.body;
    const icon = document.getElementById('themeIcon');
    const isLight = body.getAttribute('data-theme') === 'light';

    if (isLight) {
        // Switch to Dark
        body.removeAttribute('data-theme');
        if(icon) icon.innerText = '🌞';
        localStorage.setItem('theme', 'dark');
        updateChartColors(false); // Dark Mode Colors
    } else {
        // Switch to Light
        body.setAttribute('data-theme', 'light');
        if(icon) icon.innerText = '🌙';
        localStorage.setItem('theme', 'light');
        updateChartColors(true); // Light Mode Colors
    }
}

function updateChartColors(isLight) {
    // 1. Define Colors
    const gridColor = isLight ? '#e5e5e5' : '#2f334d'; // Grey in light, Dark Blue in dark
    const textColor = isLight ? '#000000' : '#a9b1d6'; // Black in light, Grey in dark

    // 2. Helper to update a specific chart
    const applyUpdate = (chart) => {
        if (chart) {
            chart.options.scales.x.grid.color = gridColor;
            chart.options.scales.y.grid.color = gridColor;
            chart.options.scales.x.ticks.color = textColor;
            chart.options.scales.y.ticks.color = textColor;
            // Update Legend/Title colors if you have them
            if (chart.options.plugins.legend) chart.options.plugins.legend.labels.color = textColor;
            chart.update();
        }
    };

    // 3. Update All Active Charts
    if (typeof reconstructionChartInstance !== 'undefined') applyUpdate(reconstructionChartInstance);
    if (typeof histogramChartInstance !== 'undefined') applyUpdate(histogramChartInstance);
    if (typeof modalChartInstance !== 'undefined') applyUpdate(modalChartInstance);
}

// Ensure theme loads correctly on refresh
document.addEventListener('DOMContentLoaded', () => {
    if (localStorage.getItem('theme') === 'light') {
        document.body.setAttribute('data-theme', 'light');
        updateChartColors(true);
        const icon = document.getElementById('themeIcon');
        if(icon) icon.innerText = '🌙';
    }
});