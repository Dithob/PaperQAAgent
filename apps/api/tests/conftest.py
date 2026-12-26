"""Never run local unit tests against an operator's database or model keys."""
import os

os.environ["PAPERQA_OFFLINE"] = "1"
