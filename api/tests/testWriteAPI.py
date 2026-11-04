# ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ##
#  Tests for writing values through the REST API (PUT /command/<name>).
#
#  The serial interface is simulated; each test checks what would have been sent to the heating.
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
# ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ##

import unittest
from datetime import date
from unittest.mock import patch, MagicMock

import pyvcontrol.viAPI as api
from pyvcontrol.viCommand import viCommand
from pyvcontrol.viControl import viControl, viValueException, viCommandRejected, viControlException, ctrlcode
from pyvcontrol.viControl import WeekEnergy, viControlBusy, viSerial, control_set
from pyvcontrol.viData import viData
from pyvcontrol.viTelegram import viTelegram
from tests.testWO1C import MockViSerial, response

ACK = ctrlcode['acknowledge']
INIT = ACK  # answer to the sync sequence in initialize_communication()


def error_response(mode, address_hex, count):
    body = bytes([0x03, mode]) + bytes.fromhex(address_hex) + bytes([count])
    packet = bytes([0x41, len(body)]) + body
    return packet + viTelegram._checksum_byte(packet)


class TestWriteAPI(unittest.TestCase):

    def put(self, command, body, serial):
        with patch('pyvcontrol.viControl.viSerial', return_value=serial):
            return api.app.test_client().put(f'{api.basepath}command/{command}', json=body)

    @staticmethod
    def heating(address_hex, before, after=None):
        """Simulated heating: answers the first read with `before`; if `after` is given,
        also confirms a write and answers the read-back with `after`."""
        source = INIT + ACK + response(0x01, address_hex, len(before), before)
        if after is not None:
            source += ACK + response(0x02, address_hex, len(after))
            source += ACK + response(0x01, address_hex, len(after), after)
        return MockViSerial(source)

    # --- successful writes ---------------------------------------------------------------

    def assertWritten(self, command, address_hex, value, before, telegram_hex, previous):
        new = bytes.fromhex(telegram_hex)[7:-1]  # value bytes of the write telegram
        serial = self.heating(address_hex, before, new)
        r = self.put(command, {'value': value}, serial)
        self.assertEqual(r.status_code, 200, r.get_json())
        data = r.get_json()
        self.assertEqual((data['value'], data['previous'], data['changed']), (value, previous, True))
        self.assertIn(bytes.fromhex(telegram_hex) + ACK, bytes(serial.sink))

    def test_write_hot_water_setpoint(self):
        # 50.0 -> 45.0 °C = 450 = C2 01, little endian
        self.assertWritten('SolltempWarmwasser', '6000', 45.0, b'\xf4\x01',
                           '41 07 00 02 60 00 02 c2 01 2e', 50.0)

    def test_write_room_setpoint(self):
        # 21.0 -> 21.5 °C = 215 = D7 00
        self.assertWritten('RaumtempSollHK1', '2000', 21.5, b'\xd2\x00',
                           '41 07 00 02 20 00 02 d7 00 02', 21.0)

    def test_write_heating_curve_level(self):
        # -3.0 -> -4.0 = -40 = D8 FF (signed, little endian)
        self.assertWritten('HKLNiveau', '2006', -4.0, b'\xe2\xff',
                           '41 07 00 02 20 06 02 d8 ff 08', -3.0)

    def test_write_heating_curve_slope(self):
        # 0.2 -> 0.3 = 3 = 03 00
        self.assertWritten('HKLNeigung', '2007', 0.3, b'\x02\x00',
                           '41 07 00 02 20 07 02 03 00 35', 0.2)

    # --- read before write ---------------------------------------------------------------

    READ_ROOM_SETPOINT = bytes.fromhex('41 05 00 01 20 00 02 28')

    def test_unchanged_value_is_not_written(self):
        serial = self.heating('2000', b'\xd2\x00')  # heating already has 21.0 °C
        r = self.put('RaumtempSollHK1', {'value': 21.0}, serial)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual((r.get_json()['value'], r.get_json()['changed']), (21.0, False))
        # only the read telegram went to the heating, no write
        self.assertEqual(bytes(serial.sink), self.READ_ROOM_SETPOINT + ACK)

    def test_same_value_after_rounding_is_not_written(self):
        # the heating stores tenths: 21.04 is encoded as 210, like 21.0
        serial = self.heating('2000', b'\xd2\x00')
        r = self.put('RaumtempSollHK1', {'value': 21.04}, serial)
        self.assertEqual(r.get_json()['changed'], False)
        self.assertEqual(bytes(serial.sink), self.READ_ROOM_SETPOINT + ACK)

    def test_read_back_differs(self):
        # heating confirms the write but still reports the old value
        serial = self.heating('2000', b'\xd2\x00', b'\xd2\x00')
        r = self.put('RaumtempSollHK1', {'value': 22.0}, serial)
        self.assertEqual(r.status_code, 502, r.get_json())
        data = r.get_json()
        self.assertEqual((data['value'], data['requested'], data['changed']), (21.0, 22.0, True))

    def test_failed_read_prevents_write(self):
        serial = MockViSerial(INIT + ACK + error_response(0x01, '2000', 2))
        r = self.put('RaumtempSollHK1', {'value': 22.0}, serial)
        self.assertEqual(r.status_code, 503, r.get_json())
        self.assertEqual(bytes(serial.sink), self.READ_ROOM_SETPOINT + ACK)

    # --- rejected before anything is sent ------------------------------------------------

    def assertRejected(self, command, body, http_code):
        serial = MockViSerial()
        r = self.put(command, body, serial)
        self.assertEqual(r.status_code, http_code, r.get_json())
        self.assertEqual(bytes(serial.sink), b'', 'nothing may be sent to the heating')
        return r.get_json()

    def test_out_of_range(self):
        msg = self.assertRejected('SolltempWarmwasser', {'value': 600}, 400)['message']
        self.assertIn('between 10 and 60', msg)
        self.assertRejected('SolltempWarmwasser', {'value': 9.9}, 400)
        self.assertRejected('SolltempWarmwasser', {'value': float('nan')}, 400)

    def test_wrong_value_type(self):
        self.assertRejected('SolltempWarmwasser', {'value': '45'}, 400)
        self.assertRejected('SolltempWarmwasser', {'value': True}, 400)
        self.assertRejected('SolltempWarmwasser', {'value': None}, 400)

    def test_missing_body(self):
        self.assertRejected('SolltempWarmwasser', None, 400)
        self.assertRejected('SolltempWarmwasser', {'wert': 45}, 400)

    def test_number_without_limits_is_blocked(self):
        vc = viCommand('Test', 'IU10', '7304', 2, access_mode='RW')
        with self.assertRaises(viValueException) as ctx:
            viControl.validate_write(vc, 2.0)
        self.assertIn('min_value/max_value', str(ctx.exception))

    def test_hysteresis_is_read_only(self):
        # no limits known from the service manual yet, so not writable
        self.assertRejected('Hysterese_Vorlauf_lowerLimit', {'value': 2.0}, 403)
        self.assertRejected('Hysterese_Vorlauf_upperLimit', {'value': 4.0}, 403)

    def test_heating_curve_out_of_range(self):
        self.assertRejected('RaumtempSollHK1', {'value': 31}, 400)
        self.assertRejected('HKLNiveau', {'value': -15.5}, 400)
        self.assertRejected('HKLNeigung', {'value': 3.6}, 400)

    def test_operating_mode_is_read_only(self):
        # switched via relay ("externe Aufschaltung")
        self.assertRejected('Betriebsmodus', {'value': 'HEATING_WW'}, 403)

    def test_read_only_command(self):
        self.assertRejected('Aussentemperatur', {'value': 20}, 403)

    def test_unknown_command(self):
        self.assertRejected('GibtEsNicht', {'value': 1}, 404)

    def test_writing_disabled(self):
        with patch.object(api.VC_CONFIG, 'get_api_write_enabled', return_value=False):
            self.assertRejected('SolltempWarmwasser', {'value': 45.0}, 403)

    # --- heating answers with an error ---------------------------------------------------

    def test_device_rejects_write(self):
        # read works (50.0 °C), the write telegram is answered with an error
        serial = MockViSerial(INIT + ACK + response(0x01, '6000', 2, b'\xf4\x01')
                              + ACK + error_response(0x02, '6000', 2))
        r = self.put('SolltempWarmwasser', {'value': 45.0}, serial)
        self.assertEqual(r.status_code, 503, r.get_json())


