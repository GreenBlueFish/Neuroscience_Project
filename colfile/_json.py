"""Private raw-JSON parsing shared by io.py and check.py.

Reports line and column on failure and rejects NaN, Infinity and duplicate
keys (E01 / 1.2). Both io and check import this module, so neither imports the
other and the dependency graph stays acyclic. Implemented in task 2.3.
"""
