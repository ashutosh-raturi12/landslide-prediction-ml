// Manual classroom demo. Environmental layers use map.js and never call /predict.
const field = id => document.getElementById(id);
const form = field('predict-form');
const initial = new URLSearchParams(location.search);
const fields = ['location','rainfall','elevation','slope','ndvi','soil'];
if (initial.has('location')) {
    field('origin').textContent = (initial.get('mode') === 'town'
        ? 'Town example using available medians for elevation, slope and NDVI. Rain is filled only for a single reporting town station. The values can come from different sites.'
        : 'Point values are included where available. Rain is filled only for a gauge at the pin.')
        + ' Supply missing demo values manually. Soil fractions alone do not establish a soil type.';
    for (const id of fields) field(id).value = initial.get(id) ?? '';
}

async function post(url, data) {
    const response = await fetch(url, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(data)
    });
    const result = await response.json();
    if (!response.ok || !result.success) throw new Error(result.error || 'Request failed');
    return result;
}

form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('button[type=submit]');
    button.disabled = true;
    field('error').textContent = '';
    const input = Object.fromEntries(fields.map(id => [id, field(id).value.trim()]));
    try {
        const {risk, probability} = await post('/predict', input);
        await post('/save_prediction', {...input, risk, probability});
        location.href = '/result?' + new URLSearchParams({location:input.location, risk, probability});
    } catch (err) {
        field('error').textContent = err.message;
        button.disabled = false;
    }
});
