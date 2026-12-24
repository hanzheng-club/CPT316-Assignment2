import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import server


def room_a(watts, occupied=1):
    """A complete Room A message whose total is the given watts."""
    return {'a-aircon': watts, 'a-kettle': 0, 'a-projector': 0, 'a-lights': 0, 'a-motion': occupied}


def room_b(watts, occupied=1):
    return {'b-computers': watts, 'b-fridge': 0, 'b-lights': 0, 'b-fan': 0, 'b-motion': occupied}


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.db = server.connect(':memory:')
        self.addCleanup(self.db.close)
        server.initialize(self.db)
        # Monday 14 December 2026, 11:00 in Malaysia, which is off-peak.
        self.now = datetime(2026, 12, 14, 3, tzinfo=timezone.utc)

    def add(self, watts, seconds=0, occupied=1):
        server.save_readings(self.db, 'room-a', room_a(watts, occupied), self.now + timedelta(seconds=seconds))

    def history(self, room='room-a', minutes=15, seconds=0):
        return server.get_history(self.db, room, minutes, self.now + timedelta(seconds=seconds))

    def test_range_boundaries_order_and_rooms(self):
        for watts, seconds in ((20, -901), (21, -900), (22, -1), (23, 0), (24, 1)):
            self.add(watts, seconds)
        server.save_readings(self.db, 'room-b', room_b(99), self.now)
        self.assertEqual([r['watts'] for r in self.history()['readings']], [21, 22, 23])
        self.assertEqual([r['watts'] for r in self.history('room-b')['readings']], [99])
        self.assertIsNone(self.history('missing'))

    def test_room_total_and_appliances(self):
        values = {'a-aircon': 800, 'a-kettle': 1500, 'a-projector': 280, 'a-lights': 120, 'a-motion': 1}
        for seconds in (0, 10):
            server.save_readings(self.db, 'room-a', values, self.now + timedelta(seconds=seconds))
        result = self.history(seconds=10)
        self.assertEqual([(r['watts'], r['occupied']) for r in result['readings']], [(2700, True)] * 2)
        self.assertEqual({a['name']: a['watts'] for a in result['appliances']},
                         {'Air conditioner': 800, 'Kettle': 1500, 'Projector': 280, 'Lights': 120})
        self.assertAlmostEqual(result['energy_kwh'], 2700 * 10 / 3_600_000)
        kettle = next(a for a in result['appliances'] if a['name'] == 'Kettle')
        self.assertAlmostEqual(kettle['energy_kwh'], 1500 * 10 / 3_600_000)

    def test_energy_average_and_peak(self):
        self.add(1000, 0)
        self.add(2000, 10)   # 1500 W average for 10 s = 15000 J
        self.add(2000, 100)  # 90 s outage adds nothing
        self.add(1000, 110)  # 15000 J
        result = self.history(seconds=110)
        self.assertAlmostEqual(result['energy_kwh'], 30000 / 3_600_000)
        self.assertAlmostEqual(result['cost'], 30000 / 3_600_000 * 0.2443)
        self.assertEqual(result['average_watts'], 1500)
        self.assertEqual(result['peak_watts'], 2000)
        empty = self.history('room-b')
        self.assertEqual((empty['energy_kwh'], empty['cost'], empty['average_watts'], empty['peak_watts']),
                         (0, 0, None, None))

    def test_tariff_rates(self):
        general, time_of_use = self.db.execute('SELECT * FROM tariffs ORDER BY id').fetchall()
        for day, hour, rate in ((14, 13, 0.2443), (14, 14, 0.2852), (14, 21, 0.2852), (14, 22, 0.2443),
                                (19, 15, 0.2443)):  # The 19th is a Saturday.
            time = datetime(2026, 12, day, hour, tzinfo=server.MALAYSIA).astimezone(timezone.utc)
            with self.subTest(day=day, hour=hour):
                self.assertEqual(server.rate_at(time_of_use, time), rate)
                self.assertEqual(server.rate_at(general, time), 0.2703)

    def test_high_usage_alerts(self):
        for i, watts in enumerate([2000, 2000, 1500, 1900, 2000, 1800, 2100, 500, 1600, 1600, 1600]):
            self.add(watts, i)
        times = [r['recorded_at'] for r in self.history(seconds=10)['readings']]
        self.assertEqual(self.history(seconds=10)['alerts'], [
            {'kind': 'High usage', 'started_at': times[5], 'ended_at': times[7], 'peak_watts': 2100, 'limit_watts': 1500},
            {'kind': 'High usage', 'started_at': times[10], 'ended_at': None, 'peak_watts': 1600, 'limit_watts': 1500},
        ])
        self.assertEqual(self.history('room-b')['alerts'], [])

    def test_left_on_alert(self):
        for i in range(3):
            self.add(400, i, occupied=1)
        self.assertEqual(self.history(seconds=2)['alerts'], [])
        for i in range(3, 6):
            self.add(400, i, occupied=0)
        self.assertEqual([(a['kind'], a['ended_at']) for a in self.history(seconds=5)['alerts']], [('Left on', None)])
        self.add(50, 6, occupied=0)  # Switched off, although the room is still empty.
        self.assertIsNotNone(self.history(seconds=6)['alerts'][0]['ended_at'])

    def test_outage_ends_alert_and_restarts_count(self):
        for seconds in (0, 1, 2, 100, 101):
            self.add(2000, seconds)
        alerts = self.history(seconds=101)['alerts']
        self.assertEqual([a['ended_at'] for a in alerts], [server.to_text(self.now + timedelta(seconds=2))])
        self.add(2000, 102)
        self.assertEqual(len(self.history(seconds=102)['alerts']), 2)

    def test_alert_period(self):
        for seconds in (0, 1, 2):
            self.add(2000, seconds)
        self.add(500, 3)
        self.assertEqual(len(self.history(seconds=3 + 900)['alerts']), 1)
        self.assertEqual(self.history(seconds=4 + 900)['alerts'], [])

    def test_custom_threshold(self):
        server.set_threshold(self.db, 'room-a', 2000)
        server.initialize(self.db)  # A restart must keep the saved value.
        for i in range(3):
            self.add(2000, i)
        self.assertEqual(self.history(seconds=2)['alerts'], [])
        self.assertEqual(self.history()['threshold'], 2000)

    def test_alert_keeps_its_limit(self):
        for i in range(3):
            self.add(2000, i)
        server.set_threshold(self.db, 'room-a', 500)
        self.add(2000, 3)
        self.assertEqual([a['limit_watts'] for a in self.history(seconds=3)['alerts']], [1500])

    def test_older_database_gains_limit_column(self):
        self.db.execute('ALTER TABLE alerts DROP COLUMN limit_watts')
        self.db.execute("INSERT INTO alerts (room_id, kind, started_at, ended_at, peak_watts) "
                        "VALUES ('room-a', 'High usage', ?, ?, 1600)", (server.to_text(self.now),) * 2)
        server.initialize(self.db)
        server.initialize(self.db)  # Starting again must not add it twice.
        self.assertEqual([a['limit_watts'] for a in self.history()['alerts']], [None])

    def test_foreign_keys(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO readings (device_id, value, recorded_at) VALUES ('missing', 1, '')")

    def test_configuration(self):
        with patch.dict('os.environ', {}, clear=True):
            self.assertEqual(server.load_threshold(), 1500)
        with patch.dict('os.environ', {'ALERT_THRESHOLD': '1200.5'}):
            self.assertEqual(server.load_threshold(), 1200.5)
        for value in ('bad', 'nan', 'inf', '0', '10001', ''):
            with self.subTest(value=value), patch.dict('os.environ', {'ALERT_THRESHOLD': value}):
                with self.assertRaises(ValueError):
                    server.load_threshold()

    def test_minutes_validation(self):
        self.assertEqual(server.parse_minutes({}), 15)
        self.assertEqual(server.parse_minutes({'minutes': ['60']}), 60)
        for values in ([''], ['0'], ['-1'], ['1.5'], ['abc'], ['1441'], ['9'*5000], ['15', '60']):
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    server.parse_minutes({'minutes': values})

    def test_post_validation_and_persistence(self):
        # Exercise the actual HTTP handler without binding a network socket.
        def message(readings, room='room-a'):
            return json.dumps({'room': room, 'readings': readings}).encode()

        invalid = [b'bad', b'\xff', b'{}', b'[]', b'null', message([]), message({}), message(None)]
        invalid += [message(room_a(value)) for value in ('34', True, None, -1, 10001, float('nan'), float('inf'))]
        invalid += [message(room_a(24, occupied)) for occupied in (2, 0.5, True)]
        invalid += [message(room_a(24), 'missing'), message(room_a(24), 'room-b'), message(room_a(24), ['room-a']),
                    message({'a-aircon': 24}), message({**room_a(24), 'b-fan': 1})]
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'test.sqlite3'
            with closing(server.connect(database)) as db, db:
                server.initialize(db)
            with patch.object(server, 'DATABASE', database):
                for body in invalid + [message(room_a(24))]:
                    handler = object.__new__(server.Handler)
                    handler.path = '/readings'
                    handler.headers = {'Content-Length': str(len(body))}
                    handler.rfile = io.BytesIO(body)
                    responses = []
                    handler.respond = lambda code, result: responses.append(code)
                    handler.do_POST()
                    with self.subTest(body=body):
                        self.assertEqual(responses, [400] if body in invalid else [201])
            with closing(server.connect(database)) as db:
                rows = db.execute('SELECT device_id, value FROM readings').fetchall()
                self.assertEqual(dict(map(tuple, rows)), room_a(24))


if __name__ == '__main__':
    unittest.main()
