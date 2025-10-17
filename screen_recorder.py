import sys, time, os
from pathlib import Path
from typing import Optional

import numpy as np
import cv2
from mss import mss

from PySide6.QtCore import QThread, Signal, Slot, Qt
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFileDialog, QSpinBox, QLineEdit, QMessageBox
)


class ScreenRecorderWorker(QThread):
    status = Signal(str)
    stopped = Signal(str)   # emits output_path when done

    def __init__(self, output_path: str, fps: int = 15, parent=None):
        super().__init__(parent)
        self.output_path = output_path
        self.fps = max(1, min(fps, 60))
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            with mss() as sct:
                mon = sct.monitors[1]  # primary screen
                w, h = mon["width"], mon["height"]
                left, top = mon["left"], mon["top"]

                # Ensure parent folder exists
                Path(self.output_path).parent.mkdir(parents=True, exist_ok=True)

                # Choose codec/container
                # 'mp4v' -> .mp4 (widely supported). If it fails, try 'XVID' + .avi
                fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                writer = cv2.VideoWriter(self.output_path, fourcc, self.fps, (w, h))
                if not writer.isOpened():
                    self.status.emit("Failed to open VideoWriter; falling back to AVI/XVID...")
                    fallback = str(Path(self.output_path).with_suffix(".avi"))
                    fourcc = cv2.VideoWriter_fourcc(*"XVID")
                    writer = cv2.VideoWriter(fallback, fourcc, self.fps, (w, h))
                    self.output_path = fallback

                if not writer.isOpened():
                    self.status.emit("Could not open any video writer.")
                    return

                self.status.emit(f"Recording {w}x{h} at {self.fps} FPS…")
                frame_interval = 1.0 / self.fps
                next_time = time.perf_counter()

                while not self._stop:
                    # pace the loop
                    now = time.perf_counter()
                    if now < next_time:
                        time.sleep(next_time - now)
                    next_time += frame_interval

                    # grab frame
                    frame = np.array(sct.grab({"left": left, "top": top, "width": w, "height": h}))
                    # MSS gives BGRA → convert to BGR
                    frame_bgr = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
                    writer.write(frame_bgr)

                writer.release()
                self.status.emit("Recording stopped.")
                self.stopped.emit(self.output_path)

        except Exception as e:
            self.status.emit(f"Error: {e}")
            self.stopped.emit(self.output_path)


class ScreenRecorderApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Python Screen Recorder")
        self.setMinimumWidth(520)

        self.worker: Optional[ScreenRecorderWorker] = None

        layout = QVBoxLayout(self)
        row1 = QHBoxLayout()
        row2 = QHBoxLayout()
        row3 = QHBoxLayout()

        # Output path picker
        row1.addWidget(QLabel("Output file:"))
        self.out_edit = QLineEdit(self.default_output_path())
        self.browse_btn = QPushButton("Browse…")
        self.browse_btn.clicked.connect(self.pick_output)
        row1.addWidget(self.out_edit, 1)
        row1.addWidget(self.browse_btn)

        # FPS picker
        row2.addWidget(QLabel("FPS:"))
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 60)
        self.fps_spin.setValue(15)
        row2.addWidget(self.fps_spin)
        row2.addStretch(1)

        # Controls
        self.start_btn = QPushButton("Start Recording")
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setEnabled(False)
        self.start_btn.clicked.connect(self.start_recording)
        self.stop_btn.clicked.connect(self.stop_recording)
        row3.addWidget(self.start_btn)
        row3.addWidget(self.stop_btn)

        # Status
        self.status_lbl = QLabel("Ready.")
        self.status_lbl.setWordWrap(True)

        layout.addLayout(row1)
        layout.addLayout(row2)
        layout.addLayout(row3)
        layout.addWidget(self.status_lbl)

    def default_output_path(self) -> str:
        desktop = Path.home() / "Desktop"
        ts = time.strftime("%Y-%m-%d_%H-%M-%S")
        return str(desktop / f"screen_{ts}.mp4")

    @Slot()
    def pick_output(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Recording As", self.out_edit.text(), "MP4 Video (.mp4);;AVI Video (.avi)"
        )
        if path:
            self.out_edit.setText(path)

    @Slot()
    def start_recording(self):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Recording", "Already recording.")
            return

        out_path = self.out_edit.text().strip()
        if not out_path:
            QMessageBox.warning(self, "Output Path", "Please choose an output file.")
            return

        # If user saved as .avi, we'll respect it. Else default to .mp4
        ext = Path(out_path).suffix.lower()
        if ext not in {".mp4", ".avi"}:
            out_path = str(Path(out_path).with_suffix(".mp4"))
            self.out_edit.setText(out_path)

        fps = self.fps_spin.value()

        self.worker = ScreenRecorderWorker(out_path, fps=fps)
        self.worker.status.connect(self.on_status)
        self.worker.stopped.connect(self.on_stopped)
        self.worker.start()

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status_lbl.setText("Starting…")

    @Slot()
    def stop_recording(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.status_lbl.setText("Stopping…")
            self.stop_btn.setEnabled(False)

    @Slot(str)
    def on_status(self, msg: str):
        self.status_lbl.setText(msg)

    @Slot(str)
    def on_stopped(self, path: str):
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        if Path(path).exists():
            self.status_lbl.setText(f"Saved: {path}")
        else:
            self.status_lbl.setText("Stopped (no file written).")


def main():
    app = QApplication(sys.argv)
    w = ScreenRecorderApp()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()