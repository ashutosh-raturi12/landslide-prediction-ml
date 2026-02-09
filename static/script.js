const form = document.getElementById("predict-form");
const autofillBtn = document.getElementById("autofill-place-btn");
const forecastBtn = document.getElementById("btn-forecast");
const backBtn = document.getElementById("back-to-current");

const resultBox = document.getElementById("result-box");
const probCircle = document.getElementById("prob-circle");
const riskBadge = document.getElementById("risk-badge");

const currentView = document.getElementById("current-result-view");
const forecastView = document.getElementById("forecast-view");
const forecastGrid = document.getElementById("forecast-grid");

const inputs = {
    loc: document.getElementById("location"),
    rain: document.getElementById("rainfall"),
    elev: document.getElementById("elevation"),
    slope: document.getElementById("slope"),
    ndvi: document.getElementById("ndvi"),
    soil: document.getElementById("soil")
};

function showToast(msg) {
    const box = document.getElementById('toast-box');
    if (box) {
        box.textContent = msg;
        box.className = 'toast-visible';
        setTimeout(() => {
            box.className = '';
        }, 3000);
    }
}

if (autofillBtn) {
    autofillBtn.addEventListener("click", async () => {
        const place = inputs.loc.value.trim();
        if (!place) { showToast("Please enter a location name"); return; }

        const oldText = autofillBtn.innerHTML;
        autofillBtn.innerHTML = `<i class="ri-loader-4-line"></i> Fetching...`;
        autofillBtn.disabled = true;

        try {
            const resp = await fetch(`/autofill_local?place=${encodeURIComponent(place)}`);
            const data = await resp.json();

            if (data.success) {
                inputs.rain.value = data.rainfall;
                inputs.elev.value = data.elevation;
                inputs.slope.value = data.slope;
                inputs.ndvi.value = data.ndvi;
                inputs.soil.value = data.soil;
                if(data.resolved_name) inputs.loc.value = data.resolved_name;

                showToast("Data Fetched Successfully!");
                if(forecastBtn) forecastBtn.disabled = false;
            } else {
                showToast(data.error || "Location not found");
            }
        } catch (e) { showToast("API Error"); }

        autofillBtn.innerHTML = oldText;
        autofillBtn.disabled = false;
    });
}

if (form) {
    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        switchToCurrentView();

        resultBox.innerHTML = `<p style="color:#64748b">Analyzing...</p>`;

        const payload = {
            location: inputs.loc.value.trim(),
            rainfall: inputs.rain.value,
            elevation: inputs.elev.value,
            slope: inputs.slope.value,
            ndvi: inputs.ndvi.value,
            soil: inputs.soil.value
        };

        try {
            const resp = await fetch("/predict", {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify(payload)
            });
            const data = await resp.json();

            if (data.success) {
                updateCurrentUI(data, payload.location);

                fetch("/save_prediction", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        ...payload,
                        probability: data.probability,
                        risk: data.risk
                    })
                });

            } else {
                resultBox.innerHTML = `<p style="color:red">Error: ${data.error}</p>`;
            }
        } catch (err) {
            console.error(err);
            showToast("Prediction Failed");
        }
    });
}

function updateCurrentUI(data, loc) {
    const percent = Math.round(data.probability * 100);
    const risk = data.risk;
    drawCircle(percent, risk);

    riskBadge.textContent = `${risk} RISK`;
    riskBadge.className = `risk-badge badge-${risk.toLowerCase()}`;
    riskBadge.classList.remove("hidden");

    let advice = risk === "High" ? "🚨 Evacuate immediately." : risk === "Medium" ? "⚠️ Stay Alert." : "✅ Safe conditions.";

    resultBox.innerHTML = `
        <h3 style="margin:5px 0">${loc || "Location"}</h3>
        <p style="color:#64748b; font-size:0.9rem">Confidence: <b>${percent}%</b></p>
        <div class="advice-box advice-${risk.toLowerCase()}">${advice}</div>
    `;
    if(forecastBtn) forecastBtn.disabled = false;
}

if (forecastBtn) {
    forecastBtn.addEventListener("click", async () => {
        const place = inputs.loc.value.trim();
        if (!place) { showToast("Enter location first"); return; }

        switchToForecastView();
        if(forecastGrid) forecastGrid.innerHTML = `<p style="text-align:center; color:#64748b; margin-top:20px;">Fetching weather forecast...</p>`;

        const payload = {
            location: place,
            elevation: inputs.elev.value,
            slope: inputs.slope.value,
            ndvi: inputs.ndvi.value,
            soil: inputs.soil.value
        };

        try {
            const resp = await fetch("/predict_future", {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify(payload)
            });
            const data = await resp.json();

            if (data.success && forecastGrid) {
                forecastGrid.innerHTML = "";

                data.forecast.forEach(day => {
                    const card = document.createElement("div");
                    card.className = `forecast-card f-${day.risk.toLowerCase()}`;
                    card.innerHTML = `
                        <div>
                            <div class="f-date">${day.date}</div>
                            <div class="f-rain">Rain: ${day.rain}mm</div>
                        </div>
                        <div class="f-risk">${day.risk} (${day.prob}%)</div>
                    `;
                    forecastGrid.appendChild(card);
                });
            } else {
                if(forecastGrid) forecastGrid.innerHTML = `<p style="color:red">Failed to get forecast</p>`;
            }
        } catch (e) { showToast("Forecast Error"); }
    });
}

function switchToForecastView() {
    if(currentView) currentView.classList.add("hidden");
    if(forecastView) forecastView.classList.remove("hidden");
}
function switchToCurrentView() {
    if(forecastView) forecastView.classList.add("hidden");
    if(currentView) currentView.classList.remove("hidden");
}

if(backBtn) backBtn.addEventListener("click", switchToCurrentView);

function drawCircle(percent, risk) {
    const size = 140; const radius = 64;
    const circumference = 2 * Math.PI * radius;
    const offset = circumference - (percent / 100) * circumference;
    let color = risk === "High" ? "#ef4444" : risk === "Medium" ? "#f59e0b" : "#10b981";

    if(probCircle) {
        probCircle.innerHTML = `
            <svg width="${size}" height="${size}">
                <circle cx="70" cy="70" r="${radius}" stroke="#e2e8f0" stroke-width="12" fill="none"/>
                <circle cx="70" cy="70" r="${radius}" stroke="${color}" stroke-width="12" fill="none"
                    stroke-dasharray="${circumference}" stroke-dashoffset="${offset}"
                    transform="rotate(-90 70 70)" stroke-linecap="round" style="transition:1s"/>
                <text x="50%" y="50%" fill="#334155" text-anchor="middle" dominant-baseline="middle" font-weight="bold" font-size="24">${percent}%</text>
            </svg>
        `;
    }
}