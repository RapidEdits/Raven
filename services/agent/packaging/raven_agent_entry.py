"""PyInstaller entry point for the packaged service (raven-agent.exe). Same as `uv run raven-agent`."""
import multiprocessing

import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()  # frozen exe: child processes must not start a second service
    if len(sys.argv) > 1 and sys.argv[1].startswith("chrome-extension://"):
        from raven_agent.native_host import main as native_main

        sys.exit(native_main(["--allowed", "ncogohoognjejamlfkddmhlgmjajenio", *sys.argv[1:]]))
    from raven_agent.__main__ import main

    main()
