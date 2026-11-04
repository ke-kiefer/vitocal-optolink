# ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ##
#  Tests for Vitotronic 200 WO1C specifics (Vitocal 200-A, device id 0x204C).
#
#  Telegrams marked "log" are real responses from tests/testViessmann.log.
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
# ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ##

import unittest
from datetime import date
from struct import pack
from unittest.mock import patch

from pyvcontrol.viConfig import VC_CONFIG
from pyvcontrol.viControl import viControl, viControlException, viValueException, ctrlcode, control_set
from pyvcontrol.viData import viData, viDataException
from pyvcontrol.viTelegram import viTelegram


def decode(telegram_hex, command_name):
    """Decodes a response telegram with the data type of the given command."""
    vt = viTelegram.from_bytes(bytes.fromhex(telegram_hex))
    vc = VC_CONFIG.get_command(command_name)
    return viData.create(vc.type, vt.payload, unit=vc.unit)


def response(mode, address_hex, count, data=b''):
    """Builds a P300 response telegram: 41 LL 01 <mode> <addr> <count> <data> <checksum>."""
    body = bytes([0x01, mode]) + bytes.fromhex(address_hex) + bytes([count]) + data
    packet = bytes([0x41, len(body)]) + body
    return packet + viTelegram._checksum_byte(packet)


class MockViSerial:
    def __init__(self, source=b''):
        self.sink = bytearray()
        self.source = source
        self.cursor = 0

    def connect(self):
        pass

    def disconnect(self):
        pass

    def send(self, payload):
        self.sink += bytes(payload)

    def read(self, length):
        answer = self.source[self.cursor:self.cursor + length]
        self.cursor += length
        return answer


class TestEnergyCounters(unittest.TestCase):
    # log: 0x163F = 1, i.e. counters are in 0.1 kWh
    HEAT = '41090101164004531e0200d8'       # 0x1640 Heizwaerme
    HEAT_EL = '410901011660041ea1000044'    # 0x1660 Heizenergie
    WW = '41090101165004882100001e'         # 0x1650 WWwaerme12M
    WW_EL = '410901011670046b0f00000f'      # 0x1670 WWenergie12M

    def test_counters_are_kwh(self):
        self.assertAlmostEqual(decode(self.HEAT, 'Heizwaerme').value, 13883.5)
        self.assertAlmostEqual(decode(self.HEAT_EL, 'Heizenergie').value, 4124.6)
        self.assertAlmostEqual(decode(self.WW, 'WWwaerme12M').value, 858.4)
        self.assertAlmostEqual(decode(self.WW_EL, 'WWenergie12M').value, 394.7)

    def test_counters_match_annual_performance_factor(self):
        # the controller truncates its JAZ to one decimal: log 0x1680 = 3.2, 0x1681 = 3.3, 0x1682 = 2.1
        heat, heat_el = decode(self.HEAT, 'Heizwaerme').value, decode(self.HEAT_EL, 'Heizenergie').value
        ww, ww_el = decode(self.WW, 'WWwaerme12M').value, decode(self.WW_EL, 'WWenergie12M').value
        truncate = lambda x: int(x * 10) / 10
        self.assertEqual(truncate((heat + ww) / (heat_el + ww_el)), decode('4106010116800120bf', 'Jahresarbeitszahl').value)
        self.assertEqual(truncate(heat / heat_el), decode('4106010116810121c1', 'JahresarbeitszahlHeizen').value)
        self.assertEqual(truncate(ww / ww_el), decode('4106010116820115b6', 'JahresarbeitszahlWW').value)


