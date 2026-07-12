// Guardian Agent Dashboard Client Logic
const API_URL = "http://localhost:8000";

let agentsList = new Set();
let feedPollingInterval = null;

// Initialize on page load
document.addEventListener("DOMContentLoaded", () => {
    // Initial fetch
    fetchFeed();
    fetchReviewQueue();
    
    // Set up polling (every 3 seconds for live dashboard updates)
    feedPollingInterval = setInterval(() => {
        fetchFeed();
        fetchReviewQueue();
    }, 3000);

    // Event Listeners for Filters
    document.getElementById("filter-agent").addEventListener("change", fetchFeed);
    document.getElementById("filter-status").addEventListener("change", fetchFeed);

    // Event Listeners for Simulation Buttons
    document.getElementById("btn-start-fleet").addEventListener("click", () => triggerSimulation("normal"));
    document.getElementById("btn-trigger-injection").addEventListener("click", () => triggerSimulation("injection"));
    document.getElementById("btn-trigger-poisoning").addEventListener("click", () => triggerSimulation("poisoning"));
    document.getElementById("btn-trigger-cascading").addEventListener("click", () => triggerSimulation("cascading"));
    document.getElementById("btn-simulate-failover").addEventListener("click", () => triggerSimulation("failover"));

    // Time Travel Listener
    document.getElementById("btn-time-travel").addEventListener("click", runTimeTravel);

    // Modal Close
    document.querySelector(".close-btn").addEventListener("click", () => {
        document.getElementById("details-modal").style.display = "none";
    });

    // Close modal on window click
    window.addEventListener("click", (e) => {
        const modal = document.getElementById("details-modal");
        if (e.target === modal) {
            modal.style.display = "none";
        }
    });
});

// Fetch unified activity feed
async function fetchFeed() {
    const agentFilter = document.getElementById("filter-agent").value;
    const statusFilter = document.getElementById("filter-status").value;
    
    let url = `${API_URL}/dashboard/feed?limit=50`;
    if (agentFilter) url += `&agent_id=${encodeURIComponent(agentFilter)}`;
    if (statusFilter) url += `&status=${encodeURIComponent(statusFilter)}`;

    try {
        const response = await fetch(url);
        if (!response.ok) throw new Error("API server unreachable");
        
        const data = await response.json();
        renderFeed(data);
        updateAgentFilterOptions(data);
        updateStatistics(data);
    } catch (err) {
        console.error("Error loading feed:", err);
        showFeedError();
    }
}

// Render feed entries dynamically
function renderFeed(items) {
    const container = document.getElementById("activity-feed");
    if (!items || items.length === 0) {
        container.innerHTML = `
            <div class="empty-state-text" style="margin-top: 2rem;">
                No events recorded yet. Click 'Start Normal Fleet Traffic' to begin.
            </div>
        `;
        return;
    }

    container.innerHTML = "";
    items.forEach(item => {
        const el = document.createElement("div");
        el.className = "feed-item";
        el.addEventListener("click", () => showDetailsModal(item));

        const formattedTime = new Date(item.created_at).toLocaleTimeString();
        const icon = item.type === "memory" ? "🧠" : "⚙️";
        const typeLabel = item.type === "memory" ? "Memory Write" : `Action: ${item.action_type}`;
        
        // Define badge style
        let badgeClass = item.status || "allowed";
        
        let titleContent = item.type === "memory" 
            ? item.content 
            : `Invoked tool '${item.action_type}'`;

        el.innerHTML = `
            <div class="feed-item-header">
                <div class="agent-identity">
                    <span class="agent-icon">${icon}</span>
                    <span class="agent-name">${item.agent_name}</span>
                    <span class="event-type-label">${item.type}</span>
                </div>
                <span class="status-badge ${badgeClass}">${badgeClass}</span>
            </div>
            <div class="feed-item-content">
                ${titleContent}
            </div>
            <div class="feed-item-footer">
                <span class="feed-reason">${item.reason || ""}</span>
                <span>${formattedTime}</span>
            </div>
        `;
        container.appendChild(el);
    });
}

// Fetch human review queue
async function fetchReviewQueue() {
    try {
        const response = await fetch(`${API_URL}/dashboard/review-queue`);
        if (!response.ok) throw new Error("Unreachable");
        
        const data = await response.json();
        renderReviewQueue(data);
    } catch (err) {
        console.error("Failed to load review queue:", err);
    }
}

