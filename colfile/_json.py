"""Private raw-JSON parsing shared by io.py and check.py.

Reports line and column on failure and rejects NaN, Infinity and duplicate
keys (E01 / 1.2). Both io and check call this module for the shared parse, so
check never needs to import io. The only package import between the two is
one-way: from task 4, io may import check, and check never imports io.
Implemented in task 2.3.
"""
