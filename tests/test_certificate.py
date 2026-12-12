import io
import json
import subprocess
import sys
from fractions import Fraction as Q

import pytest

from schanuel import Decision, Real, atan, cos, exp, log, parse, pi, real_roots, sin, sqrt
from schanuel.cli import main


@pytest.mark.parametrize(
    "expr",
    [
        Real(0),
        pi,
        -exp(10**10),
        log(2) + log(3) - log(6),
        sqrt(5 + 2 * sqrt(6)) - sqrt(2) - sqrt(3),
        cos(pi / 5) - (1 + sqrt(5)) / 4,
        16 * atan(Q(1, 5)) - 4 * atan(Q(1, 239)) - pi,
        sin(pi + 1) + sin(1),
        sin(2 * pi / 7) ** 2 + sin(pi / 7) ** 2 + sin(3 * pi / 7) ** 2 - Q(7, 4),
        sin(pi * 2 / 5) - sqrt(10 + 2 * sqrt(5)) / 4,
        log(2) + log(3) - log(6) + Q(1, 2**14000),
    ],
)
def test_full_json_replay_without_proof_search(expr, monkeypatch):
    from schanuel import ideal, tower

    proof = expr.decide()
    encoded = proof.to_json()

    def fail(*a, **k):
        raise AssertionError("ran proof search")

    monkeypatch.setattr(tower, "Search", fail)
    monkeypatch.setattr(tower, "quotient_witnesses", fail)
    monkeypatch.setattr(ideal, "quotient_witnesses", fail)
    monkeypatch.setattr(tower, "_lll", fail)
    result = Decision.from_json(expr, encoded.encode())
    assert result == proof and result.to_json() == encoded and result.verify(expr)
    with pytest.raises(ValueError):
        Decision.from_json(expr + 1, encoded)


def test_json_over_an_earlier_elementary_extension():
    (_, _), (x, _) = real_roots([-pi, 0, 1])
    z = x - sqrt(pi)
    proof = z.decide().to_json()
    assert Decision.from_json(z, proof).sign == 0
    with pytest.raises(ValueError):
        Decision.from_json(-x - sqrt(pi), proof)


@pytest.mark.parametrize(
    "field", ["format", "sign", "bits", "method", "bounds", "relations", "conclusion"]
)
def test_bad_fields(field):
    x = log(2) + log(3) - log(6)
    record = json.loads(x.decide().to_json())
    record[field] = None
    with pytest.raises(ValueError):
        Decision.from_json(x, json.dumps(record))


def test_reject_changed_coefficients_and_vectors():
    x = cos(pi / 5) - (1 + sqrt(5)) / 4
    saved = x.decide().to_json()
    for i in range(9):
        record = json.loads(saved)
        multiplier = record["conclusion"]["multiplier"]
        relation = record["relations"][0]
        match i:
            case 0:
                multiplier[0][1] = "51"
            case 1:
                multiplier[0][2] = "0"
            case 2:
                multiplier[0][0][0] = "-1"
            case 3:
                relation["vector"][0] = "1"
            case 4:
                relation["pair"] = True
            case 5:
                relation["premise"]["multiplier"] = []
            case 6:
                multiplier.append(multiplier[0])
            case 7:
                multiplier[0][1] = "0.9999"
            case 8:
                record["bounds"][0][0] = "0"
        with pytest.raises(ValueError):
            Decision.from_json(x, json.dumps(record))
    with pytest.raises(ValueError):
        Decision.from_json(x, '{"bits":96,' + saved[1:])


def test_cli_evidence_files_and_stdin(tmp_path, capsys, monkeypatch):
    expr = "log(2)+log(3)=log(6)"
    assert main([expr, "--certificate"]) == 0
    data = capsys.readouterr().out
    assert json.loads(data)["method"] == "tower"
    path = tmp_path / "evidence.json"
    path.write_text(data)
    assert main([expr, "--verify", str(path), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["result"] is True and result["proof"]["verified"]
    monkeypatch.setattr(sys, "stdin", io.StringIO(data))
    assert main([expr, "--verify", "-"]) == 0
    assert "Verified tower proof" in capsys.readouterr().out
    assert main(["log(2) = log(3)", "--verify", str(path)]) == 2
    assert not capsys.readouterr().out


def test_verify_in_a_new_process():
    text = "cos(pi/5)-(1+sqrt(5))/4"
    data = parse(text).decide().to_json()
    cmd = [sys.executable, "-m", "schanuel", text, "--sign", "--verify", "-"]
    proc = subprocess.run(cmd, input=data, capture_output=True, text=True, check=True)
    assert proc.stdout.startswith("0\nVerified tower proof") and not proc.stderr
