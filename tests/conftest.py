import os, pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
os.environ["RAQEEB_DB"] = str(pathlib.Path(tempfile.mkdtemp()) / "t.db")
