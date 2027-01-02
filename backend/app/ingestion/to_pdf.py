"""Turns source.docx in a folder into source.pdf: python -m app.ingestion.to_pdf FOLDER MEMORY

The file holds a student's template, so this runs apart from the app, as the reading of files does.
"""

import os
import resource
import sys
from pathlib import Path

from app.ingestion.extract import _to_pdf


def main() -> None:
    folder, limit = Path(sys.argv[1]), int(sys.argv[2])
    os.nice(5)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    _to_pdf(folder / "source.docx", folder)


if __name__ == "__main__":
    main()
