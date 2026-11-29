'''Configuration class for viControl'''
from .viCommand import viCommand
import logging, json, os

_LOGGER = logging.getLogger(__name__)

class viCommandException(Exception):
    pass

class viConfig:
    def __init__(self) -> None:
        _config_dir = os.path.join(os.path.dirname(__file__), '../config')
        _cmds_path = os.path.join(_config_dir, 'viCommands.json')
        _config_path = os.path.join(_config_dir, 'viConfig.json')
        if not os.path.exists(_config_path):
            # viConfig.json is local to the server and not in the repository
            _LOGGER.warning('config/viConfig.json missing, using viConfig.example.json')
            _config_path = os.path.join(_config_dir, 'viConfig.example.json')

        self._cmds_json = json.load(open(_cmds_path, 'r'))
        self._commands = {c["name"]: viCommand(**{k: v for k, v in c.items() if k != "active"}) for c in self._cmds_json if c.get("active")}
        self._config = json.load(open(_config_path, 'r'))

    def get_command_set(self):
        return self._cmds_json

    def get_commands(self) -> dict:
        return self._commands
    
    def get_command(self, command_name) -> viCommand:
        return self._commands[command_name]
    
    def get_command_from_bytes(self, b: bytearray) -> viCommand:
        """Create command from address b given as byte, only the first two bytes of b are evaluated."""
        try:
            _LOGGER.debug(f'Convert {b.hex()} to command')
            command_name = next(key for key, value in self.get_commands().items() if value.address.lower() == b[0:2].hex())
        except:
            raise viCommandException(f'No Command matching {b[0:2].hex()}')
        return self.get_commands()[command_name]
    
    def get_config(self):
        return self._config
    
    def get_device(self) -> str:
        return self._config['optolink_device']
    
    def get_api_port(self) -> str:
        return self._config['api_port']
    
    def get_api_basepath(self) -> str:
        return self._config['api_basepath']
    
    def get_api_host(self) -> str:
        return self._config['api_host']

    def get_api_write_enabled(self) -> bool:
        """True if the REST API may write to the heating (viConfig.json: api_write_enabled)."""
        return self._config.get('api_write_enabled', False) is True

    def get_serial_lock_timeout(self) -> float:
        """Seconds a request waits for another one to release the Optolink interface
        (viConfig.json: serial_lock_timeout, default 30). /commands/all can take several seconds."""
        return float(self._config.get('serial_lock_timeout', 30))
        
VC_CONFIG = viConfig()