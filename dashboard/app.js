const ROOMS = [
  { id: 'room-a', name: 'Room A', key: 'a' },
  { id: 'room-b', name: 'Room B', key: 'b' },
];
const STALE_MS = 10000; // The simulator publishes at least every 5 seconds.
const GAP_MS = 15000; // Same limit as MAX_GAP_SECONDS in backend/server.py.

const $ = selector => document.querySelector(selector);
const watts = value => value == null ? '–' : Math.round(value).toLocaleString() + ' W';
const kwh = value => value.toFixed(3) + ' kWh';
const clock = time => new Date(time).toLocaleTimeString([], { hourCycle: 'h23' });

let rooms = []; // Latest history reply per room, with its name and key.
let requestId = 0; // Lets a newer refresh discard an older reply.

function setState(element, text, level = '') {
  element.className = 'state ' + level;
  if (element.textContent !== text) element.textContent = text;
}

async function getJson(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(url + ' returned ' + response.status);
  return response.json();
}

// Load everything again, keeping the last values on screen if that fails.
async function refresh() {
  const id = ++requestId;
  const minutes = $('#period').value;
  try {
    const status = await getJson('/api/status');
    if (id !== requestId) return;
    if (status.backend !== 'up') setState($('#connection'), 'Backend offline', 'bad');
    else if (status.mqtt !== 'connected') setState($('#connection'), 'MQTT offline', 'bad');
    else setState($('#connection'), 'Connected', 'good');

    const replies = await Promise.all(ROOMS.map(room =>
      getJson('/api/history?room=' + room.id + '&minutes=' + minutes)));
    if (id !== requestId) return;
    rooms = ROOMS.map((room, i) => ({ ...room, ...replies[i] }));
  } catch (error) {
    if (id !== requestId) return;
    // A TypeError means Node-RED itself did not answer.
    setState($('#connection'), error instanceof TypeError ? 'Node-RED offline' : 'Backend offline', 'bad');
  }
  if (rooms.length) render();
}

function render() {
  let totalPower = null;
  for (const room of rooms) {
    const card = $('#' + room.id);
    const latest = room.readings.at(-1);
    const fresh = latest && Date.now() - new Date(latest.recorded_at) < STALE_MS;
    if (fresh) totalPower += latest.watts;

    card.querySelector('.power').textContent = watts(latest?.watts);
    card.querySelector('[data-field=energy]').textContent = kwh(room.energy_kwh);
    card.querySelector('[data-field=average]').textContent = watts(room.average_watts);
    card.querySelector('[data-field=peak]').textContent = watts(room.peak_watts);
    const state = card.querySelector('.state');
    if (!fresh) setState(state, 'No recent data');
    else if (room.alert) setState(state, 'High usage', 'bad');
    else setState(state, 'Normal', 'good');
  }

  const alerts = rooms.flatMap(room => room.alerts.map(alert => ({ ...alert, name: room.name })))
    .sort((x, y) => y.started_at.localeCompare(x.started_at));
  const readings = rooms.flatMap(room => room.readings.slice(-10).map(reading => ({ ...reading, name: room.name })))
    .sort((x, y) => y.recorded_at.localeCompare(x.recorded_at));

  $('#total .power').textContent = watts(totalPower);
  $('#total [data-field=energy]').textContent = kwh(rooms.reduce((sum, room) => sum + room.energy_kwh, 0));
  $('#total [data-field=alerts]').textContent = alerts.length;
  fillTable($('#alerts'), 'No alerts', 4, alerts.slice(0, 10).map(alert =>
    [alert.name, clock(alert.started_at), duration(alert), watts(alert.peak_watts)]));
  fillTable($('#readings'), 'No readings', 3, readings.slice(0, 10).map(reading =>
    [reading.name, clock(reading.recorded_at), watts(reading.watts)]));
  drawChart();
}

function duration(alert) {
  if (!alert.ended_at) return 'Ongoing';
  const seconds = Math.round((new Date(alert.ended_at) - new Date(alert.started_at)) / 1000);
  return seconds < 60 ? seconds + ' s' : Math.floor(seconds / 60) + ' min ' + seconds % 60 + ' s';
}

function fillTable(body, emptyText, columns, rows) {
  body.replaceChildren(...(rows.length ? rows : [[emptyText]]).map(cells => {
    const row = document.createElement('tr');
    cells.forEach((text, i) => {
      const cell = row.insertCell();
      cell.textContent = text;
      if (i === columns - 1) cell.className = 'number';
      if (cells.length === 1) cell.colSpan = columns;
    });
    return row;
  }));
}

