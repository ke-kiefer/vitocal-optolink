# ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ##
# Copyright 2021 Jochen Schmähling
# ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ##
#  Python Module for communication with viControl heatings using the serial Optolink interface
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program. If not, see <http://www.gnu.org/licenses/>.
# ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ## ##


from .viTelegram import viTelegram
from .viCommand import viCommand
from .viData import viData, viDataException
from .viConfig import VC_CONFIG
import logging
import serial
from dataclasses import dataclass
from datetime import date, timedelta
from threading import Lock
from typing import Optional
from deprecated import deprecated

control_set = {
    'Baudrate': 4800,
    'Bytesize': 8,  # 'EIGHTBITS'
    'Parity': 'E',  # 'PARITY_EVEN',
    'Stopbits': 2,  # 'STOPBITS_TWO',
}

ctrlcode = {
    'reset_cmd': b'\x04',
    'sync_cmd': b'\x16\x00\x00',
    'acknowledge': b'\x06',
    'not_init': b'\x05',
    'error': b'\x15',
}

# Function call 0xB800, mode 2 = weekly energy balance (see viDataEnergy)
ENERGY_BALANCE_COMMAND = 'Energiebilanz'
ENERGY_BALANCE_MODE_WEEK = 2

# Data types written as numbers. Writing them requires min_value and max_value in viCommands.json.
NUMERIC_TYPES = {'IS10', 'IU10', 'IUNON', 'IU3600'}


class viControlException(Exception):
    def __init__(self, msg):
        super().__init__(msg)


class viValueException(viControlException):
    """A value was rejected before anything was sent to the heating."""


class viCommandRejected(viControlException):
    """The heating answered with an error telegram, e.g. unknown address or wrong length.

    The connection itself is fine; other commands can still be sent.
    """


class viControlBusy(viControlException):
    """The Optolink interface is used by another request (serial lock not free in time).

    Nothing was sent to the heating; the request can be repeated later.
    """


# Device identification, 8 bytes at 0x00F8 (see viDataDI). Not in viCommands.json on purpose:
# it is not a measurement and must not show up in /commands/all.
DEVICE_INFO_COMMAND = viCommand('Geraetekennung', 'DI', '00F8', 8)


@dataclass
class WriteResult:
    """Outcome of viControl.write_if_changed()."""
    previous: viData   # value read before writing
    requested: viData  # encoded value that was asked for
    current: viData    # value read after writing (= previous if nothing was written)
    changed: bool      # True if a write telegram was sent

    @property
    def verified(self) -> bool:
        """True if the heating now holds the requested value."""
        return bytes(self.current) == bytes(self.requested)


@dataclass
class WeekEnergy:
    """Energy of the current calendar week so far (Monday 00:00 until now), in kWh.

    The values only rise during the week and drop to 0 on Monday, which is what
    Home Assistant expects from an energy sensor with state_class total_increasing.
    """
    year: int
    week: int
    week_start: date  # Monday of the week
    heating_heat: float
    heating_electricity: float
    water_heat: float
    water_electricity: float
    cooling_heat: float
    cooling_electricity: float

    @property
    def total_heat(self) -> float:
        return round(self.heating_heat + self.water_heat + self.cooling_heat, 1)

    @property
    def total_electricity(self) -> float:
        return round(self.heating_electricity + self.water_electricity + self.cooling_electricity, 1)

    @staticmethod
    def performance_factor(heat: float, electricity: float) -> Optional[float]:
        """Heat per kWh of electricity, None while no electricity was used."""
        return round(heat / electricity, 2) if electricity > 0 else None


