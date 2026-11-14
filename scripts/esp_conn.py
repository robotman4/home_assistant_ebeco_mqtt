"""Connect to the card via the ROM bootloader. CP2102 DTR -> pad 8 (EN), IO0 jumper in:
a DTR pulse is a clean reset into download mode. Plain esptool would assert DTR on open (macOS)
and hold the chip in reset, so the port is opened here with DTR released."""
import os, sys, time
import serial
from esptool.cmds import detect_chip, attach_flash

PORT = os.environ.get("PORT", "/dev/cu.usbserial-0001")  # export PORT=/dev/cu.usbserial-XXXX


def connect(tries=20):
    for attempt in range(1, tries + 1):
        s = serial.Serial()
        s.port, s.baudrate, s.dtr, s.rts = PORT, 115200, False, False
        s.open()
        s.dtr = True; time.sleep(0.1); s.dtr = False; time.sleep(0.5); s.reset_input_buffer()
        try:
            esp = detect_chip(s, 115200, "no-reset", connect_attempts=2)
            attach_flash(esp)
            esp.flash_set_parameters(0x400000)  # ROM defaults to 2MB and refuses access above 0x200000
            print(f"connected (attempt {attempt})", flush=True)
            return esp
        except Exception:
            s.close(); time.sleep(0.5)
    sys.exit("GAVE UP connecting")
