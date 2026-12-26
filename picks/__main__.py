"""python -m picks run | settle | live | backtest | serve"""
import argparse
import functools
import http.server
import os
import sys
from datetime import date

from . import backtest, config, daily, history


def main() -> int:
    parser = argparse.ArgumentParser(prog="picks", description="Wirtualne typy piłkarskie")
    parser.add_argument("command", nargs="?", default="run", choices=["run", "settle", "live", "backtest", "serve"])
    command = parser.parse_args().command
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    if command == "run":
        return daily.run()
    if command == "settle":
        return daily.night()
    if command == "live":
        changed = daily.live()
        if path := os.environ.get("GITHUB_OUTPUT"):  # bez nowych wyników automat nic nie zapisuje i nie publikuje
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"changed={str(changed).lower()}\n")
        return 0
    if command == "backtest":
        history.download(date.today())
        backtest.print_table(backtest.run(date.today()))
        return 0
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(config.ROOT / "docs"))
    print("Strona: http://localhost:8000 (Ctrl+C kończy)")
    http.server.ThreadingHTTPServer(("127.0.0.1", 8000), handler).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
