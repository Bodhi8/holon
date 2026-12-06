"""A small made-up vault (Harbor Bakery) with known answers, so tests can check what wakes and what is found."""
from pathlib import Path

import pytest

from holon.importer import build

NOTES = {
    "Rules.md": """---
source: user
---
# Rules
- **Never sell day-old bread as fresh.** Mark it down 40 percent and label it.
- **Allergen labels on every shelf tag.** Sesame, nuts, dairy and gluten listed.
- **Cash drawer counted twice a day,** at open and close, by two people.
""",
    "Decisions/Log.md": """---
source: user
---
# Decisions
- **Mar 3. Switch flour supplier to Prairie Mills.** Price per bag fell from 31 to 27 dollars.
- **Mar 9. Close on Mondays from April.** Monday sales covered only 60 percent of labor.
- **Mar 12. Sourdough starter fed twice daily,** 9 AM and 9 PM, 1:1:1 by weight.
""",
    "Recipes/Sourdough.md": """# Sourdough loaf
- Sourdough hydration is 75 percent: 750 g water to 1000 g flour.
- Sourdough bulk ferment runs 5 hours at 24 C, with four sets of folds.
- Sourdough shaping: preshape, rest 20 minutes, final shape into bannetons.
- Sourdough proof overnight in the walk-in cooler at 4 C for 14 hours.
- Sourdough bake at 250 C covered for 20 minutes, uncovered for 25 more.
- Sourdough scoring uses a single ear cut at a shallow angle.
""",
    "Recipes/Croissant.md": """# Croissant
- Croissant butter block is 250 g for each 500 g of dough.
- Croissant lamination: three letter folds, chilled 30 minutes between folds.
- Croissant proof at 26 C until jiggly, about 2 hours.
- Croissant egg wash before baking at 200 C for 18 minutes.
""",
    "Recipes/Rye.md": """# Rye bread
- Rye dough uses 70 percent rye flour and caraway seed.
- Rye loaves rest a full day before slicing so the crumb sets.
""",
    "Suppliers/Prairie Mills.md": """# Prairie Mills
- Flour supplier since March. Bread flour at 27 dollars per 25 kg bag.
- Delivery on Tuesdays and Fridays before 7 AM. Contact Dana at the mill office.
- Also sells whole rye flour, used for the [[Rye]] loaves.
""",
    "Suppliers/Creamery.md": """# Valley Creamery
- Butter supplier for [[Croissant]] dough. 82 percent fat European style butter.
- Orders placed by Wednesday noon arrive Thursday.
""",
    "Staff/Schedule.md": """# Staff schedule
- Opening baker starts at 4 AM, Tuesday to Sunday.
- Counter staff shifts run 7 AM to 3 PM and 11 AM to 7 PM.
- Payroll runs every second Friday.
""",
    "Staff/Training.md": """# Training
- New counter staff shadow for three shifts before working the register alone.
- Food handler certificate required within 30 days of hire.
""",
}

PLAN = {
    "cells": [
        {"id": "rules", "name": "Rules", "notes": ["Rules.md"], "protected": ["Rules.md"], "threshold": 0.3,
         "accepts": ["rule", "policy", "label"]},
        {"id": "decisions", "name": "Decisions", "notes": ["Decisions/*.md"], "protected": ["Decisions/*.md"],
         "accepts": ["decided", "decision"]},
        {"id": "recipes", "name": "Recipes", "notes": ["Recipes/*.md"], "accepts": ["bake", "dough", "bread"]},
        {"id": "suppliers", "name": "Suppliers", "notes": ["Suppliers/*.md"], "accepts": ["supplier", "delivery", "order"]},
        {"id": "staff", "name": "Staff", "notes": ["Staff/*.md"], "accepts": ["staff", "shift", "payroll"]},
    ],
    "standing": {"bold_leads": ["Rules.md", "Decisions/*.md"]},
}


def write_vault(root: Path) -> Path:
    for rel, text in NOTES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return root


@pytest.fixture
def vault(tmp_path):
    v = write_vault(tmp_path / "bakery")
    build(v, PLAN)
    return v
