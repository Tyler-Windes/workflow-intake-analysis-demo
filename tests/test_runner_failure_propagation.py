from __future__ import annotations

import os

import pytest

from scripts.verify_runner_failure_propagation import verify_runner_failure_propagation


@pytest.mark.skipif(os.name != "nt", reason="PowerShell and CMD wrappers require Windows")
def test_real_wrappers_stop_after_first_native_failure() -> None:
    result = verify_runner_failure_propagation()

    assert result["result"] == "PASS"
    assert set(result["cases"]) == {
        "positive_23",
        "negative_1",
        "shadowed_positive_23",
    }
    for case in result["cases"].values():
        assert case["passed"] is True
        for wrapper in (case["powershell"], case["command_prompt"]):
            assert wrapper["exit_code"] != 0
            assert wrapper["stub_invocation_count"] == 1
            assert wrapper["native_failure_observed"] is True
