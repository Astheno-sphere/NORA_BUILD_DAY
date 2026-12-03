"""One module per company. Each exposes run(**params) -> Result."""

from . import fusen, glitre, grieg, siemens, statsbygg, vegvesen

SOLUTIONS = {
    "fusen": fusen.run,
    "glitre": glitre.run,
    "vegvesen": vegvesen.run,
    "statsbygg": statsbygg.run,
    "siemens": siemens.run,
    "grieg": grieg.run,
}

__all__ = ["SOLUTIONS"]
