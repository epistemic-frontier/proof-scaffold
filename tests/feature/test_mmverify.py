from __future__ import annotations

import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest

from skfd.verifier import mmverify


def _write_mm(path: Path, text: str) -> None:
    path.write_text(text.strip() + "\n", encoding="utf-8")


def test_mmverify_minimal_proof(tmp_path: Path) -> None:
    mm_file = tmp_path / "t.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph $. 
wph $f wff ph $. 
ax1 $a wff ph $. 
th1 $p wff ph $= wph ax1 $. 
""",
    )

    mm = mmverify.MM()
    with mm_file.open() as f:
        mm.read(mmverify.toks(f))

    assert "th1" in mm.labels


def test_mmverify_error_stack_underflow(tmp_path: Path) -> None:
    mm_file = tmp_path / "bad.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph $. 
wph $f wff ph $. 
ax1 $a wff ph $. 
th1 $p wff ph $= ax1 $. 
""",
    )

    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_disjoint_violation(tmp_path: Path) -> None:
    mm_file = tmp_path / "disj.mm"
    _write_mm(
        mm_file,
        """
$c wff |- ( ) -> $. 
$v ph ps $. 
wph $f wff ph $. 
wps $f wff ps $. 
$d ph ps $. 
ax1 $a wff ( ph -> ps ) $. 
$( Violate the disjoint restriction by substituting the same variable. $)
th1 $p wff ( ph -> ph ) $= wph wph ax1 $. 
""",
    )

    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError, match="disjoint violation"):
            mm.read(mmverify.toks(f))


