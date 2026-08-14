"""eml2md — turn .eml files into Obsidian-friendly note folders.

Public API:
    from eml2md import convert_file, Options
"""

from .options import Options
from .convert import convert_file, convert_bytes

__version__ = "1.0.0"
__all__ = ["Options", "convert_file", "convert_bytes", "__version__"]
