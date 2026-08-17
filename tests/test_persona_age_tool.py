from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from services.persona_store import PersonaStore


class PersonaAgeToolTests(unittest.TestCase):
    def test_age_is_persisted_and_added_to_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "persona.json"
            store = PersonaStore(path)
            store.update(
                age="27",
                character="Прямолинейная и весёлая.",
            )

            reloaded = PersonaStore(path)
            prompt = reloaded.build_system_prompt()

            self.assertEqual(reloaded.get("age"), "27")
            self.assertIn("Тебе 27 лет.", prompt)
            self.assertIn(
                "Прямолинейная и весёлая.",
                prompt,
            )

    def test_age_has_no_numeric_range_enforcement(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "persona.json"
            store = PersonaStore(path)
            store.update(age="любой указанный возраст")

            self.assertEqual(
                PersonaStore(path).get("age"),
                "любой указанный возраст",
            )


if __name__ == "__main__":
    unittest.main()
