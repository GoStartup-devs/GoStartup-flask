"""Development entry point.

    python run.py                  http://127.0.0.1:5000 (this computer only, debug on)
    python run.py --lan            http://0.0.0.0:5000 so that a phone on the same
                                   Wi-Fi can open http://<this-computer-ip>:5000
    python run.py --lan --https    https://... with a temporary self-signed
                                   certificate (needs the optional package
                                   "cryptography": pip install cryptography)
    python run.py --port 8000      another port

The same settings can come from environment variables: HOST, PORT, HTTPS=1,
FLASK_DEBUG=1/0. Command-line options win over the environment.

The interactive debugger is switched off automatically when the server listens
on the network (it would let anyone on the Wi-Fi run code); force it with
--debug only on a network you trust.
"""
import argparse
import os
import socket
import sys

from app import create_app

LOOPBACK = ("127.0.0.1", "localhost", "::1")


def _env_flag(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run the GoStartup development server.")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"),
                        help="interface to listen on (default 127.0.0.1)")
    parser.add_argument("--lan", action="store_true",
                        help="listen on all interfaces (same as --host 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "5000")),
                        help="port (default 5000)")
    parser.add_argument("--https", action="store_true", default=_env_flag("HTTPS"),
                        help="serve over HTTPS with a temporary self-signed certificate")
    debug = parser.add_mutually_exclusive_group()
    debug.add_argument("--debug", dest="debug", action="store_true", default=None,
                       help="force the debugger and auto-reload on")
    debug.add_argument("--no-debug", dest="debug", action="store_false",
                       help="force the debugger and auto-reload off")
    args = parser.parse_args(argv)
    if args.lan:
        args.host = "0.0.0.0"
    if args.debug is None:
        env_debug = os.environ.get("FLASK_DEBUG")
        if env_debug is not None:
            args.debug = _env_flag("FLASK_DEBUG")
        else:
            args.debug = args.host in LOOPBACK
    return args


def _lan_address():
    """Best guess of this computer's address on the local network (no packet is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 80))   # TEST-NET address: only selects a route
            return probe.getsockname()[0]
    except OSError:
        return "your-computer-ip"


def main(argv=None):
    args = _parse_args(argv)

    ssl_context = None
    if args.https:
        try:
            import cryptography  # noqa: F401  (needed by Werkzeug's "adhoc" certificates)
        except ImportError:
            print("HTTPS mode needs the optional package 'cryptography', which is not installed.\n"
                  "  Install it:      pip install cryptography\n"
                  "  or run over HTTP: python run.py --lan")
            return 1
        ssl_context = "adhoc"

    app = create_app()
    scheme = "https" if ssl_context else "http"
    if args.host not in LOOPBACK:
        print(f" * GoStartup on your network: {scheme}://{_lan_address()}:{args.port}")
        if args.debug:
            print(" * WARNING: the debugger is on while listening on the network.")
    if ssl_context:
        print(" * The certificate is self-signed: the browser will show a warning to accept.")

    app.run(host=args.host, port=args.port, debug=args.debug, ssl_context=ssl_context)
    return 0


if __name__ == "__main__":
    sys.exit(main())