class TestReadAll(unittest.TestCase):
    """GET /commands/all with one command refused by the heating."""

    def read_all(self, failing_command, exception):
        def read(cmd):
            if cmd == failing_command:
                raise exception
            return viData.create('IUNON', b'\x01\x00')
        vo = MagicMock()
        vo.execute_read_command.side_effect = read
        vo.read_current_week_energy.return_value = WEEK_43
        with patch.object(api, 'viControl', return_value=vo):
            return api.app.test_client().get(f'{api.basepath}commands/all')

    def test_rejected_command_does_not_stop_the_others(self):
        r = self.read_all('Verdichter_Leistung', viCommandRejected('read Verdichter_Leistung returned an error'))
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn('error', data['Verdichter_Leistung'])
        self.assertEqual(data['Aussentemperatur']['raw'], 1)
        self.assertEqual(data['Hysterese_Vorlauf_upperLimit']['raw'], 1)  # last command still read

    def test_lost_connection_aborts(self):
        r = self.read_all('Verdichter_Leistung', viControlException('Expected acknowledge byte, received b""'))
        self.assertEqual(r.status_code, 503)

    def test_includes_week_energy(self):
        data = self.read_all(None, None).get_json()
        self.assertEqual(data['EnergieWoche_Gesamt_Strom']['raw'], 35.5)
        self.assertEqual(data['Aussentemperatur']['raw'], 1)

    def test_energy_failure_keeps_other_values(self):
        vo = MagicMock()
        vo.execute_read_command.return_value = viData.create('IUNON', b'\x01\x00')
        vo.read_current_week_energy.side_effect = viCommandRejected('call Energiebilanz returned an error')
        with patch.object(api, 'viControl', return_value=vo):
            r = api.app.test_client().get(f'{api.basepath}commands/all')
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn('error', data['EnergieWoche'])
        self.assertEqual(data['Aussentemperatur']['raw'], 1)


