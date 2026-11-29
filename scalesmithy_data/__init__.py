"""Data files installed next to the Scale Smithy modules."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def path(*parts):
    return ROOT.joinpath(*parts)