// Scales shared by the drawing code and the hover readout.
const margin = { top: 10, right: 16, bottom: 24, left: 44 };
let scale;

function add(tag, attributes, text = '') {
  const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const name in attributes) element.setAttribute(name, attributes[name]);
  element.textContent = text;
  $('#chart').append(element);
}

function drawChart() {
  const svg = $('#chart');
  const right = svg.clientWidth - margin.right;
  const bottom = svg.clientHeight - margin.bottom;
  const threshold = rooms[0].threshold;
  const step = [100, 200, 500, 1000, 2000, 5000].find(size =>
    Math.max(threshold, ...rooms.map(room => room.peak_watts)) * 1.1 <= size * 5) ?? 5000;
  const end = Date.now();
  const span = $('#period').value * 60000;
  const x = time => margin.left + (time - end + span) / span * (right - margin.left);
  const y = value => bottom - value / (step * 5) * (bottom - margin.top);
  scale = { x, right, bottom };

  svg.replaceChildren();
  for (let value = 0; value <= step * 5; value += step) {
    add('line', { x1: margin.left, x2: right, y1: y(value), y2: y(value) });
    add('text', { x: margin.left - 8, y: y(value) + 4, 'text-anchor': 'end' }, value.toLocaleString());
  }
  const tick = span / 5; // 1, 3 or 12 minutes, so labels fall on whole minutes.
  for (let time = Math.ceil((end - span) / tick) * tick; time <= end; time += tick) {
    add('text', { x: x(time), y: bottom + 18, 'text-anchor': 'middle' }, clock(time).slice(0, 5));
  }
  add('line', { class: 'threshold', x1: margin.left, x2: right, y1: y(threshold), y2: y(threshold) });
  add('text', { x: margin.left + 6, y: y(threshold) - 6 }, 'Alert threshold ' + watts(threshold));

  for (const room of rooms) {
    let path = '';
    let previous = -Infinity;
    for (const reading of room.readings) {
      const time = +new Date(reading.recorded_at);
      // Start a new segment after an outage instead of drawing across it.
      path += (time - previous > GAP_MS ? 'M' : 'L') + x(time).toFixed(1) + ' ' + y(reading.watts).toFixed(1);
      previous = time;
    }
    if (path) add('path', { class: room.key, d: path });
  }
  add('line', { id: 'cursor', y1: margin.top, y2: bottom, visibility: 'hidden' });
  if (hoverX != null) showTooltip();
}

let hoverX = null;

function showTooltip() {
  if (!scale) return;
  const nearest = rooms.map(room => ({ room, reading: room.readings.reduce((best, reading) => {
    const distance = Math.abs(scale.x(new Date(reading.recorded_at)) - hoverX);
    return !best || distance <= best.distance ? { ...reading, distance } : best;
  }, null) })).filter(item => item.reading && item.reading.distance < 20);
  $('#tooltip').hidden = !nearest.length;
  $('#cursor').setAttribute('visibility', nearest.length ? 'visible' : 'hidden');
  if (!nearest.length) return;

  const position = scale.x(new Date(nearest[0].reading.recorded_at));
  $('#cursor').setAttribute('x1', position);
  $('#cursor').setAttribute('x2', position);
  $('#tooltip').textContent = [clock(nearest[0].reading.recorded_at),
    ...nearest.map(({ room, reading }) => room.name + '  ' + watts(reading.watts))].join('\n');
  const flip = position > scale.right / 2;
  $('#tooltip').style.left = flip ? 'auto' : position + 10 + 'px';
  $('#tooltip').style.right = flip ? $('#plot').clientWidth - position + 10 + 'px' : 'auto';
}

$('#plot').addEventListener('pointermove', event => {
  hoverX = event.clientX - $('#plot').getBoundingClientRect().left;
  showTooltip();
});
$('#plot').addEventListener('pointerleave', () => {
  hoverX = null;
  $('#tooltip').hidden = true;
  $('#cursor')?.setAttribute('visibility', 'hidden');
});
$('#period').addEventListener('change', refresh);
window.addEventListener('resize', () => rooms.length && drawChart());

// Node-RED sends a message for each saved reading. Reconnect if it restarts.
function listen() {
  const socket = new WebSocket(location.origin.replace('http', 'ws') + '/ws/readings');
  socket.onmessage = refresh;
  socket.onclose = () => setTimeout(listen, 2000);
}
listen();
refresh();
setInterval(refresh, 5000); // Notices outages, when no readings arrive.
