"""Circuit breaker + evals grader tests (offline, CI-proven)."""
import os
os.environ["NBD_OFFLINE"] = "1"
from nbd.core.circuit import Circuit


def test_circuit_opens_after_threshold_and_recovers():
    c = Circuit(fail_threshold=2, cooldown_s=0.05)
    assert c.allow("u")
    c.record_failure("u"); assert c.allow("u")
    c.record_failure("u"); assert not c.allow("u")
    import time; time.sleep(0.06)
    assert c.allow("u")
    c.record_failure("u"); c.record_success("u"); assert c.allow("u")


def test_evals_grade_all_demos():
    from evals.grade import grade_one
    from nbd.solutions import SOLUTIONS
    for name in sorted(SOLUTIONS):
        row = grade_one(name, SOLUTIONS[name]())
        assert row["passed"], row
        assert 0.0 <= row["score"] <= 1.0
