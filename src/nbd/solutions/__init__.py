"""One module per company problem. Each exposes run(**params) -> Result."""

from . import (fusen, fusen_install, glitre, glitre_choices, grieg, grieg_offshore, siemens,
               statsbygg, vegvesen, vegvesen_winter)

SOLUTIONS = {
    "fusen": fusen.run,
    "fusen_install": fusen_install.run,
    "glitre": glitre.run,
    "glitre_choices": glitre_choices.run,
    "vegvesen": vegvesen.run,
    "vegvesen_winter": vegvesen_winter.run,
    "statsbygg": statsbygg.run,
    "siemens": siemens.run,
    "grieg": grieg.run,
    "grieg_offshore": grieg_offshore.run,
}

# which company each solution belongs to (companies.yaml keys)
COMPANY_OF = {
    "fusen": "fusen", "fusen_install": "fusen", "glitre": "glitre", "glitre_choices": "glitre",
    "vegvesen": "vegvesen",
    "vegvesen_winter": "vegvesen", "statsbygg": "statsbygg", "siemens": "siemens", "grieg": "grieg",
    "grieg_offshore": "grieg",
}

__all__ = ["SOLUTIONS", "COMPANY_OF"]
