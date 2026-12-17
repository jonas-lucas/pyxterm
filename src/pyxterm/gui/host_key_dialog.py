"""Dialog for verifying unknown or changed SSH host keys."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pyxterm.core.known_hosts import HostKeyCheckResult, HostKeyStatus
from pyxterm.core.ssh_client import HostKeyDecision


class HostKeyDialog(QDialog):
    """Displays an SSH server fingerprint and asks whether to trust it."""

    def __init__(self, check: HostKeyCheckResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.decision = HostKeyDecision.REJECT
        self.setModal(True)
        self.setMinimumWidth(460)

        is_changed = check.status == HostKeyStatus.CHANGED
        self.setWindowTitle(
            "Warning: Remote Host Identification Changed"
            if is_changed
            else "Verify SSH Host Key"
        )

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        if is_changed:
            header = QLabel(
                f"<b>WARNING:</b> The host key for <b>{check.host}:{check.port}</b> "
                "has changed! This could indicate a man-in-the-middle attack or a server rebuild.",
                self,
            )
            header.setStyleSheet("color: #ff7b72;")
        else:
            header = QLabel(
                f"The authenticity of host <b>{check.host}:{check.port}</b> cannot be established.",
                self,
            )
        header.setWordWrap(True)
        layout.addWidget(header)

        details = (
            f"Key type: {check.key_type}\n"
            f"Fingerprint: {check.fingerprint}"
        )
        if check.existing_fingerprint:
            details += f"\nPrevious fingerprint: {check.existing_fingerprint}"

        info_label = QLabel(details, self)
        info_label.setStyleSheet(
            "background-color: #0d1117; border: 1px solid #30363d; "
            "border-radius: 4px; padding: 8px; font-family: monospace;"
        )
        info_label.setTextInteractionFlags(info_label.textInteractionFlags())
        layout.addWidget(info_label)

        button_row = QHBoxLayout()
        button_row.addStretch(1)

        cancel_btn = QPushButton("Cancel", self)
        cancel_btn.clicked.connect(self._on_reject)
        button_row.addWidget(cancel_btn)

        once_btn = QPushButton("Connect Once", self)
        once_btn.clicked.connect(self._on_once)
        button_row.addWidget(once_btn)

        trust_btn = QPushButton("Trust && Save", self)
        trust_btn.setObjectName("primaryButton")
        trust_btn.clicked.connect(self._on_trust)
        button_row.addWidget(trust_btn)

        layout.addLayout(button_row)

    def _on_reject(self) -> None:
        self.decision = HostKeyDecision.REJECT
        self.reject()

    def _on_once(self) -> None:
        self.decision = HostKeyDecision.CONNECT_ONCE
        self.accept()

    def _on_trust(self) -> None:
        self.decision = HostKeyDecision.TRUST_PERMANENTLY
        self.accept()
