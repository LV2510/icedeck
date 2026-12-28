"""Command line: python -m icedeck [run|pair|autostart]."""

import argparse
import json
import logging
import logging.handlers
import sys
import threading
import time
import urllib.request
import webbrowser

from . import __version__, autostart, env

log = logging.getLogger("icedeck")


def _setup_logging(to_file: bool) -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    layout = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handlers: list[logging.Handler] = []
    if sys.stderr is not None:  # pythonw.exe has no console
        handlers.append(logging.StreamHandler())
    if to_file:
        try:
            env.data_dir().mkdir(parents=True, exist_ok=True)
            handlers.append(logging.handlers.RotatingFileHandler(
                env.data_dir() / "icedeck.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"))
        except OSError as exc:
            print(f"cannot write the log file: {exc}", file=sys.stderr)
    for handler in handlers:
        handler.setFormatter(layout)
        root.addHandler(handler)


def _open(url: str) -> None:
    if env.dry_run():
        log.info("dry run: open %s", url)
    else:
        webbrowser.open(url)


def _is_running(port: int) -> bool:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=2) as reply:
            return json.load(reply).get("name") == "icedeck"
    except (OSError, ValueError, AttributeError):
        return False


def _run(args) -> int:
    import uvicorn

    from .agent import Agent
    from .config import Store
    from .server import create_app

    _setup_logging(to_file=True)
    store = Store(env.data_dir())
    port = args.port or store.port
    local = f"http://127.0.0.1:{port}"
    if _is_running(port):
        log.info("IceDeck is already running on port %d", port)
        if args.open_pair:
            _open(local + "/pair")
        return 0

    open_pair = args.open_pair or (store.first_run and not store.devices)
    agent = Agent(store)
    agent.port = port
    # Proxy headers stay off: they would let a client choose its own address.
    server = uvicorn.Server(uvicorn.Config(
        create_app(agent), host=args.host, port=port, log_config=None, access_log=False,
        proxy_headers=False, server_header=False, ws_max_size=64 * 1024, timeout_graceful_shutdown=3,
    ))

    def quit_agent():
        server.should_exit = True

    def after_start():
        while not server.started:
            if server.should_exit:
                return
            time.sleep(0.1)
        log.info("IceDeck %s is running at %s%s", __version__, local, " (dry run)" if env.dry_run() else "")
        if open_pair:
            _open(local + "/pair")

    threading.Thread(target=after_start, daemon=True).start()
    remove_icon = lambda: None  # noqa: E731
    if not args.no_tray:
        from . import tray

        remove_icon = tray.start(lambda: _open(local + "/pair"), lambda: _open(local + "/"), quit_agent)
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        remove_icon()
    return 0 if server.started else 1


def _pair(args) -> int:
    from .config import Store

    _setup_logging(to_file=False)
    port = args.port or Store(env.data_dir()).port
    if not _is_running(port):
        print(f"IceDeck is not running on port {port}. Start it with: python -m icedeck", file=sys.stderr)
        return 1
    _open(f"http://127.0.0.1:{port}/pair")
    return 0


def _autostart(args) -> int:
    _setup_logging(to_file=False)
    if args.what == "enable":
        autostart.enable()
    elif args.what == "disable":
        autostart.disable()
    current = autostart.status()
    print(f"Autostart is on: {current}" if current else "Autostart is off")
    return 0


def _port(text: str) -> int:
    value = int(text)
    if not 0 < value < 65536:
        raise argparse.ArgumentTypeError("must be 1 to 65535")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="icedeck", description="IceDeck agent for Windows")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")

    def run_flags(target, default):
        # The flags work with and without the word "run", so only one parser may set defaults.
        target.add_argument("--host", default="0.0.0.0" if default else argparse.SUPPRESS,
                            help="address to listen on (default 0.0.0.0)")
        target.add_argument("--port", type=_port, default=None if default else argparse.SUPPRESS,
                            help="default: the port in config.json, 8765")
        target.add_argument("--no-tray", action="store_true", default=False if default else argparse.SUPPRESS)
        target.add_argument("--open-pair", action="store_true", default=False if default else argparse.SUPPRESS,
                            help="open the pairing page in the browser")

    run_flags(parser, True)
    run_flags(commands.add_parser("run", help="start the agent (default)"), False)
    pair = commands.add_parser("pair", help="open the pairing page of the running agent")
    pair.add_argument("--port", type=_port, default=argparse.SUPPRESS)
    auto = commands.add_parser("autostart", help="start IceDeck when you sign in")
    auto.add_argument("what", choices=("enable", "disable", "status"))

    args = parser.parse_args(argv)
    return {"pair": _pair, "autostart": _autostart}.get(args.command, _run)(args)


if __name__ == "__main__":
    sys.exit(main())