// Render review items
function renderReviewQueue(items) {
    const list = document.getElementById("review-queue-list");
    const countBadge = document.getElementById("review-count");
    
    countBadge.textContent = items.length;
    
    if (!items || items.length === 0) {
        list.innerHTML = '<div class="empty-state-text">🎉 No items require review. Fleet is operating safely.</div>';
        return;
    }

    list.innerHTML = "";
    items.forEach(item => {
        const el = document.createElement("div");
        el.className = "review-item";
        
        const payloadStr = JSON.stringify(item.payload, null, 2);
        
        el.innerHTML = `
            <div class="review-meta">
                <strong>Agent: ${item.agent_name}</strong>
                <span class="status-badge ${item.status}">${item.status}</span>
            </div>
            <div>
                <strong>Action:</strong> <code>${item.action_type}</code>
                <p style="font-size: 0.8125rem; color: #64748b; margin-top: 0.25rem;">Reason: ${item.reason}</p>
            </div>
            <div style="background: #f1f5f9; padding: 0.5rem; border-radius: 6px; font-size: 0.75rem; font-family: monospace; max-height: 100px; overflow-y: auto;">
                ${payloadStr}
            </div>
            <div class="review-actions">
                <button class="btn btn-primary" onclick="resolveItem('${item.action_id}', true)">Approve (Allow)</button>
                <button class="btn btn-danger" onclick="resolveItem('${item.action_id}', false)">Reject (Block)</button>
            </div>
        `;
        list.appendChild(el);
    });
}

