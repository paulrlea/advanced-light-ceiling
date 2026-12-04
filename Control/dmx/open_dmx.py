"""Open DMX output using the FTDI kernel serial driver (250 kbaud, 8N2).

Explicit serial identity prevents selecting the Teensy or an unrelated FTDI device.
No probe bytes are sent during discovery. The runtime owns refresh and output gating.
"""
import os
import time
import serial
from serial.tools import list_ports


def find_adapter(identity):
    if not identity:
        raise ValueError('Set --dmx-serial to the adapter USB serial number')
    # Windows appends the single-port interface suffix A; Linux reports the USB serial.
    matches = [p for p in list_ports.comports()
               if (p.vid, p.pid) == (0x0403, 0x6001)
               and p.serial_number in (identity, identity + 'A')]
    if len(matches) != 1:
        raise OSError('Expected one Open DMX adapter ' + identity + '; found ' + str(len(matches)))
    return matches[0].device


class OpenDmx:
    def __init__(self, identity):
        self.port = find_adapter(identity)
        self.serial = serial.Serial(port=None, baudrate=250000, bytesize=8,
                                    parity=serial.PARITY_NONE, stopbits=serial.STOPBITS_TWO,
                                    timeout=0, write_timeout=0.5,
                                    exclusive=True if os.name == 'posix' else None)
        self.serial.port = self.port
        self.serial.rts = False
        self.serial.dtr = False
        self.serial.open()

    def send(self, frame):
        if not 1 <= len(frame) <= 512:
            raise ValueError('Open DMX requires 1 to 512 channel values')
        # Explicit break/mark rather than send_break(), whose duration is platform-dependent.
        self.serial.break_condition = True
        try:
            time.sleep(0.001)
        finally:
            self.serial.break_condition = False
        time.sleep(0.001)
        packet = b'\x00' + bytes(frame)
        if self.serial.write(packet) != len(packet):
            raise OSError('Incomplete DMX frame')
        self.serial.flush()

    def close(self):
        self.serial.close()
