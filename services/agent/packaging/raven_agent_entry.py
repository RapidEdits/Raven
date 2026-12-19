"""PyInstaller entry point for the packaged service (raven-agent.exe). Same as `uv run raven-agent`."""
import multiprocessing

from raven_agent.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # frozen exe: child processes must not start a second service
    main()