class viControl:
    # class to connect to viControl heating directly via Optolink
    def __init__(self):
        """Opens the serial port. Raises viControlBusy if another request holds it."""
        self.is_initialized = False
        self.vs = viSerial(control_set, VC_CONFIG.get_device())
        self.vs.connect()

    def close(self):
        """Releases serial port and lock. Safe to call more than once."""
        vs = getattr(self, 'vs', None)
        if vs is not None:
            vs.disconnect()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def __del__(self):
        # fallback if close() was not called
        self.close()

    def execute_read_command(self, command_name) -> viData:
        """ sends a read command and gets the response."""
        vc = VC_CONFIG.get_command(command_name)
        return self.execute_command(vc, 'read')

    def execute_write_command(self, command_name, value) -> viData:
        """Validates the value, sends a write command and gets the response.

        Raises viValueException without sending anything if the value is not allowed.
        """
        vc = VC_CONFIG.get_command(command_name)
        vd = self.validate_write(vc, value)
        logging.info(f'Write {vc.name} ({vc.address}) = {value}')
        return self.execute_command(vc, 'write', payload=vd)

    def write_if_changed(self, command_name, value) -> WriteResult:
        """Reads the current value and writes only if the new value differs.

        Values are compared as encoded bytes, so 21.04 and 21.0 count as equal
        (the heating stores one decimal). After a write the value is read back;
        check WriteResult.verified.
        Raises viValueException without contacting the heating if the value is not allowed.
        """
        vc = VC_CONFIG.get_command(command_name)
        requested = self.validate_write(vc, value)
        previous = self.execute_command(vc, 'read')
        if bytes(previous) == bytes(requested):
            logging.info(f'Write {vc.name} ({vc.address}) skipped, already {previous.value}')
            return WriteResult(previous, requested, previous, changed=False)
        logging.info(f'Write {vc.name} ({vc.address}) = {value} (was {previous.value})')
        self.execute_command(vc, 'write', payload=requested)
        current = self.execute_command(vc, 'read')
        return WriteResult(previous, requested, current, changed=True)

    @staticmethod
    def validate_write(vc, value) -> viData:
        """Checks a value against the command definition and returns the encoded data."""
        if vc.access_mode != 'RW':
            raise viValueException(f'{vc.name} is read-only')
        if vc.type in NUMERIC_TYPES:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise viValueException(f'{vc.name} needs a number, got {value!r}')
            if vc.min_value is None or vc.max_value is None:
                raise viValueException(
                    f'{vc.name} has no min_value/max_value in viCommands.json, writing is blocked')
            if not vc.min_value <= value <= vc.max_value:
                raise viValueException(
                    f'{vc.name} must be between {vc.min_value} and {vc.max_value}, got {value}')
        try:
            if vc.type in NUMERIC_TYPES:
                # encode with the command's byte length; too large values raise OverflowError
                vd = viData.create(vc.type, value, vc.length, unit=vc.unit)
            else:
                vd = viData.create(vc.type, value, unit=vc.unit)
        except (viDataException, OverflowError, ValueError, TypeError) as ex:
            raise viValueException(f'{vc.name}: {ex}') from ex
        if len(vd) != vc.length:
            raise viValueException(
                f'{vc.name}: encoded value has {len(vd)} bytes, command expects {vc.length}')
        return vd

    def execute_function_call(self, command_name, *function_args) -> viData:
        """ sends a function call command and gets response."""
        payload = bytearray((len(function_args), *function_args))
        vc = VC_CONFIG.get_command(command_name)
        return self.execute_command(vc, 'call', payload=payload)

    def read_device_info(self) -> viData:
        """Reads the device identification at 0x00F8, see viDataDI.value."""
        return self.execute_command(DEVICE_INFO_COMMAND, 'read')

    def read_energy_balance(self, weekday: Optional[int] = None) -> viData:
        """Reads the weekly energy balance of a WO1C via function call 0xB800.

        Returns energy in kWh, cumulative from Monday up to and including `weekday`
        (0 = Monday ... 6 = Sunday) of the latest week that has reached that day.
        Without weekday, today's weekday of this computer's clock is used, which gives
        the current week so far. The result's week/year tell which week it belongs to.
        """
        if weekday is None:
            weekday = date.today().weekday()
        if not 0 <= weekday <= 6:
            raise viControlException(f'weekday must be 0 (Monday) to 6 (Sunday), got {weekday}')
        return self.execute_function_call(ENERGY_BALANCE_COMMAND, ENERGY_BALANCE_MODE_WEEK, weekday)

    def read_current_week_energy(self, today: Optional[date] = None) -> WeekEnergy:
        """Energy of the current calendar week so far, based on this computer's date.

        If the heating answers with another week (its clock has not reached the new week yet,
        e.g. shortly after midnight on Monday), the current week has no data yet and all
        values are 0. Only the week number is compared, so a different year count at the
        turn of the year does not matter.
        """
        today = today or date.today()
        iso = today.isocalendar()
        week_start = today - timedelta(days=today.weekday())
        vd = self.read_energy_balance(today.weekday())
        if vd.week != iso[1]:
            logging.debug(f'Energy balance belongs to week {vd.week}, current week {iso[1]} has no data yet')
            return WeekEnergy(iso[0], iso[1], week_start, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        return WeekEnergy(iso[0], iso[1], week_start,
                          vd.heating_energy, vd.heating_electrical_energy,
                          vd.water_energy, vd.water_electrical_energy,
                          vd.cooling_energy, vd.cooling_electrical_energy)

    def execute_command(self, vc, access_mode, payload=bytes(0)) -> viData:

        # prepare command
        allowed_access_mode = {'R': ['read'], 'RW': ['read', 'write'], 'X': ['call']}
        if access_mode not in allowed_access_mode[vc.access_mode]:
            raise viControlException(
                f'command {vc.command_name} allows only {allowed_access_mode[vc.access_mode]} access')

        # send Telegram
        vt = viTelegram(vc, access_mode, payload=payload)
        logging.debug(f'Send telegram {vt.hex()}')
        self.vs.send(vt)

        # Check if sending was successful
        ack = self.vs.read(1)
        logging.debug(f'Received  {ack.hex()}')
        if ack != ctrlcode['acknowledge']:
            raise viControlException(f'Expected acknowledge byte, received {ack}')

        # Receive response and evaluate data
        vr = self.vs.read(vt.response_length)  # receive response
        vt = viTelegram.from_bytes(vr, vc)
        logging.debug(f'Requested {vt.response_length} bytes. Received telegram {vr.hex()}')
        # acknowledge every complete telegram, also error responses, so the next request starts clean
        self.vs.send(ctrlcode['acknowledge'])
        if vt.tType == viTelegram.tTypes['error']:
            raise viCommandRejected(
                f'{access_mode} {vc.name} ({vc.address}, {vc.length} bytes) returned an error')

        if access_mode == 'write':
            # the controller only confirms address and byte count, return what was written
            return payload

        # return viData object from payload, decoded with the command that was sent
        # (several commands may share an address, e.g. 6000)
        return viData.create(vc.type, vt.payload, unit=vc.unit)

    @deprecated(version='1.3', reason="replaced by initialize_communication.")
    def initComm(self):
        self.initialize_communication()

    def initialize_communication(self):
        logging.debug('Init Communication to viControl....')
        self.is_initialized = False

        # loop cases
        # 1 - ii=0: read timeout -> send reset / ii=1: not_init, send sync / ii=2:  Initialization successful
        # 1 - ii=0: error -> send reset / ii=1: not_init, send sync / ii=2:  Initialization successful
        # 2 - ... ii=10: exit loop, give up

        for ii in range(0, 10):
            # loop until interface is initialized
            read_byte = self.vs.read(1)
            if read_byte == ctrlcode['acknowledge']:
                # Schnittstelle hat auf den Initialisierungsstring mit OK geantwortet. Die Abfrage von Werten kann beginnen.
                logging.debug(f'Step {ii}: Initialization successful')
                self.is_initialized = True
                break
            elif read_byte == ctrlcode['not_init']:
                # Schnittstelle ist zurückgesetzt und wartet auf Daten; Antwort b'\x05' = Warten auf Initialisierungsstring
                logging.debug(f'Step {ii}: Viessmann ready, not initialized, send sync')
                self.vs.send(ctrlcode['sync_cmd'])
            elif read_byte == ctrlcode['error']:
                # in case of error try to reset
                logging.error(f'The interface has reported an error (\x15), loop increment {ii}')
                logging.debug(f'Step {ii}: Send reset')
                self.vs.send(ctrlcode['reset_cmd'])
            else:
                # send reset
                logging.debug(f'Received [{read_byte}]. Step {ii}: Send reset')
                self.vs.send(ctrlcode['reset_cmd'])

        if not self.is_initialized:
            # initialisation not successful
            raise viControlException('Could not initialize communication')

        logging.debug('Communication initialized')
        return True


class viSerial():
    # low-level communication interface
    # FIXME: control sets nicht übernommen
    _viessmann_lock = Lock()

    # viControl socket: implement raw communication
    def __init__(self, control_set, port, lock_timeout=None):
        self._connected = False
        self._control_set = control_set
        self._serial_port = port
        self._serial = serial.Serial()
        # seconds to wait for another request to release the interface
        self._lock_timeout = VC_CONFIG.get_serial_lock_timeout() if lock_timeout is None else lock_timeout

    def connect(self):
        """Acquires the lock and opens the serial port.

        Raises viControlBusy if the lock is not free within the lock timeout and
        viControlException if the port cannot be opened. In both cases the lock is not held.
        """
        if self._connected:
            logging.debug('Connect: Already connected')
            return
        if not self._viessmann_lock.acquire(timeout=self._lock_timeout):
            logging.warning(f'Optolink busy: lock not free after {self._lock_timeout}s')
            raise viControlBusy(f'Optolink interface busy, lock not free after {self._lock_timeout}s')
        try:
            logging.debug('Connecting ...')
            self._serial.baudrate = self._control_set['Baudrate']
            self._serial.parity = self._control_set['Parity']
            self._serial.bytesize = self._control_set['Bytesize']
            self._serial.stopbits = self._control_set['Stopbits']
            self._serial.port = self._serial_port
            self._serial.timeout = 0.25  # read method will try 10 times -> 2.5s max waiting time
            self._serial.open()
        except Exception as e:
            self._viessmann_lock.release()
            logging.error('Could not connect to {}; Error: {}'.format(self._serial_port, e))
            raise viControlException(f'Could not open {self._serial_port}: {e}') from e
        self._connected = True
        logging.debug('Connected to {}'.format(self._serial_port))

    def disconnect(self):
        """Closes the serial port and releases the lock. Does nothing if not connected."""
        if not self._connected:
            return
        self._connected = False
        try:
            self._serial.close()
        finally:
            self._viessmann_lock.release()
        logging.debug('Disconnected from viControl')

    def send(self, packet):
        # if connected send the packet
        if self._connected:
            self._serial.write(packet)
            return True
        else:
            return False

    def read(self, length):
        # read bytes from serial connection
        total_read_bytes = bytearray(0)
        failed_count = 0
        # FIXME: read length bytes and try ten times if nothing received
        while failed_count < 10:
            # try to get one or more bytes
            read_byte = self._serial.read()
            total_read_bytes += read_byte
            if len(total_read_bytes) >= length:
                # exit loop if all bytes are received
                break
            if len(read_byte) == 0:
                # if nothing received, wait and retry
                failed_count += 1
                logging.debug(f'Serial read: retry ({failed_count})')
        logging.debug(f'Received {len(total_read_bytes)}/{length} bytes')
        return bytes(total_read_bytes)
