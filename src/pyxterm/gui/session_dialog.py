"""Create, edit, and quick-connect SSH session dialog."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pyxterm.core.session import AuthMethod, SessionConfig, SessionProtocol


class SessionDialog(QDialog):
    """Modal dialog for configuring an SSH session."""

    def __init__(
        self,
        *,
        session: SessionConfig | None = None,
        folders: list[str] | None = None,
        quick_connect: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._original_id = session.id if session is not None else None
        self._last_connected_at = session.last_connected_at if session is not None else None
        self._quick_connect = quick_connect
        self._result_session: SessionConfig | None = None

        if quick_connect:
            self.setWindowTitle("Quick Connect")
        elif session is not None:
            self.setWindowTitle(f"Edit Session — {session.name}")
        else:
            self.setWindowTitle("New Session")

        self.setModal(True)
        self.setMinimumWidth(440)

        root_layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(8)

        self.name_edit = QLineEdit(self)
        self.name_edit.setPlaceholderText("e.g. Production Web 01")
        form.addRow("Session Name:", self.name_edit)

        self.protocol_combo = QComboBox(self)
        self.protocol_combo.addItem("SSH", SessionProtocol.SSH)
        self.protocol_combo.addItem("VNC", SessionProtocol.VNC)
        self.protocol_combo.currentIndexChanged.connect(self._on_protocol_changed)
        form.addRow("Protocol:", self.protocol_combo)

        self.folder_combo = QComboBox(self)
        self.folder_combo.setEditable(True)
        self.folder_combo.addItem("")
        for folder in folders or []:
            if folder:
                self.folder_combo.addItem(folder)
        if self.folder_combo.lineEdit() is not None:
            self.folder_combo.lineEdit().setPlaceholderText("Optional folder (e.g. Production/Web)")
        form.addRow("Folder:", self.folder_combo)

        host_port_row = QHBoxLayout()
        self.host_edit = QLineEdit(self)
        self.host_edit.setPlaceholderText("hostname or IP address")
        self.port_spin = QSpinBox(self)
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(22)
        self.port_spin.setFixedWidth(85)
        host_port_row.addWidget(self.host_edit, 1)
        host_port_row.addWidget(self.port_spin)
        form.addRow("Remote Host / Port:", host_port_row)

        self.username_edit = QLineEdit(self)
        self.username_edit.setPlaceholderText("e.g. ubuntu")
        form.addRow("Username:", self.username_edit)

        self.auth_combo = QComboBox(self)
        self.auth_combo.addItem("Password (prompt on connect)", AuthMethod.PASSWORD)
        self.auth_combo.addItem("Private Key File", AuthMethod.KEY)
        self.auth_combo.addItem("SSH Agent", AuthMethod.AGENT)
        self.auth_combo.currentIndexChanged.connect(self._update_key_field_state)
        form.addRow("Authentication:", self.auth_combo)

        key_row = QHBoxLayout()
        self.key_path_edit = QLineEdit(self)
        self.key_path_edit.setPlaceholderText("~/.ssh/id_ed25519 or key.ppk")
        self.browse_key_btn = QPushButton("Browse...", self)
        self.browse_key_btn.clicked.connect(self._browse_key)
        key_row.addWidget(self.key_path_edit, 1)
        key_row.addWidget(self.browse_key_btn)
        form.addRow("Private Key:", key_row)

        self.keepalive_spin = QSpinBox(self)
        self.keepalive_spin.setRange(0, 3600)
        self.keepalive_spin.setValue(30)
        self.keepalive_spin.setSuffix(" s")
        form.addRow("SSH Keepalive:", self.keepalive_spin)

        terminal_row = QHBoxLayout()
        self.font_size_spin = QSpinBox(self)
        self.font_size_spin.setRange(6, 32)
        self.font_size_spin.setValue(10)
        self.font_size_spin.setSuffix(" pt")
        self.scrollback_spin = QSpinBox(self)
        self.scrollback_spin.setRange(100, 50000)
        self.scrollback_spin.setSingleStep(500)
        self.scrollback_spin.setValue(2000)
        self.scrollback_spin.setSuffix(" lines")
        terminal_row.addWidget(self.font_size_spin)
        terminal_row.addWidget(self.scrollback_spin)
        form.addRow("Font / Scrollback:", terminal_row)

        root_layout.addLayout(form)

        self.save_session_check = QCheckBox("Save to session list", self)
        self.save_session_check.setChecked(not quick_connect)
        if not quick_connect:
            self.save_session_check.setVisible(False)
        root_layout.addWidget(self.save_session_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Connect" if quick_connect else "Save")
            ok_btn.setObjectName("primaryButton")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        root_layout.addWidget(buttons)

        if session is not None:
            self._populate(session)
        elif quick_connect:
            self.name_edit.setText("Quick Connect")

        self._update_key_field_state()

    def _populate(self, session: SessionConfig) -> None:
        self.name_edit.setText(session.name)
        proto_idx = self.protocol_combo.findData(session.protocol)
        if proto_idx >= 0:
            self.protocol_combo.setCurrentIndex(proto_idx)
        self.folder_combo.setCurrentText(session.folder)
        self.host_edit.setText(session.host)
        self.port_spin.setValue(session.port)
        self.username_edit.setText(session.username)
        idx = self.auth_combo.findData(session.auth_method)
        if idx >= 0:
            self.auth_combo.setCurrentIndex(idx)
        self.key_path_edit.setText(session.key_path)
        self.keepalive_spin.setValue(session.keepalive_interval)
        self.font_size_spin.setValue(session.font_size)
        self.scrollback_spin.setValue(session.scrollback_lines)

    def _on_protocol_changed(self) -> None:
        is_vnc = self.protocol_combo.currentData() == SessionProtocol.VNC
        if is_vnc and self.port_spin.value() == 22:
            self.port_spin.setValue(5900)
        elif not is_vnc and self.port_spin.value() == 5900:
            self.port_spin.setValue(22)
        self._update_key_field_state()

    def _update_key_field_state(self) -> None:
        is_ssh = self.protocol_combo.currentData() == SessionProtocol.SSH
        is_key = is_ssh and self.auth_combo.currentData() == AuthMethod.KEY
        self.username_edit.setEnabled(is_ssh)
        self.auth_combo.setEnabled(is_ssh)
        self.key_path_edit.setEnabled(is_key)
        self.browse_key_btn.setEnabled(is_key)
        self.keepalive_spin.setEnabled(is_ssh)
        self.font_size_spin.setEnabled(is_ssh)
        self.scrollback_spin.setEnabled(is_ssh)

    def _browse_key(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select SSH Private Key",
            "",
            "SSH Private Keys (*.ppk *.pem *.key);;PuTTY Keys (*.ppk);;All Files (*)",
        )
        if path:
            self.key_path_edit.setText(path)

    def _on_accept(self) -> None:
        protocol = self.protocol_combo.currentData()
        name = self.name_edit.text().strip()
        if self._quick_connect and not name and self.host_edit.text().strip():
            if protocol == SessionProtocol.VNC:
                name = f"vnc://{self.host_edit.text().strip()}"
            else:
                name = f"{self.username_edit.text().strip()}@{self.host_edit.text().strip()}"

        kwargs: dict[str, object] = {}
        if self._original_id is not None:
            kwargs["id"] = self._original_id
        if self._last_connected_at is not None:
            kwargs["last_connected_at"] = self._last_connected_at

        candidate = SessionConfig(
            name=name,
            protocol=protocol,
            host=self.host_edit.text(),
            port=self.port_spin.value(),
            username=self.username_edit.text(),
            folder=self.folder_combo.currentText(),
            auth_method=self.auth_combo.currentData(),
            key_path=self.key_path_edit.text(),
            keepalive_interval=self.keepalive_spin.value(),
            font_size=self.font_size_spin.value(),
            scrollback_lines=self.scrollback_spin.value(),
            **kwargs,  # type: ignore[arg-type]
        )
        try:
            candidate.validate()
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Session Configuration", str(exc))
            return

        self._result_session = candidate
        self.accept()

    @property
    def should_save(self) -> bool:
        """Return ``True`` when the session should be persisted in the store."""
        return self.save_session_check.isChecked()

    def session_config(self) -> SessionConfig:
        """Return the validated ``SessionConfig`` after dialog acceptance."""
        if self._result_session is None:
            raise RuntimeError("SessionDialog was not accepted.")
        return self._result_session
