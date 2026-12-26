"""Packager entry point for Phoenix."""

import multiprocessing

from phoenix.main import run_app

if __name__ == "__main__":
    multiprocessing.freeze_support()
    run_app()
