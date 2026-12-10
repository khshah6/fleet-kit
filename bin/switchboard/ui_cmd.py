import os
import sys

# ---- ui (#4)
# The `ui` command: the local web app of bin/ui_server.py. Only the parser and the call; the server holds the rules.


def cmd_ui(args, runner, now):
    """`ui [--port N] [--open]`: the local web app (bin/ui_server.py) on 127.0.0.1: live fleet status and one-click allow or deny of a permission request."""
    if not 1 <= args.port <= 65535:
        print("%s: ui: --port is 1 to 65535" % PROG, file=sys.stderr)
        return EXIT_USAGE
    return load_module("ui_server").serve(state_dir_path(), cockpit_text, os.path.realpath(__file__), args.port, args.open,
                                       trace_scrub=trace_scrub, repo_docs=os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "docs"))


cmd_ui.direct = True   # a separate process that only reads the state files: no daemon start


def add_ui_parsers(sub):
    """`ui [--port N] [--open]`. There is no host option: it listens on 127.0.0.1 only."""
    ui = sub.add_parser("ui", allow_abbrev=False, help="A local web app (this machine only): live fleet status and one-click allow or deny of a permission request")
    ui.add_argument("--port", type=int, default=8765, help="The port to listen on (default 8765)")
    ui.add_argument("--open", action="store_true", help="Open the page in the default browser")