class TestStatusRecords(unittest.TestCase):
    def test_values_from_log(self):
        self.assertEqual(decode('41080101b40903120100dd', 'TempSauggas').value, 27.4)
        self.assertEqual(decode('41080101b40a034002000d', 'TempHeissgas').value, 57.6)
        self.assertEqual(decode('41080101b410035e00002f', 'DruckSauggas').value, 9.4)
        self.assertEqual(decode('41080101b4110362000034', 'DruckHeissgas').value, 9.8)

    def test_negative_value(self):
        # -5.0 °C suction gas; plain IS10 over 3 bytes would decode this as 6548.6
        self.assertEqual(viData.create('IS10', b'\xce\xff\x00').value, 6548.6)
        self.assertEqual(viData.create('IS10S', b'\xce\xff\x00').value, -5.0)

    def test_status_flags(self):
        # 0x01C1 capture from openv issue #480: 06 00 40 = 0.6 °C, status 0x40 = valid
        valid = viData.create('IS10S', b'\x06\x00\x40')
        self.assertTrue(valid.valid)
        self.assertEqual(valid.value, 0.6)
        # 0x46 / 0x86: sensor not available
        for status in (0x06, 0x46, 0x86):
            missing = viData.create('IS10S', bytes([0x00, 0x00, status]))
            self.assertFalse(missing.valid)
            self.assertIsNone(missing.value)

    def test_read_only(self):
        with self.assertRaises(viDataException):
            viData.create('IS10S', 21.5)


class TestPercentWithStatus(unittest.TestCase):
    # DkkProzMitStatus 0xB420-0xB424: 1 byte value + 1 byte status

    def test_value_from_log(self):
        # log: 0xB421 Sekundaerpumpe 64 00 = 100 %
        self.assertEqual(decode('41070101b42102640044', 'Sekundaerpumpe').value, 100)

    def test_status_byte_is_not_part_of_the_value(self):
        # as plain 2-byte IUNON this was 0x4064 = 16484
        self.assertEqual(viData.create('IUNON', b'\x64\x40').value, 16484)
        self.assertEqual(viData.create('IUNONS', b'\x64\x40').value, 100)

    def test_sensor_not_available(self):
        self.assertIsNone(viData.create('IUNONS', b'\x00\x06').value)

    def test_commands_use_status_type(self):
        for name in ('Primaerquelle', 'Sekundaerpumpe', 'Warmwasserpumpe', 'Verdichter', 'Expansionsventil'):
            vc = VC_CONFIG.get_command(name)
            self.assertEqual((vc.type, vc.length), ('IUNONS', 2), name)

    def test_read_only(self):
        with self.assertRaises(viDataException):
            viData.create('IUNONS', 50)


class TestDeviceInfo(unittest.TestCase):
    # 0x00F8 of the Vitocal 200-A: 20 4C 04 19 ... (device id 204C, hardware index 4, software index 0x19)
    RAW = bytes.fromhex('204c041900010203')

    def test_decode(self):
        info = viData.create('DI', self.RAW).value
        self.assertEqual(info['device_id'], '204C')
        self.assertEqual(info['data_point_list'], 'CU401B_A')
        self.assertIn('WO1C', info['description'])
        self.assertEqual((info['hardware_index'], info['software_index']), (4, 0x19))
        self.assertEqual((info['protocol_version_lda'], info['protocol_version_rda']), (0, 1))
        self.assertEqual(info['developer_version'], '0203')
        self.assertEqual(info['raw'], '204c041900010203')

    def test_unknown_device(self):
        info = viData.create('DI', bytes.fromhex('20cb1fc900000114')).value
        self.assertEqual(info['device_id'], '20CB')
        self.assertIsNone(info['data_point_list'])

    def test_needs_eight_bytes(self):
        with self.assertRaises(viDataException):
            viData.create('DI', b'\x20\x4c')

    def test_read_from_heating(self):
        # 0x00F8 is not in viCommands.json; the response is decoded with the sent command
        serial = MockViSerial(ctrlcode['acknowledge'] + response(0x01, '00f8', 8, self.RAW))
        with patch('pyvcontrol.viControl.viSerial', return_value=serial):
            info = viControl().read_device_info().value
        self.assertEqual(info['device_id'], '204C')
        self.assertTrue(bytes(serial.sink).startswith(bytes.fromhex('41 05 00 01 00 f8 08 06')))


