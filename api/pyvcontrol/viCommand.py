from typing import Optional

class viCommand(bytearray):
    """Representation of a command. Object value is a bytearray of address and length."""

    def __init__(
            self,
            name:str,
            data_type:str,
            address:str,
            length:int,
            unit: Optional[str] = "",
            access_mode: Optional[str] = "R",
            measurement: Optional[str] = "",
            min_value: Optional[float] = None,
            max_value: Optional[float] = None
    ):
        """initialize object using the attributes of the chosen command."""

        try:
            self._name = name
        except:
            raise
        
        self._address = address
        self._value_bytes = length
        self._type = data_type
        self._unit = unit
        self._access_mode = access_mode
        self._measurement = measurement
        self._min_value = min_value
        self._max_value = max_value
        self.command_name = name

        # create bytearray representation
        b = bytes.fromhex(self._address) + self._value_bytes.to_bytes(1, 'big')
        super().__init__(b)

    @property
    def name(self) -> str:
        return self._name

    @property
    def type(self) -> str:
        return self._type
    
    @property
    def unit(self) -> str:
        return self._unit
    
    @property
    def access_mode(self) -> str:
        return self._access_mode
    
    @property
    def measurement(self) -> str:
        return self._measurement
    
    @property
    def address(self):
        return self._address

    @property
    def length(self) -> int:
        """Number of value bytes."""
        return self._value_bytes

    @property
    def min_value(self) -> Optional[float]:
        """Lowest value that may be written, None if not configured."""
        return self._min_value

    @property
    def max_value(self) -> Optional[float]:
        """Highest value that may be written, None if not configured."""
        return self._max_value
        
    def __repr__(self) -> str:
        return self._name

    def calc_response_length(self, mode='r') -> int:
        """Returns the number of bytes in the response."""
        # request_response:
        # 2 'address'
        # 1 'Anzahl der Bytes des Wertes'
        # x 'Wert'
        # mode is the telegram mode: 'read', 'write' or 'call' ('r'/'rw' kept for compatibility)
        if mode.lower() in ('write', 'rw'):
            # in write mode the written values are not returned
            return 3
        else:
            # read and function call return address, byte count and value
            return 3 + self._value_bytes
        
