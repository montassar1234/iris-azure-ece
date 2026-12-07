import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import function_app as pipeline  # noqa: E402


@pytest.mark.parametrize("data", [[], {"features": [True, 1, 2, 3]}, {"features": [31, 1, 2, 3]},
                                  {"features": [1, 2, 3]}, {"features": [1, 2, 3, 4], "x": 1}])
def test_bad_files(data):
    with pytest.raises(ValueError):
        pipeline.validate(json.dumps(data))


def test_identity_and_valid_file():
    assert pipeline.validate(b'{"features":[5,3.5,1.4,0.2]}')["features"][0] == 5
    assert pipeline.identifier("a", "1") != pipeline.identifier("a", "2")
    assert pipeline.identifier("a", "1") == pipeline.identifier("a", "1")
