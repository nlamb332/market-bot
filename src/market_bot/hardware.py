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
        # A shadow is advanced only after every transaction for a frame has
        # completed. If a write fails, the old shadow makes the next attempt
        # resend every byte that might have reached the panel.
        self._sent_frames = {}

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
            self._last_frame = frame
            if self._active is not None and frame == self._active[0]:
                # The newest requested frame is already in flight. Cancel any
                # older queued frame (including a frame that would revert it).
                self._pending = None
            elif self._active is None and self._is_sent(frame):
                self._pending = None
            else:
                # Keep only the newest request while a snapshot is being sent.
                self._pending = frame

    def _is_sent(self, frame):
        return bool(self.displays) and all(
            self._sent_frames.get(address) == frame for address, _ in self.displays
        )

    @staticmethod
    def _frame_chunks(frame, shadow):
        """Yield page-local dirty spans, merging at most two clean bytes."""
        for page in range(4):
            base = page * 128
            changed = [
                col
                for col in range(128)
                if shadow is None or frame[base + col] != shadow[base + col]
            ]
            spans = []
            for col in changed:
                if spans and col - spans[-1][1] <= 3:
                    spans[-1][1] = col
                else:
                    spans.append([col, col])
            for start, end in spans:
                # A data transaction is limited to 32 bytes. Each chunk gets
                # its own exact horizontal-addressing window.
                for chunk_start in range(start, end + 1, 32):
                    chunk_end = min(chunk_start + 31, end)
                    yield page, chunk_start, chunk_end

    def _frame_operations(self, frame):
        # Group equal page/column chunks across displays, then alternate their
        # command and data writes so one panel never gets a whole frame ahead.
        per_display = [
            set(self._frame_chunks(frame, self._sent_frames.get(address)))
            for address, _ in self.displays
        ]
        keys = sorted(set().union(*per_display))
        operations = []
        for key in keys:
            page, start, end = key
            participants = [
                self.displays[i][0] for i, chunks in enumerate(per_display) if key in chunks
            ]
            if not participants:
                continue
            command = bytes((0, 0x20, 0, 0x21, start, end, 0x22, page, page))
            data = b"\x40" + frame[page * 128 + start : page * 128 + end + 1]
            # Window setup for both addresses, followed by both data writes.
            operations.extend((address, command) for address in participants)
            operations.extend((address, data) for address in participants)
        return operations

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
            frame = self._pending
            self._pending = None
            operations = self._frame_operations(frame)
            if not operations:
                for address, _ in self.displays:
                    self._sent_frames[address] = frame
                return self.pump()
            self._active = [frame, operations, 0]
        frame, operations, index = self._active
        address, payload = operations[index]
        self._write(address, payload)
        index += 1
        if index >= len(operations):
            for display_address, _ in self.displays:
                self._sent_frames[display_address] = frame
            self._active = None
        else:
            self._active[2] = index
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
