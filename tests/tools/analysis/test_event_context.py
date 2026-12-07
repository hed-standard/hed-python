"""Event-context generation, issue #1509."""

import io
import json
import unittest

import pandas as pd

from hed.errors.exceptions import HedFileError
from hed.models import Sidecar, TabularInput
from hed.models.hed_string import HedString
from hed.schema.hed_schema_io import load_schema_version
from hed.tools.analysis.event_manager import EventManager
from hed.tools.analysis.hed_tag_manager import HedTagManager

MOVIE = "(Def/PlayMovie,(Label/Clip1),(Label/Initiation-time,Time-value/1.0 s))"

SIDECAR = {
    "code": {
        "HED": {
            "movie": "(Def/PlayMovie, (Label/Clip1), Onset)",
            "movie_end": "(Def/PlayMovie, Offset)",
            "tone": "(Def/Tone, Onset)",
            "sound": "(Duration/2 s, Delay/1 s, (Sound))",
            "late_tone": "(Def/Tone, Delay/1 s, Onset)",
            "blink": "Agent-action, Blink",
            "movie_expanded": "((Def-expand/PlayMovie, (Visual-presentation, Movie)), Onset)",
            "movie_inset": "(Def/PlayMovie, (Label/Middle), Inset)",
            "beep": "(Delay/1 s, (Sound))",
        }
    },
    "defs": {"HED": {"d1": "(Definition/PlayMovie, (Visual-presentation, Movie))", "d2": "(Definition/Tone, (Sound))"}},
}


class TestEventContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = load_schema_version("8.5.0")

    def get_results(self, rows, include_context=True):
        """Return (onsets, HED strings with context) for rows of (onset, code, HED)."""
        tsv = "onset\tduration\tcode\tHED\n" + "".join(f"{t}\tn/a\t{c}\t{h}\n" for t, c, h in rows)
        table = TabularInput(io.StringIO(tsv), sidecar=Sidecar(io.StringIO(json.dumps(SIDECAR))))
        self.assertEqual(table.validate(self.schema), [])
        manager = EventManager(table, self.schema)
        hed_objs = HedTagManager(manager).get_hed_objs(include_context=include_context)
        for obj in hed_objs:
            if obj:
                # The generated annotation is itself valid HED.
                self.assertEqual(HedString(str(obj), self.schema, manager.def_dict).validate(), [])
        return list(manager.onsets), [str(obj) if obj else None for obj in hed_objs]

    def test_annotator_event_context_is_replaced(self):
        # A tool that generates Event-context groups first removes every Event-context group at the marker (3.2.8.5).
        rows = [(1.0, "movie", "n/a"), (2.0, "blink", "(Event-context, (Label/Mine))"), (3.0, "movie_end", "n/a")]
        _, results = self.get_results(rows)
        self.assertEqual(results[1], f"Agent-action,Blink,(Event-context,({MOVIE}))")

    def test_annotator_event_context_without_ongoing_process_is_removed(self):
        rows = [(1.0, "blink", "(Event-context, (Label/Mine))"), (2.0, "blink", "n/a")]
        _, results = self.get_results(rows)
        self.assertEqual(results, ["Agent-action,Blink", "Agent-action,Blink"])

    def test_annotator_event_context_kept_without_context(self):
        rows = [(1.0, "blink", "(Event-context, (Label/Mine))")]
        _, results = self.get_results(rows, include_context=False)
        self.assertEqual(results, ["(Event-context,(Label/Mine)),Agent-action,Blink"])

    def test_duration_entry_drops_delay(self):
        # (Duration/2 s, Delay/1 s, (Sound)) gives the entry ((Sound)); the process starts at 1.0 + 1 s.
        _, results = self.get_results([(1.0, "sound", "n/a"), (2.5, "blink", "n/a")])
        self.assertEqual(
            results[-1], "Agent-action,Blink,(Event-context,(((Sound),(Label/Initiation-time,Time-value/2.0 s))))"
        )

    def test_onset_without_inner_group_is_its_own_group(self):
        rows = [(1.0, "movie", "n/a"), (1.5, "tone", "n/a"), (2.0, "blink", "n/a")]
        _, results = self.get_results(rows)
        tone = "(Def/Tone,(Label/Initiation-time,Time-value/1.5 s))"
        self.assertEqual(results[1], f"(Def/Tone),(Event-context,({MOVIE}))")
        self.assertEqual(results[2], f"Agent-action,Blink,(Event-context,({MOVIE},{tone}))")

    def test_def_expand_becomes_def_in_entry(self):
        # An entry must not contain a Def-expand group (3.2.8.5).
        _, results = self.get_results([(1.0, "movie_expanded", "n/a"), (2.0, "blink", "n/a")])
        self.assertEqual(
            results[1],
            "Agent-action,Blink,(Event-context,((Def/PlayMovie,(Label/Initiation-time,Time-value/1.0 s))))",
        )

    def test_inset_and_delay_only_groups_are_not_processes(self):
        # An Inset group and a group in which Delay is the only reserved tag contribute no entry.
        rows = [(1.0, "movie", "n/a"), (2.0, "movie_inset", "n/a"), (2.5, "beep", "n/a"), (4.0, "blink", "n/a")]
        _, results = self.get_results(rows)
        self.assertEqual(results[-1], f"Agent-action,Blink,(Event-context,({MOVIE}))")

    def test_inset_group_loses_its_inset_tag(self):
        rows = [(1.0, "movie", "n/a"), (2.0, "movie_inset", "n/a"), (3.0, "movie_end", "n/a")]
        _, results = self.get_results(rows)
        self.assertEqual(results[1], f"(Def/PlayMovie,(Label/Middle)),(Event-context,({MOVIE}))")

    def test_delay_only_group_is_placed_without_delay(self):
        # (Delay/1 s, (Sound)) at 2.5 gives a row at 3.5 that holds (Sound).
        onsets, results = self.get_results([(1.0, "movie", "n/a"), (2.5, "beep", "n/a"), (4.0, "blink", "n/a")])
        self.assertEqual(onsets, [1.0, 2.5, 3.5, 4.0])
        self.assertEqual(results[2], f"(Sound),(Event-context,({MOVIE}))")

    def test_no_temporal_tag_is_left(self):
        codes = ["movie", "movie_inset", "sound", "late_tone", "beep", "blink", "movie_end"]
        _, results = self.get_results([(float(i + 1), code, "n/a") for i, code in enumerate(codes)])
        for result in results:
            for tag in ("Onset", "Offset", "Inset", "Duration", "Delay"):
                self.assertNotIn(tag, result or "")

    def test_processes_with_different_starts_are_distinct_entries(self):
        # Two processes with the same contents differ in their start times, so their entries are not a repeated
        # expression.
        df = pd.DataFrame({"onset": [1.0, 2.0, 3.0], "HED": ["(Duration/5 s, (Sound))"] * 2 + ["Red"]})
        table = TabularInput(df)
        self.assertEqual(table.validate(self.schema), [])
        results = HedTagManager(EventManager(table, self.schema)).get_hed_objs(include_context=True)
        first, second = (
            "((Sound),(Label/Initiation-time,Time-value/1.0 s))",
            "((Sound),(Label/Initiation-time,Time-value/2.0 s))",
        )
        self.assertEqual(str(results[2]), f"Red,(Event-context,({first},{second}))")
        self.assertEqual(HedString(str(results[2]), self.schema).validate(), [])

    def test_same_onset_rows_have_no_context_of_a_process_starting_there(self):
        # Rows at the same time form one event marker (3.2.10.4); a process is not in the context of the marker
        # at which it starts (3.2.8.5).
        rows = [(1.0, "movie", "n/a"), (1.0, "blink", "n/a"), (2.0, "blink", "n/a")]
        onsets, results = self.get_results(rows)
        self.assertEqual(onsets, [1.0, 1.0, 2.0])
        self.assertEqual(results[0], "Agent-action,Blink,(Def/PlayMovie,(Label/Clip1))")
        self.assertIsNone(results[1])
        self.assertEqual(results[2], f"Agent-action,Blink,(Event-context,({MOVIE}))")

    def test_rows_join_by_first_onset_of_marker(self):
        # Rows are joined when their onset is within tolerance of the first row of the marker, not of the row before.
        rows = [(0, "movie", "n/a"), (1, "blink", "n/a"), (1.0000000008, "n/a", "Red")]
        rows += [(1.0000000016, "blink", "n/a"), (2, "blink", "n/a")]
        _, results = self.get_results(rows)
        movie = "(Def/PlayMovie,(Label/Clip1),(Label/Initiation-time,Time-value/0.0 s))"
        context = f"Agent-action,Blink,(Event-context,({movie}))"
        self.assertEqual(results[1], f"Agent-action,Blink,Red,(Event-context,({movie}))")
        self.assertIsNone(results[2])
        self.assertEqual(results[3], context)
        self.assertEqual(results[4], context)

    def test_process_not_in_context_at_its_end(self):
        rows = [(1.0, "movie", "n/a"), (2.0, "blink", "n/a"), (3.0, "movie_end", "n/a"), (4.0, "blink", "n/a")]
        _, results = self.get_results(rows)
        self.assertIn("Event-context", results[1])
        self.assertIsNone(results[2])
        self.assertEqual(results[3], "Agent-action,Blink")

    def test_delayed_onset_adds_a_time_point(self):
        # Intended: the delayed start of the process is a time point of its own, at 2.0.
        onsets, results = self.get_results([(1.0, "late_tone", "n/a"), (2.5, "blink", "n/a")])
        self.assertEqual(onsets, [1.0, 2.0, 2.5])
        tone = "(Def/Tone,(Label/Initiation-time,Time-value/2.0 s))"
        self.assertEqual(results, [None, "(Def/Tone)", f"Agent-action,Blink,(Event-context,({tone}))"])

    def test_offset_without_onset_raises(self):
        df = pd.DataFrame({"onset": [1.0], "HED": ["(Def/PlayMovie, Offset)"]})
        table = TabularInput(df, sidecar=Sidecar(io.StringIO(json.dumps(SIDECAR))))
        with self.assertRaises(HedFileError) as context:
            EventManager(table, self.schema)
        self.assertEqual(context.exception.code, "UnmatchedOffset")

    def test_onset_without_anchor_raises(self):
        df = pd.DataFrame({"onset": [1.0], "HED": ["(Onset, (Red))"]})
        with self.assertRaises(HedFileError) as context:
            EventManager(TabularInput(df), self.schema)
        self.assertEqual(context.exception.code, "TemporalGroupWithoutAnchor")

    def test_hed_objs_without_onsets(self):
        df = pd.DataFrame({"HED": ["Red", "Blue"]})
        manager = EventManager(TabularInput(df), self.schema)
        self.assertIsNone(manager.onsets)
        results = HedTagManager(manager).get_hed_objs(include_context=True)
        self.assertEqual([str(obj) for obj in results], ["Red", "Blue"])


if __name__ == "__main__":
    unittest.main()
