'''REST API using python flask for pyViControl'''

from contextlib import contextmanager
from flask import Flask, jsonify, request
from pyvcontrol.viControl import viControl, viControlBusy, viValueException, viCommandRejected, ENERGY_BALANCE_COMMAND
from pyvcontrol.viData import viDataException
from pyvcontrol.viConfig import VC_CONFIG

app = Flask(__name__)
basepath = VC_CONFIG.get_api_basepath()

# seconds a client should wait before repeating a request that found the interface busy
BUSY_RETRY_AFTER = 5

error_cmd_not_found = {
    'message': 'Command not found!',
    'status': 'error',
    'http_code': 404
}


@contextmanager
def heating():
    """Opens the Optolink connection for one request and always releases it again.

    Raises viControlBusy if another request holds the interface longer than serial_lock_timeout.
    """
    vo = viControl()
    try:
        vo.initialize_communication()
        yield vo
    finally:
        vo.close()


def _unavailable(ex, message='No connection to viessmann device'):
    """503 response. A busy interface gets status 'busy' and a Retry-After header."""
    if isinstance(ex, viControlBusy):
        return jsonify({'message': str(ex), 'status': 'busy'}), 503, {'Retry-After': str(BUSY_RETRY_AFTER)}
    return jsonify({'message': message, 'status': 'error', 'exception': str(ex)}), 503


def read_entry(command, vd) -> dict:
    """Entry of /commands/all and /command/<command>. raw and value are None for invalid values."""
    raw = vd.value
    return {
        'command': command,
        'raw': raw,
        'unit': vd.unit,
        'value': None if raw is None else f'{raw}{vd.unit}',
    }


def week_energy_entries(week) -> dict:
    """Weekly energy as entries shaped like /commands/all, with hints for Home Assistant.

    kWh values: device_class energy, state_class total_increasing (they drop to 0 on Monday,
    which Home Assistant treats as a new cycle). Performance factors: state_class measurement.
    """
    entries = {}

    def add(name, raw, unit, measurement, state_class):
        entries[name] = {
            'command': name,
            'raw': raw,
            'unit': unit,
            'value': None if raw is None else f'{raw}{unit}',
            'measurement': measurement,
            'state_class': state_class,
            'week': week.week,
            'week_start': week.week_start.isoformat(),
        }

    pf = week.performance_factor
    for label, heat, electricity in (
            ('Heizen', week.heating_heat, week.heating_electricity),
            ('WW', week.water_heat, week.water_electricity),
            ('Gesamt', week.total_heat, week.total_electricity)):
        add(f'EnergieWoche_{label}_Waerme', heat, 'kWh', 'energy', 'total_increasing')
        add(f'EnergieWoche_{label}_Strom', electricity, 'kWh', 'energy', 'total_increasing')
        add(f'ArbeitszahlWoche_{label}', pf(heat, electricity), '', 'performance_factor', 'measurement')
    return entries


@app.route(f'{basepath}status', methods=['GET'])
def get_status():
    try:
        with heating():
            pass
    except Exception as ex:
        return _unavailable(ex)
    return jsonify({'message': 'Connectiviy test successful', 'status': 'success'}), 200


@app.route(f'{basepath}info', methods=['GET'])
def get_info():
    """Device identification (0x00F8) and API settings, e.g. for the Home Assistant integration.

    device_id 204C with data_point_list CU401B_A is a Vitocal xxx-A with Vitotronic 200 WO1C.
    """
    try:
        with heating() as vo:
            device = vo.read_device_info().value
    except Exception as ex:
        return _unavailable(ex)
    return jsonify({
        'device': device,
        'api': {
            'write_enabled': VC_CONFIG.get_api_write_enabled(),
        },
    }), 200