class TestResponseAddress(unittest.TestCase):
    def test_response_for_other_address_is_rejected(self):
        # request 0x0101, answer for 0x010D: the stream is out of step, do not decode it as 0x0101
        serial = MockViSerial(ctrlcode['acknowledge'] + response(0x01, '010d', 2, b'\xc9\x01'))
        with patch('pyvcontrol.viControl.viSerial', return_value=serial):
            with self.assertRaises(Exception) as ctx:
                viControl().execute_read_command('Aussentemperatur')
        self.assertIn('does not match', str(ctx.exception))

    def test_shared_address_uses_sent_command(self):
        # 0x6000 is defined twice (WWSollTemperatur R, SolltempWarmwasser RW)
        serial = MockViSerial(ctrlcode['acknowledge'] + response(0x01, '6000', 2, b'\xc2\x01'))
        with patch('pyvcontrol.viControl.viSerial', return_value=serial):
            self.assertEqual(viControl().execute_read_command('SolltempWarmwasser').value, 45.0)


class TestOperatingMode(unittest.TestCase):
    def test_known_mode_from_log(self):
        self.assertEqual(decode('41060101b0000102bb', 'Betriebsmodus').value, 'HEATING_WW')

    def test_unknown_mode_is_reported(self):
        self.assertEqual(viData.create('BA', b'\x03').value, 'UNKNOWN_0x03')

    def test_unknown_mode_cannot_be_written(self):
        with self.assertRaises(viDataException):
            viData.create('BA', 'PARTY')

    def test_write_response_has_no_value(self):
        vc = VC_CONFIG.get_command('Betriebsmodus')
        vt = viTelegram(vc, 'write', payload=viData.create('BA', 'WW'))
        self.assertEqual(vt.response_length, 8)

    def test_operating_mode_is_read_only(self):
        # the heating is switched via relay ("externe Aufschaltung"), so 0xB000 must not be written
        serial = MockViSerial(ctrlcode['acknowledge'] + response(0x02, 'b000', 1))
        with patch('pyvcontrol.viControl.viSerial', return_value=serial):
            with self.assertRaises(viValueException):
                viControl().execute_write_command('Betriebsmodus', 'WW')
        self.assertEqual(bytes(serial.sink), b'')


class TestEnergyBalanceFunctionCall(unittest.TestCase):
    # captured by MrIcemanLE (openv issue #480): Sunday of week 40/2020, cumulative week total
    SUNDAY = bytes.fromhex('02 06 14 28 60 02 70 00 d1 02 bb 00 00 00 00 00')

    def test_request_and_decode(self):
        serial = MockViSerial(ctrlcode['acknowledge'] + response(0x07, 'b800', 16, self.SUNDAY))
        with patch('pyvcontrol.viControl.viSerial', return_value=serial):
            energy = viControl().read_energy_balance(6).value
        # request: address only, then argument count 2, mode 2, weekday 6
        self.assertEqual(bytes(serial.sink), bytes.fromhex('41 07 00 07 b8 00 02 02 06 d0') + ctrlcode['acknowledge'])
        self.assertEqual((energy['year'], energy['week'], energy['day']), (2020, 40, 6))
        self.assertAlmostEqual(energy['heating_energy'], 60.8)
        self.assertAlmostEqual(energy['heating_electrical_energy'], 11.2)
        self.assertAlmostEqual(energy['water_energy'], 72.1)
        self.assertAlmostEqual(energy['water_electrical_energy'], 18.7)
        self.assertEqual(energy['cooling_energy'], 0)
        self.assertAlmostEqual(energy['total_energy'], 60.8 + 72.1)
        self.assertAlmostEqual(energy['total_electrical_energy'], 11.2 + 18.7)

    def test_invalid_weekday(self):
        serial = MockViSerial()
        with patch('pyvcontrol.viControl.viSerial', return_value=serial):
            with self.assertRaises(viControlException):
                viControl().read_energy_balance(7)
        self.assertEqual(bytes(serial.sink), b'')

    def test_not_readable(self):
        serial = MockViSerial()
        with patch('pyvcontrol.viControl.viSerial', return_value=serial):
            with self.assertRaises(viControlException):
                viControl().execute_read_command('Energiebilanz')


