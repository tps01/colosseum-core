"""Run inside the Windows bundle with Equipment, Messaging and Extensions installed."""


def main() -> None:
    from colosseum_extensions.ui.app import QApplication
    from colosseum_messaging.ssh._autoconfig import _vendor_name
    from pyvisa import ResourceManager

    for backend in ("@py", "@sim"):
        manager = ResourceManager(backend)
        try:
            if backend == "@sim":
                assert manager.list_resources(), "PyVISA-sim loaded no default resources"
        finally:
            manager.close()

    assert "cisco" in _vendor_name(bytes.fromhex("00000c")).lower()
    app = QApplication([])
    assert app.platformName() == "offscreen"
    app.quit()
