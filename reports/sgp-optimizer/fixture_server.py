"""Isolated recorded-market UI fixture, synthetic histories and temporary databases."""
from pathlib import Path
from http.server import ThreadingHTTPServer
import importlib.util
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('minutes_fixture',ROOT/'reports/minutes-role-challenger-20261023/fixture_server.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),base.Handler).serve_forever()