def energy_record(day, week, heat, heat_el, ww, ww_el, year=26):
    """0xB800 answer; energies in kWh."""
    words = [round(v * 10) for v in (heat, heat_el, ww, ww_el)]
    return pack('<4B6H', 2, day, year, week, *words, 0, 0)


class TestWeekEnergy(unittest.TestCase):
    def read_week(self, today, record):
        serial = MockViSerial(ctrlcode['acknowledge'] + response(0x07, 'b800', 16, record))
        with patch('pyvcontrol.viControl.viSerial', return_value=serial):
            return viControl().read_current_week_energy(today), bytes(serial.sink)

    def test_current_week(self):
        # Sunday 2026-10-25 = ISO week 43; values read from the Vitocal 200-A on that day
        week, sent = self.read_week(date(2026, 10, 25), energy_record(6, 43, 131.5, 27.0, 15.5, 8.5))
        self.assertTrue(sent.startswith(bytes.fromhex('41 07 00 07 b8 00 02 02 06')))  # Sunday = 6
        self.assertEqual((week.year, week.week, week.week_start), (2026, 43, date(2026, 10, 19)))
        self.assertEqual((week.heating_heat, week.heating_electricity), (131.5, 27.0))
        self.assertEqual((week.total_heat, week.total_electricity), (147.0, 35.5))
        self.assertEqual(week.performance_factor(week.heating_heat, week.heating_electricity), 4.87)

    def test_heating_still_in_previous_week(self):
        # Monday 2026-10-26 (week 44), but the heating still answers with Monday of week 43
        week, _ = self.read_week(date(2026, 10, 26), energy_record(0, 43, 9.8, 2.1, 2.7, 1.4))
        self.assertEqual((week.week, week.week_start), (44, date(2026, 10, 26)))
        self.assertEqual((week.total_heat, week.total_electricity), (0.0, 0.0))

    def test_no_performance_factor_without_electricity(self):
        week, _ = self.read_week(date(2026, 10, 26), energy_record(0, 44, 0, 0, 0, 0))
        self.assertIsNone(week.performance_factor(week.total_heat, week.total_electricity))


class TestElectricHeater(unittest.TestCase):
    def test_relay_commands(self):
        for name, telegram in (('EHeizung_Stufe1', '048801'), ('EHeizung_Stufe2', '048901')):
            self.assertEqual(VC_CONFIG.get_command(name).hex(), telegram)

    def test_runtime_in_hours(self):
        self.assertEqual(VC_CONFIG.get_command('Laufzeit_EHeizung_Stufe1').hex(), '058804')
        self.assertEqual(VC_CONFIG.get_command('Laufzeit_Verdichter').hex(), '058004')
        # 3,600,000 s = 1000 h; 5,000 s = 1.39 h
        self.assertEqual(viData.create('IU3600', (3600000).to_bytes(4, 'little')).value, 1000.0)
        self.assertEqual(viData.create('IU3600', (5000).to_bytes(4, 'little')).value, 1.39)


class TestPower(unittest.TestCase):
    def test_compressor_power_reads_four_bytes(self):
        # the Vitocal 200-A answers a 2-byte read of 0x16A4 with an error telegram
        self.assertEqual(VC_CONFIG.get_command('Verdichter_Leistung').hex(), '16a404')


class TestRejectedCommand(unittest.TestCase):
    def test_error_names_the_command(self):
        rejected = bytes.fromhex('41 05 03 01 16 a4 04')
        rejected += viTelegram._checksum_byte(rejected)
        serial = MockViSerial(ctrlcode['acknowledge'] + rejected)
        with patch('pyvcontrol.viControl.viSerial', return_value=serial):
            with self.assertRaises(viControlException) as ctx:
                viControl().execute_read_command('Verdichter_Leistung')
        self.assertIn('Verdichter_Leistung (16A4, 4 bytes)', str(ctx.exception))
        # the error telegram is acknowledged so the next request starts clean
        self.assertTrue(bytes(serial.sink).endswith(ctrlcode['acknowledge']))


if __name__ == '__main__':
    unittest.main()
