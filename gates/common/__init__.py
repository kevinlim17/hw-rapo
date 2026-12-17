"""Shared code for the vitis-gates experiment package.

Rule: experiments import only from `common` (never from another experiment directory).
All modules are pure Python 3.8+ stdlib so they run inside the Vitis Docker container
without numpy/pandas.
"""
