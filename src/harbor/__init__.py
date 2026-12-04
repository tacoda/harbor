import argparse
import os


def main() -> None:
    argparse.ArgumentParser(
        prog="harbor",
        description="One-key terminal UI for Boat sandboxes and their agents.",
        epilog="Env: BOAT_API_KEY (required), BOAT_BASE_URL, HARBOR_PROVIDER (default: claude).",
    ).parse_args()

    from harbor.app import Harbor
    from harbor.boat import Boat

    Harbor(Boat.from_env(), provider=os.getenv("HARBOR_PROVIDER", "claude")).run()
