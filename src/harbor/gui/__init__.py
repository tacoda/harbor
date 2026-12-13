"""Harbor's desktop app: a native-feeling window over the same Boat seam as the TUI."""


def main() -> None:
    """The `harbor-gui` script, with a clear message when the gui extra is missing."""
    try:
        from .main import main as run
    except ImportError as error:
        raise SystemExit(
            "harbor-gui: install the desktop app with: uv tool install 'harbor-tui[gui]'"
        ) from error
    run()
