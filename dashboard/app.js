const room = document.querySelector('#room');
const status = document.querySelector('#status');
const historyList = document.querySelector('#history');
let requestId = 0;
async function refresh() {
  const id = ++requestId;
  try {
    const response = await fetch('/api/history?room=' + encodeURIComponent(room.value));
    if (!response.ok) throw new Error('History unavailable');
    const data = await response.json();
    if (id !== requestId) return;
    const latest = data.readings.at(-1);
    status.textContent = latest
      ? latest.celsius + ' °C — ' + (data.alert ? 'High temperature alert' : 'No active alert')
      : 'Waiting for the first reading.';
    historyList.replaceChildren(...data.readings.slice(-10).reverse().map(reading => {
      const row = document.createElement('li');
      row.textContent = new Date(reading.recorded_at).toLocaleTimeString() + ' — ' + reading.celsius + ' °C';
      return row;
    }));
  } catch {
    if (id !== requestId) return;
    status.textContent = 'Could not load readings.';
    historyList.replaceChildren();
  }
}
room.addEventListener('change', refresh);
refresh();
setInterval(refresh, 2500);
