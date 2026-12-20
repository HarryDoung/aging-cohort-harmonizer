"""Synthetic checks for cross-product SHARE comparison."""

import pandas as pd
import pytest

from validation.compare_share_reference import Comparison, compare


def test_linkage_uses_person_and_wave_and_suppresses_small_complements():
    reference = pd.DataFrame(
        {"mergeid": ["001"] * 6, "wave": range(1, 7), "ref": [1, 1, 1, 1, 1, 1]}
    )
    candidate = reference.assign(actual=[0, 1, 1, 1, 1, 1]).iloc[::-1]

    report = compare(reference, candidate, (Comparison("actual", "ref", 0, 1),))

    assert report[-1] == "| actual | ref | suppressed | 0.00% | Same target |"
    assert "001" not in "\n".join(report)
    with pytest.raises(ValueError, match="Duplicate person-wave key"):
        compare(reference, pd.concat([candidate, candidate]), ())
