"""Create an original six-page fixture. All observations are fictional."""
from pathlib import Path

import pymupdf as pdf

pages = [
    ("Sampling protocol", "The orchard survey used 48 sensor stations. A technician recorded humidity every 15 minutes. Each station carried a unique aluminium tag for calibration."),
    ("Retrieval quality", "Retrieval precision was 87 percent on the held-out orchard logs. The reranker selected five passages per query. The lexical baseline reached 74 percent."),
    ("Power budget", "Battery endurance reached 36 hours in cold weather. A solar panel supplied 12 watts at noon. Engineers disabled the radio at night."),
    ("Latency profile", "Median search latency measured 42 milliseconds. The cache held 800 records. All timing observations came from a single laptop."),
    ("Field failures", "Seven probes failed after heavy rainfall. Water entered the cable housing. Silicone seals reduced leakage during the second inspection."),
    ("Study boundaries", "Only one valley was sampled during spring. Winter frost remains untested. The team excluded satellite imagery because cloud cover obscured the canopy."),
]
doc = pdf.open()
for n, (heading, paragraph) in enumerate(pages, 1):
    page = doc.new_page(width=395, height=541)
    page.draw_rect((0, 0, 395, 7), fill=(0.06, 0.44, 0.43), color=None)
    page.insert_text((32, 47), f"ORCHARD STUDY    /    {n:02d}", fontsize=10, color=(0.06, 0.4, 0.4))
    page.insert_text((32, 105), heading, fontname="hebo", fontsize=23, color=(0.07, 0.15, 0.26))
    space = page.insert_textbox((32, 135, 360, 415), paragraph, fontsize=15, lineheight=1.5)
    if space < 0:
        raise ValueError("Sample text overflows")
    page.insert_text((32, 502), "Synthetic demonstration data     /     PaperQAAgent", fontsize=10)
doc.save(Path(__file__).resolve().parents[1] / "examples/papers/field-study.pdf", deflate=True, no_new_id=True)