@app.route(f'{basepath}commands/all', methods=['GET'])
def get_all_commands():
    try:
        with heating() as vo:
            reponse_json = {}
            for cmd, vc in VC_CONFIG.get_commands().items():
                # function calls need arguments and cannot be read, see /energy
                if vc.access_mode == 'X':
                    continue
                try:
                    vd = vo.execute_read_command(cmd)
                except (viCommandRejected, viDataException) as ex:
                    # the heating refused or sent an undecodable value for this command only;
                    # report it and go on with the others
                    reponse_json[cmd] = {'command': cmd, 'error': str(ex)}
                    continue
                reponse_json[cmd] = read_entry(cmd, vd)
            if ENERGY_BALANCE_COMMAND in VC_CONFIG.get_commands():
                try:
                    reponse_json.update(week_energy_entries(vo.read_current_week_energy()))
                except (viCommandRejected, viDataException) as ex:
                    reponse_json['EnergieWoche'] = {'command': 'EnergieWoche', 'error': str(ex)}
    except Exception as ex:
        return _unavailable(ex)
    return jsonify(reponse_json), 200


@app.route(f'{basepath}commands', methods=['GET'])
def get_command_list():
    return jsonify(VC_CONFIG.get_command_set()), 200


@app.route(f'{basepath}command/<command>', methods=['GET'])
def get_command(command):
    if not command in VC_CONFIG.get_commands().keys():
        return jsonify(error_cmd_not_found), 404
    try:
        with heating() as vo:
            vd = vo.execute_read_command(command_name=command)
    except Exception as ex:
        return _unavailable(ex)
    return jsonify(read_entry(command, vd)), 200


def _error(message, http_code):
    return jsonify({'message': message, 'status': 'error'}), http_code


@app.route(f'{basepath}command/<command>', methods=['PUT'])
def put_command(command):
    """Writes a value: PUT /command/SolltempWarmwasser with body {"value": 45.0}.

    The value is checked against viCommands.json (access_mode RW, min_value/max_value,
    options of the data type) before anything is sent to the heating. Then the current
    value is read; the write telegram is only sent if it differs, and the result is read back.
    Response: changed = false if the heating already had the value.
    503 with status 'busy': another request used the interface, nothing was written.
    """
    if not VC_CONFIG.get_api_write_enabled():
        return _error('Writing is disabled (api_write_enabled in viConfig.json)', 403)
    if command not in VC_CONFIG.get_commands().keys():
        return jsonify(error_cmd_not_found), 404
    vc = VC_CONFIG.get_command(command)
    if vc.access_mode != 'RW':
        return _error(f'{command} is read-only', 403)
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or 'value' not in body:
        return _error('Send a JSON body like {"value": 45.0}', 400)
    value = body['value']
    try:
        # check before opening the serial connection
        viControl.validate_write(vc, value)
    except viValueException as ex:
        return _error(str(ex), 400)
    try:
        with heating() as vo:
            result = vo.write_if_changed(command, value)
    except Exception as ex:
        return _unavailable(ex, 'Writing to viessmann device failed')
    response = {
        'command': command,
        'value': result.current.value,
        'previous': result.previous.value,
        'changed': result.changed,
        'unit': vc.unit,
        'status': 'success',
    }
    if not result.verified:
        # the heating confirmed the write telegram, but reading back gives a different value
        response.update(status='error', requested=result.requested.value,
                        message='Value read back after writing differs from the requested value')
        return jsonify(response), 502
    return jsonify(response), 200


@app.route(f'{basepath}energy/week', methods=['GET'])
def get_energy_week():
    """Energy of the current week so far, formatted like /commands/all (see week_energy_entries)."""
    try:
        with heating() as vo:
            week = vo.read_current_week_energy()
    except Exception as ex:
        return _unavailable(ex)
    return jsonify(week_energy_entries(week)), 200


@app.route(f'{basepath}energy', methods=['GET'])
@app.route(f'{basepath}energy/<int:weekday>', methods=['GET'])
def get_energy(weekday=None):
    """Weekly energy balance (function call 0xB800), cumulative from Monday.

    /energy      -> current week up to today
    /energy/<d>  -> up to weekday d (0 = Monday ... 6 = Sunday = week total)
    """
    if weekday is not None and not 0 <= weekday <= 6:
        return jsonify({'message': 'weekday must be 0 (Monday) to 6 (Sunday)', 'status': 'error'}), 400
    try:
        with heating() as vo:
            vd = vo.read_energy_balance(weekday)
    except Exception as ex:
        return _unavailable(ex)
    return jsonify(vd.value), 200


if __name__ == "__main__":
    #app.run(debug=True)
    app.run(host=VC_CONFIG.get_api_host(), port=VC_CONFIG.get_api_port())