def test_mmverify_include_reads_file_once(tmp_path: Path) -> None:
    inc = tmp_path / "inc.mm"
    _write_mm(
        inc,
        """
$c wff $. 
""",
    )
    mm_file = tmp_path / "main.mm"
    _write_mm(
        mm_file,
        f"""
$[ {inc} $] 
$[ {inc} $] 
$v ph $. 
wph $f wff ph $. 
ax1 $a wff ph $. 
th1 $p wff ph $= wph ax1 $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        t = mmverify.toks(f)
        mm.read(t)
    assert len(t.imported_files) == 1


def test_nested_includes_resume_each_line_in_order(tmp_path: Path) -> None:
    inner = tmp_path / "inner.mm"
    outer = tmp_path / "outer.mm"
    _write_mm(inner, "$c t $. ax $a t $.")
    _write_mm(outer, f"$[ {inner} $] mid $p t $= ax $.")
    source = f"$[ {outer} $] $[ {inner} $] th $p t $= mid $."
    database = mmverify.MM()
    database.read(mmverify.toks(StringIO(source)))
    assert list(database.labels) == ["ax", "mid", "th"]


def test_include_restores_proof_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inc = tmp_path / "inc.mm"
    _write_mm(inc, "$c t u $.\nax $a t $.")
    source = f"$( parent $)\n$[ {inc} $]\nth $p u $= ax $."
    with pytest.raises(mmverify.MMError, match="assertion proved"):
        mmverify.MM().read(mmverify.toks(StringIO(source)))
    assert "?Error at line 3:" in capsys.readouterr().err


def test_comments_in_include_do_not_expand_files(tmp_path: Path) -> None:
    inc = tmp_path / "inc.mm"
    _write_mm(inc, "$c t $. ax $a t $.")
    source = f"$[ $( $[ missing.mm $] $) {inc} $( after $) $]\nth $p t $= ax $."
    database = mmverify.MM()
    database.read(mmverify.toks(StringIO(source)))
    assert "th" in database.labels


@pytest.mark.parametrize(
    "source", ["$( unfinished", "$[ $( unfinished", "$( $( nested $) $)"]
)
def test_malformed_comments_raise_mmerror(source: str) -> None:
    with pytest.raises(mmverify.MMError, match="comment"):
        mmverify.MM().read(mmverify.toks(StringIO(source)))


@pytest.mark.parametrize("label", ["bad!", "a:b", "label$", "é"])
def test_reject_illegal_labels(label: str) -> None:
    with pytest.raises(mmverify.MMError, match="label"):
        mmverify.MM().read(mmverify.toks(StringIO(f"$c t $. {label} $a t $.")))


def test_legal_label_and_comment_before_statement() -> None:
    source = "$c t $. ax_1-a.b $( $[ missing.mm $] $) $a t $. th $p t $= ax_1-a.b $."
    database = mmverify.MM()
    database.read(mmverify.toks(StringIO(source)))
    assert "th" in database.labels


@pytest.mark.parametrize("source", ["$q", "$)", "$]", "$c t $q $.", "$v x $q $."])
def test_reject_unexpected_directives(source: str) -> None:
    with pytest.raises(mmverify.MMError, match="unexpected"):
        mmverify.MM().read(mmverify.toks(StringIO(source)))


@pytest.mark.parametrize("source", ["$c $.", "$v $( empty $) $."])
def test_reject_empty_declarations(source: str) -> None:
    with pytest.raises(mmverify.MMError, match="empty"):
        mmverify.MM().read(mmverify.toks(StringIO(source)))


@pytest.mark.parametrize(
    "source", ["lost", "${ lost $}", "lost next $a t $.", "lost $v x $.", "lost ${ $}"]
)
def test_reject_orphan_labels(source: str) -> None:
    with pytest.raises(mmverify.MMError, match="label.*lost"):
        mmverify.MM().read(mmverify.toks(StringIO("$c t $. " + source)))


def test_mmverify_include_not_terminated_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "badinc.mm"
    _write_mm(
        mm_file,
        """
$[ x.mm $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_eof_before_dot_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "eof.mm"
    _write_mm(
        mm_file,
        """
$c wff
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_const_redefined_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "redef.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$c wff $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_var_redefined_as_const_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "var_conflict.mm"
    _write_mm(
        mm_file,
        """
$c ph $. 
$v ph $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_f_missing_label_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "f_nolabel.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph $. 
$f wff ph $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_f_wrong_length_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "f_len.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph $. 
wph $f wff ph extra $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_p_missing_proof_after_equals_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "p_missing_proof.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph $. 
wph $f wff ph $. 
ax1 $a wff ph $. 
th1 $p wff ph $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_stack_has_more_than_one_entry_raises(tmp_path: Path) -> None:
    mm_file = tmp_path / "stack2.mm"
    _write_mm(
        mm_file,
        """
$c wff $. 
$v ph ps $. 
wph $f wff ph $. 
wps $f wff ps $. 
ax1 $a wff ph $. 
th1 $p wff ph $= wph wps $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        with pytest.raises(mmverify.MMError):
            mm.read(mmverify.toks(f))


def test_mmverify_compressed_proof(tmp_path: Path) -> None:
    mm_file = tmp_path / "compressed.mm"
    _write_mm(
        mm_file,
        """
$( a comment that should be skipped $)
$c wff $. 
$v ph $. 
wph $f wff ph $. 
ax1 $a wff ph $. 
th1 $p wff ph $= ( ax1 ) AB $. 
""",
    )
    mm = mmverify.MM()
    with mm_file.open() as f:
        mm.read(mmverify.toks(f))
    assert "th1" in mm.labels


@pytest.mark.parametrize("encoded", ["A!", "A?", "AU", "Z", "AZZ", "AUZA", "B", ""])
def test_malformed_compressed_steps(tmp_path: Path, encoded: str) -> None:
    path = tmp_path / "bad.mm"
    _write_mm(path, f"$c t $. a $a t $. th $p t $= ( a ) {encoded} $.")
    with path.open() as stream, pytest.raises(mmverify.MMError):
        mmverify.MM().read(mmverify.toks(stream))


def test_compressed_sharing_checks_each_rule_once(tmp_path: Path) -> None:
    from unittest.mock import patch

    path = tmp_path / "shared.mm"
    rules = "$c t $. a $a t $. ${ left $e t $. right $e t $. join $a t $. $}"
    # At level i, save the current formula, recall it, and consume both copies.
    # The last recall uses index 21 (UA), split across whitespace.
    padding = " ".join(f"r{i} $a t $." for i in range(14))
    labels = " ".join(f"r{i}" for i in range(14))
    recalls = ["Q", "R", "S", "T", "U A"]
    body = "A" + "".join("Z" + recall + "B" for recall in recalls)
    _write_mm(path, f"{rules} {padding} th $p t $= ( a join {labels} ) {body} $.")
    mm = mmverify.MM()
    with patch.object(
        mm, "apply_subst", wraps=mm.apply_subst
    ) as apply, path.open() as stream:
        mm.read(mmverify.toks(stream))
    assert apply.call_count == 1 + 3 * len(recalls)


@pytest.mark.parametrize("proof", ["a a join", "( a join ) AZCB"])
def test_recalled_formula_checked_by_consumer(tmp_path: Path, proof: str) -> None:
    path = tmp_path / "consumer.mm"
    rules = "$c t u $. a $a t $. ${ left $e t $. right $e u $. join $a t $. $}"
    _write_mm(path, f"{rules} th $p t $= {proof} $.")
    with path.open() as stream, pytest.raises(mmverify.MMError, match="hypothesis"):
        mmverify.MM().read(mmverify.toks(stream))


@pytest.mark.parametrize("table", ["( ax", "( unknown )", "( hidden )", "( fx )"])
def test_invalid_compressed_table(tmp_path: Path, table: str) -> None:
    path = tmp_path / "table.mm"
    rules = "$c t $. $v x y $. fx $f t x $. ${ hidden $f t y $. $} ax $a t x $."
    _write_mm(path, f"{rules} th $p t x $= {table} A $.")
    with path.open() as stream, pytest.raises(mmverify.MMError):
        mmverify.MM().read(mmverify.toks(stream))


@pytest.mark.parametrize("proof", ["( ) B", "h fx rule"])
def test_interleaved_mandatory_frame(tmp_path: Path, proof: str) -> None:
    path = tmp_path / "interleaved.mm"
    _write_mm(
        path,
        f"$c t $. $v x $. ${{ h $e t $. fx $f t x $. rule $a t x $. th $p t x $= {proof} $. $}}",
    )
    with path.open() as stream:
        mmverify.MM().read(mmverify.toks(stream))


def test_reject_reordered_frame(tmp_path: Path) -> None:
    path = tmp_path / "reordered.mm"
    _write_mm(
        path, "$c t $. $v x $. ${ h $e t $. fx $f t x $. th $p t x $= ( ) A $. $}"
    )
    with path.open() as stream, pytest.raises(mmverify.MMError):
        mmverify.MM().read(mmverify.toks(stream))


@pytest.mark.parametrize("kind", ["t", "u"])
def test_reject_duplicate_active_floating_type(kind: str) -> None:
    text = "$c t u $. $v x $. fx $f t x $. ${ gx $f " + kind + " x $. $}"
    with pytest.raises(mmverify.MMError, match="already defined"):
        mmverify.MM().read(mmverify.toks(StringIO(text)))


@pytest.mark.parametrize(
    "statement", ["a $a t x $.", "e $e t x $. a $a t $.", "p $p t x $= old $."]
)
def test_statement_requires_active_floating(statement: str) -> None:
    # x remains declared, but its only floating hypothesis has expired.
    prefix = "$c t $. $v x $. ${ old $f t x $. $} "
    with pytest.raises(mmverify.MMError, match=r"active \$f.*x"):
        mmverify.MM().read(mmverify.toks(StringIO(prefix + statement)))


@pytest.mark.parametrize(
    ("source", "error"),
    [
        ("${ $v x $. fx $f t x $. $} a $a t x $.", "symbol.*x"),
        ("$v x $. ${ $c x $. a $a t x $. $}", r"\$c.*outermost"),
        ("$v x $. fx $f t x $. a $a x $.", "typecode"),
        ("${ $v x $. $} $v y $. $d x y $.", r"\$d.*x"),
        ("$v x $. $d x x $.", r"\$d.*distinct"),
        ("$v x $. ${ $v x $. $}", "already defined"),
        ("${ h $e t $. $} h $a t $.", "duplicate label.*h"),
        ("th $p t $= unknown $.", "unknown.*label.*unknown"),
        ("$} th $p t $= unknown $.", r"unexpected \$}"),
        ("${ a $a t $.", r"unclosed \$\{"),
    ],
)
def test_scope_errors(source: str, error: str) -> None:
    with pytest.raises(mmverify.MMError, match=error):
        mmverify.MM().read(mmverify.toks(StringIO("$c t $. " + source)))


def test_disjoint_variables_do_not_need_types_until_used() -> None:
    text = "$c t $. $v x y $. $d x y $. fx $f t x $. fy $f t y $. ax $a t x y $."
    database = mmverify.MM()
    database.read(mmverify.toks(StringIO(text)))
    assert database.labels["ax"][1][0] == {("x", "y")}


@pytest.mark.parametrize(
    ("rules", "conclusion", "proof"),
    [
        ("$v x $. ${ old $f t x $. $} live $f t x $.", "t x", "old"),
        ("$v x $. ${ old $f t x $. $} live $f t x $.", "t x", "( old ) A"),
        ("${ old $e t $. $} live $e t $.", "t", "old"),
        ("${ old $e t $. $} live $e t $.", "t", "( old ) A"),
        ("${ old $e t $. $}", "t", "old"),
    ],
)
def test_inactive_hypothesis_label(rules: str, conclusion: str, proof: str) -> None:
    # A new hypothesis with the same formula cannot revive an old label.
    # Even unused entries in a compressed label table must be in scope.
    text = f"$c t $. {rules} th $p {conclusion} $= {proof} $."
    with pytest.raises(mmverify.MMError, match="inactive.*old"):
        mmverify.MM().read(mmverify.toks(StringIO(text)))


@pytest.mark.parametrize("proof", ["live live consume", "( live consume ) AAB"])
def test_discharge_hypotheses_and_reuse_local_variable(proof: str) -> None:
    text = """
    $c t $.
    ${ $v x $. old $f t x $. h $e t x $. consume $a t $. $}
    ${ $v x $. live $f t x $.
       ${ result $p t $= PROOF $. $}
    $}
    final $p t $= result $.
    """
    database = mmverify.MM()
    database.read(mmverify.toks(StringIO(text.replace("PROOF", proof))))
    assert database.hypothesis_order["result"] == []
    assert database.hypothesis_order["final"] == []


@pytest.mark.parametrize(
    ("source", "error"),
    [
        ("$v ph $. wph $f t ph $. ${ other $f t ph $. $}", "already defined"),
        ("${ lost $e t $. $} th $p t $= lost $.", "inactive"),
        ("$v x $. ${ vx $f t x $. $} th $p t x $= vx $.", "active $f"),
        ("a $a t $. th $p t $= ( a ) A $.", ""),
    ],
)
def test_mmverify_cli_scope(tmp_path: Path, source: str, error: str) -> None:
    path = tmp_path / "scope.mm"
    _write_mm(path, "$c t $. " + source)
    script = Path(__file__).resolve().parents[2] / "verifier" / "mmverify.py"
    for args in (["-m", "skfd.verifier.mmverify"], ["-I", str(script)]):
        result = subprocess.run(
            [sys.executable, *args, str(path)],
            capture_output=True,
            text=True,
            cwd=tmp_path,
        )
        assert result.returncode == int(bool(error)), result.stderr
        assert error in result.stderr