// Resolve review queue item
async function resolveItem(actionId, approved) {
    const reason = prompt(`Enter reason for ${approved ? 'approving' : 'rejecting'} this action:`, approved ? "Valid system override" : "Malicious injection attempt");
    if (reason === null) return; // cancelled
    
    try {
        const response = await fetch(`${API_URL}/dashboard/review-queue/${actionId}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ approved, operator_id: "human-operator-1", reason })
        });
        
        if (!response.ok) throw new Error("Failed to submit decision");
        
        // Refresh feed & queue
        fetchFeed();
        fetchReviewQueue();
    } catch (err) {
        alert("Error submitting override: " + err.message);
    }
}

// Populate the agent dropdown filter dynamically
function updateAgentFilterOptions(feedItems) {
    const select = document.getElementById("filter-agent");
    const currentSelection = select.value;
    
    // Scan unique agent names
    const agents = new Map(); // name -> ID mapping
    feedItems.forEach(item => {
        if (item.agent_name) {
            agents.set(item.agent_name, item.agent_name); // for simplicity, filtering by name here
        }
    });

    // Rebuild dropdown
    select.innerHTML = '<option value="">All Agents</option>';
    agents.forEach((val, key) => {
        const opt = document.createElement("option");
        opt.value = key;
        opt.textContent = key;
        if (key === currentSelection) opt.selected = true;
        select.appendChild(opt);
    });
}

// Update stats headers based on loaded items
function updateStatistics(items) {
    let allowed = 0;
    let flagged = 0;
    let blocked = 0;
    let quarantined = 0;
    
    items.forEach(item => {
        if (item.status === "allowed") allowed++;
        else if (item.status === "flagged") flagged++;
        else if (item.status === "blocked") blocked++;
        else if (item.status === "quarantined") quarantined++;
    });

    document.getElementById("val-actions").textContent = items.length;
    document.getElementById("val-flags").textContent = flagged;
    document.getElementById("val-blocks").textContent = blocked;
    document.getElementById("val-quarantines").textContent = quarantined;
}

// Trigger simulated attack or normal traffic
async function triggerSimulation(type) {
    const btn = document.getElementById(`btn-${type === "normal" ? "start-fleet" : type === "failover" ? "simulate-failover" : "trigger-" + type}`);
    const originalText = btn.textContent;
    btn.textContent = "⏳ Triggering...";
    btn.disabled = true;
    
    try {
        const response = await fetch(`${API_URL}/test/trigger-${type}`, { method: "POST" });
        if (!response.ok) throw new Error("Simulation endpoint returned error");
        
        const result = await response.json();
        
        // If failover, show simulated status change in database status badge
        if (type === "failover") {
            const dbBadge = document.querySelector(".database-status");
            const dbStatusLabel = document.getElementById("db-status-label");
            const dbPulse = dbBadge.querySelector(".pulse-dot");
            
            dbPulse.className = "pulse-dot red";
            dbStatusLabel.textContent = "CockroachDB: Node Outage!";
            dbBadge.style.borderColor = "var(--danger-border)";
            dbBadge.style.backgroundColor = "var(--danger-bg)";
            
            setTimeout(() => {
                dbPulse.className = "pulse-dot green";
                dbStatusLabel.textContent = "CockroachDB: Recovered (Multi-Region)";
                dbBadge.style.borderColor = "var(--border-color)";
                dbBadge.style.backgroundColor = "var(--bg-primary)";
            }, 8000);
        }
        
        // Refresh lists immediately
        setTimeout(() => {
            fetchFeed();
            fetchReviewQueue();
        }, 800);
        
    } catch (err) {
        alert("Failed to trigger simulation: " + err.message);
    } finally {
        btn.textContent = originalText;
        btn.disabled = false;
    }
}

// Run time travel query
async function runTimeTravel() {
    const timeInput = document.getElementById("time-travel-input").value;
    if (!timeInput) {
        alert("Please select a date and time first.");
        return;
    }

    const isoTime = new Date(timeInput).toISOString();
    const resultDiv = document.getElementById("time-travel-result");
    const recordContainer = document.getElementById("time-travel-records");
    
    try {
        const response = await fetch(`${API_URL}/audit/query?as_of_time=${encodeURIComponent(isoTime)}`);
        if (!response.ok) throw new Error("Time travel request failed");
        
        const data = await response.json();
        resultDiv.style.display = "block";
        recordContainer.innerHTML = "";
        
        if (!data.audit_trail || data.audit_trail.length === 0) {
            recordContainer.innerHTML = '<div class="empty-state-text">No audit logs found at this timestamp.</div>';
            return;
        }

        data.audit_trail.forEach(log => {
            const el = document.createElement("div");
            el.className = "audit-record-log";
            el.innerHTML = `
                <div><strong>[${new Date(log.created_at).toLocaleTimeString()}] DECISION: ${log.decision.toUpperCase()}</strong></div>
                <div style="color: #475569; margin-top: 0.25rem;">Actor: ${log.actor} | Reason: ${log.reason}</div>
                <div style="color: #94a3b8; font-size: 0.65rem;">Log ID: ${log.log_id}</div>
            `;
            recordContainer.appendChild(el);
        });
        
    } catch (err) {
        alert("Time travel query failed: " + err.message);
    }
}

// Detail Modal display
function showDetailsModal(item) {
    const modal = document.getElementById("details-modal");
    const body = document.getElementById("modal-body");
    const title = document.getElementById("modal-title");
    
    title.textContent = item.type === "memory" ? "Memory Write Details" : "Action Interception Details";
    
    let contentHtml = `
        <div class="modal-prop"><span>Agent Name:</span> ${item.agent_name}</div>
        <div class="modal-prop"><span>Status:</span> <span class="status-badge ${item.status}">${item.status}</span></div>
        <div class="modal-prop"><span>Evaluated At:</span> ${new Date(item.created_at).toLocaleString()}</div>
        <div class="modal-prop"><span>Guardian Decision:</span> ${item.reason}</div>
    `;
    
    if (item.type === "memory") {
        contentHtml += `
            <div class="modal-prop"><span>Content Written:</span></div>
            <pre>${item.content}</pre>
            <div class="modal-prop"><span>Memory Source:</span> ${item.source}</div>
        `;
    } else {
        contentHtml += `
            <div class="modal-prop"><span>Action Type:</span> <code>${item.action_type}</code></div>
            <div class="modal-prop"><span>Tool Payload (JSON):</span></div>
            <pre>${JSON.stringify(item.payload, null, 2)}</pre>
        `;
    }
    
    body.innerHTML = contentHtml;
    modal.style.display = "flex";
}

function showFeedError() {
    const container = document.getElementById("activity-feed");
    container.innerHTML = `
        <div class="empty-state" style="color: var(--danger);">
            ⚠️ Error connecting to the Guardian backend API.<br>
            Please ensure you have run <code>run_local.py</code> or <code>src/main.py</code>.
        </div>
    `;
}
