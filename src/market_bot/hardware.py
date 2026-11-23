"""Hardware backend. Only the animation worker uses the bus after open()."""

import logging
import time

from .motion import render_eye

LOG = logging.getLogger(__name__)


class PiHardware:
    def __init__(self, config):
        self.config = config
        self.i2c = self.pca = None
        self.displays = []
        self.last_counts = {}
        self._pending = None
        self._active = None
        self._last_frame = None

    def open(self):
        import adafruit_ssd1306
        import board
        from adafruit_pca9685 import PCA9685

        try:
            self.i2c = board.I2C()
            deadline = time.monotonic() + 2
            while not self.i2c.try_lock():
                if time.monotonic() >= deadline:
                    raise RuntimeError("I2C busy; stop other robot scripts")
                time.sleep(0.01)
            try:
                addresses = self.i2c.scan()
            finally:
                self.i2c.unlock()
            if self.config.pca_address not in addresses:
                raise RuntimeError("PCA9685 not detected at configured address")
            found = [a for a in self.config.oled_addresses if a in addresses]
            if not found:
                raise RuntimeError("No OLED found at configured addresses")
            self.displays = [
                (address, adafruit_ssd1306.SSD1306_I2C(128, 32, self.i2c, addr=address))
                for address in found
            ]
            self.pca = PCA9685(self.i2c, address=self.config.pca_address)
            self.pca.frequency = 50
            self.tick_us = 1_000_000 / (4096 * self.pca.frequency)
            LOG.info(
                "PCA9685 ready; OLED addresses %s; shared-address eyes mirror each other", found
            )
        except BaseException:
            self.close()
            raise

    def servos(self, pose):
        for name, angle in pose.items():
            spec = self.config.servos[name]
            count = round(spec.pulse_us(angle) / self.tick_us)
            if self.last_counts.get(name) != count:
                self.pca.channels[spec.channel].duty_cycle = count << 4
                self.last_counts[name] = count

    def eyes(self, eye):
        frame = render_eye(eye)
        if frame != self._last_frame:
            self._pending = frame
            self._last_frame = frame

    def _write(self, address, payload):
        if not self.i2c.try_lock():
            raise RuntimeError("Unexpected concurrent I2C owner")
        try:
            self.i2c.writeto(address, payload)
        finally:
            self.i2c.unlock()

    def pump(self):
        """At most one small transaction, leaving gaps for servo deadlines."""
        if self._active is None:
            if self._pending is None:
                return False
            self._active = [self._pending, 0, -1]
            self._pending = None
        frame, index, offset = self._active
        address = self.displays[index][0]
        if offset == -1:
            # Horizontal addressing, columns 0..127, pages 0..3.
            self._write(address, bytes((0, 0x20, 0, 0x21, 0, 127, 0x22, 0, 3)))
            self._active[2] = 0
        else:
            block = frame[offset : offset + 32]
            self._write(address, b"\x40" + block)
            offset += len(block)
            if offset >= len(frame):
                index += 1
                if index >= len(self.displays):
                    self._active = None
                else:
                    self._active[1:] = [index, -1]
            else:
                self._active[2] = offset
        return True

    def close(self):
        # Attempt each release independently, even if one channel NACKs.
        if self.pca is not None:
            for spec in self.config.servos.values():
                try:
                    self.pca.channels[spec.channel].duty_cycle = 0
                except Exception:
                    LOG.exception("Could not release servo channel %s", spec.channel)
            try:
                self.pca.deinit()
            except Exception:
                LOG.exception("PCA9685 cleanup failed")
            self.pca = None
        if self.i2c is not None:
            try:
                self.i2c.deinit()
            finally:
                self.i2c = None


class SimHardware:
    def __init__(self, config):
        self.config = config
        self.last_pose = None

    def open(self):
        LOG.info("SIMULATION: hardware remains disconnected")

    def servos(self, pose):
        rounded = {k: round(v) for k, v in pose.items()}
        if rounded != self.last_pose:
            LOG.debug("Simulated servo targets %s", rounded)
            self.last_pose = rounded

    def eyes(self, eye):
        pass

    def pump(self):
        return False

    def close(self):
        LOG.info("SIMULATION: servo outputs released")