# Vitocal 200-A, Sunday 2026-10-25
WEEK_43 = WeekEnergy(2026, 43, date(2026, 10, 19), 131.5, 27.0, 15.5, 8.5, 0.0, 0.0)


class TestEnergyWeekAPI(unittest.TestCase):

    def get_week(self, week):
        vo = MagicMock()
        vo.read_current_week_energy.return_value = week
        with patch.object(api, 'viControl', return_value=vo):
            return api.app.test_client().get(f'{api.basepath}energy/week')

    def test_entries_for_home_assistant(self):
        r = self.get_week(WEEK_43)
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data['EnergieWoche_Gesamt_Strom'], {
            'command': 'EnergieWoche_Gesamt_Strom', 'raw': 35.5, 'unit': 'kWh', 'value': '35.5kWh',
            'measurement': 'energy', 'state_class': 'total_increasing',
            'week': 43, 'week_start': '2026-10-19'})
        self.assertEqual(data['EnergieWoche_Heizen_Waerme']['raw'], 131.5)
        self.assertEqual(data['EnergieWoche_WW_Strom']['raw'], 8.5)
        self.assertEqual(data['ArbeitszahlWoche_Heizen']['raw'], 4.87)
        self.assertEqual(data['ArbeitszahlWoche_WW']['raw'], 1.82)
        self.assertEqual(data['ArbeitszahlWoche_Gesamt']['raw'], 4.14)
        self.assertEqual(data['ArbeitszahlWoche_Gesamt']['state_class'], 'measurement')
        self.assertEqual(len(data), 9)

    def test_monday_without_consumption(self):
        monday = WeekEnergy(2026, 44, date(2026, 10, 26), 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        data = self.get_week(monday).get_json()
        self.assertEqual(data['EnergieWoche_Gesamt_Strom']['raw'], 0.0)
        self.assertIsNone(data['ArbeitszahlWoche_Gesamt']['raw'])
        self.assertIsNone(data['ArbeitszahlWoche_Gesamt']['value'])


class TestValidateWrite(unittest.TestCase):

    def test_length_mismatch_is_blocked(self):
        # 300 does not fit into a 1-byte IUNON value
        vc = viCommand('Test', 'IUNON', '7000', 1, access_mode='RW', min_value=0, max_value=1000)
        with self.assertRaises(viValueException):
            viControl.validate_write(vc, 300)

    def test_value_uses_command_length(self):
        vc = viCommand('Test', 'IUNON', '7000', 1, access_mode='RW', min_value=0, max_value=255)
        self.assertEqual(bytes(viControl.validate_write(vc, 200)), b'\xc8')

    def test_heating_curve_limits_are_inclusive(self):
        get = api.VC_CONFIG.get_command
        self.assertEqual(bytes(viControl.validate_write(get('HKLNeigung'), 3.5)), b'\x23\x00')
        self.assertEqual(bytes(viControl.validate_write(get('HKLNiveau'), -15)), b'\x6a\xff')
        self.assertEqual(bytes(viControl.validate_write(get('RaumtempSollHK1'), 10)), b'\x64\x00')

    def test_limits_are_stored(self):
        vc = viCommand('Test', 'IS10', '6000', 2, min_value=10, max_value=60)
        self.assertEqual((vc.min_value, vc.max_value, vc.length), (10, 60, 2))


class TestSerialLock(unittest.TestCase):
    """Only one request may use the Optolink interface at a time."""

    def setUp(self):
        self.lock = viSerial._viessmann_lock

    def assertLockFree(self):
        self.assertTrue(self.lock.acquire(blocking=False), 'lock must be released')
        self.lock.release()

    def test_busy_interface_raises(self):
        self.lock.acquire()
        try:
            with self.assertRaises(viControlBusy):
                viSerial(control_set, 'port', lock_timeout=0.01).connect()
        finally:
            self.lock.release()

    def test_port_error_releases_lock(self):
        vs = viSerial(control_set, 'port', lock_timeout=0.01)
        vs._serial = MagicMock()
        vs._serial.open.side_effect = OSError('no such device')
        with self.assertRaises(viControlException) as ctx:
            vs.connect()
        self.assertNotIsInstance(ctx.exception, viControlBusy)
        self.assertLockFree()

    def test_disconnect_twice(self):
        vs = viSerial(control_set, 'port', lock_timeout=0.01)
        vs._serial = MagicMock()
        vs.connect()
        vs.disconnect()
        vs.disconnect()  # used to release the lock a second time (RuntimeError)
        self.assertLockFree()

    def test_disconnect_without_connect(self):
        viSerial(control_set, 'port', lock_timeout=0.01).disconnect()
        self.assertLockFree()

    def test_close_releases_lock(self):
        vs = viSerial(control_set, 'port', lock_timeout=0.01)
        vs._serial = MagicMock()
        with patch('pyvcontrol.viControl.viSerial', return_value=vs):
            with viControl():
                self.assertFalse(self.lock.acquire(blocking=False))
        self.assertLockFree()


class TestBusyAPI(unittest.TestCase):
    """Another request holds the interface: 503 with status busy, nothing is sent."""

    def assertBusy(self, r):
        self.assertEqual(r.status_code, 503, r.get_json())
        self.assertEqual(r.get_json()['status'], 'busy')
        self.assertEqual(r.headers['Retry-After'], str(api.BUSY_RETRY_AFTER))

    def test_read_all_while_busy(self):
        with patch.object(api, 'viControl', side_effect=viControlBusy('Optolink interface busy')):
            self.assertBusy(api.app.test_client().get(f'{api.basepath}commands/all'))

    def test_write_while_busy(self):
        # real lock, held by a "running" /commands/all
        lock = viSerial._viessmann_lock
        lock.acquire()
        try:
            with patch.object(api.VC_CONFIG, 'get_serial_lock_timeout', return_value=0.01):
                r = api.app.test_client().put(f'{api.basepath}command/SolltempWarmwasser', json={'value': 45.0})
        finally:
            lock.release()
        self.assertBusy(r)

    def test_other_errors_are_not_busy(self):
        with patch.object(api, 'viControl', side_effect=viControlException('Could not open port')):
            r = api.app.test_client().get(f'{api.basepath}status')
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.get_json()['status'], 'error')
        self.assertNotIn('Retry-After', r.headers)


class TestInfoAPI(unittest.TestCase):

    def test_info(self):
        vo = MagicMock()
        vo.read_device_info.return_value = viData.create('DI', bytes.fromhex('204c041900010203'))
        with patch.object(api, 'viControl', return_value=vo):
            r = api.app.test_client().get(f'{api.basepath}info')
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data['device']['device_id'], '204C')
        self.assertEqual(data['device']['data_point_list'], 'CU401B_A')
        self.assertIs(data['api']['write_enabled'], api.VC_CONFIG.get_api_write_enabled())
        vo.close.assert_called_once()

    def test_info_not_in_command_list(self):
        names = [c['name'] for c in api.app.test_client().get(f'{api.basepath}commands').get_json()]
        self.assertNotIn('Geraetekennung', names)


class TestInvalidValue(unittest.TestCase):

    def test_invalid_sensor_has_no_value(self):
        vo = MagicMock()
        vo.execute_read_command.return_value = viData.create('IS10S', b'\x00\x00\x46')
        with patch.object(api, 'viControl', return_value=vo):
            data = api.app.test_client().get(f'{api.basepath}command/TempSauggas').get_json()
        self.assertEqual((data['raw'], data['value']), (None, None))


if __name__ == '__main__':
    unittest.main()
