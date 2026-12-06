"""Holon: A Multidimensional Cognitive System.

A second brain made of cells. Each cell holds its own notes, its own graph of memory units,
its own agent and its own rules. A query wakes only the cells it reaches, and the brain
reorganizes itself only when a sealed test shows the change made recall better.
"""
from .ask import ask
from .brain import Brain
from .grade import consolidate, evaluate
from .importer import build

__all__ = ["Brain", "ask", "build", "consolidate", "evaluate"]
__version__ = "0.1.0"
