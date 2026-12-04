"""Open DMX transport and runtime output-gate checks; no live fixtures required."""
import sys, pathlib, unittest, time
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from dmx.open_dmx import OpenDmx, find_adapter
from dmx.runtime import Runtime
from dmx.config import default_config

class OpenDmxTests(unittest.TestCase):
    def test_identity(self):
        devices=[SimpleNamespace(vid=0x16c0,pid=0x483,serial_number='teensy',device='COM10'),
                 SimpleNamespace(vid=0x403,pid=0x6001,serial_number='AL9IL41CA',device='COM11')]
        with patch('dmx.open_dmx.list_ports.comports',return_value=devices):
            self.assertEqual(find_adapter('AL9IL41C'),'COM11')
            with self.assertRaises(OSError): find_adapter('different')
            with self.assertRaises(ValueError): find_adapter(None)
            devices.append(devices[-1])
            with self.assertRaises(OSError): find_adapter('AL9IL41C')

    def test_wire_format(self):
        with patch('dmx.open_dmx.find_adapter',return_value='test'), patch('dmx.open_dmx.serial.Serial') as factory, patch('dmx.open_dmx.time.sleep'):
            port=factory.return_value
            port.write.return_value=513
            adapter=OpenDmx('test')
            self.assertEqual(factory.call_args.kwargs['baudrate'],250000)
            self.assertEqual(factory.call_args.kwargs['stopbits'],2)
            frame=bytes(range(256))*2
            adapter.send(frame)
            port.write.assert_called_once_with(b'\x00'+frame)
            port.flush.assert_called_once()
            with self.assertRaises(ValueError): adapter.send(b'')
            port.write.return_value = 101
            adapter.send(frame[:100])
            port.write.assert_called_with(b'\x00' + frame[:100])
            port.write.return_value=3
            with self.assertRaises(OSError): adapter.send(frame)
            adapter.close()
            port.close.assert_called_once()

    def test_pars_start_and_reconnect_without_sending_unverified_scanner_slots(self):
        cfg = default_config()
        scanner = cfg["fixtures"][4]
        scanner["enabled"] = True
        cfg["fixtures"][0]["verified"] = False  # Old saved patch.
        with patch("dmx.open_dmx.OpenDmx") as factory:
            adapter = factory.return_value
            runtime = Runtime(cfg, "open-dmx", "test", settings={"follow": False})

            def wait_for(predicate):
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    runtime.beat()
                    if predicate():
                        return
                    time.sleep(.01)
                self.fail("Expected DMX output state did not arrive")

            def has_par_output():
                return any(call.args[0][0] > 0 for call in adapter.send.call_args_list)

            try:
                wait_for(has_par_output)
                self.assertTrue(runtime.snapshot()["enabled"])
                self.assertNotIn("verified", runtime.engine.config["fixtures"][0])
                self.assertEqual(runtime.snapshot()["positions"], {})
                self.assertTrue(all(len(call.args[0]) == 100 for call in adapter.send.call_args_list))

                adapter.send.side_effect = OSError("unplugged")
                wait_for(lambda: not runtime.snapshot()["enabled"])
                adapter.send.reset_mock(side_effect=True)
                wait_for(has_par_output)
                self.assertGreaterEqual(factory.call_count, 2)
            finally:
                runtime.close()

        scanner["verified"] = True
        with patch("dmx.open_dmx.OpenDmx") as factory:
            runtime = Runtime(cfg, "open-dmx", "test", settings={"follow": False})
            try:
                deadline = time.monotonic() + 1
                while not factory.return_value.send.called and time.monotonic() < deadline:
                    time.sleep(.01)
                frame = factory.return_value.send.call_args.args[0]
                self.assertEqual(len(frame), 109)
                self.assertGreater(frame[101], 0)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
